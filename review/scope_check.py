"""Alzheimer's scope check (Web, 28 Dec 2026; lessons L-scope-1 and L-scope-2).

The rule: any failed attempt related to Alzheimer's belongs in DeepFind, whatever was tried and whoever it was tried on,
and nothing that is not related to Alzheimer's is listed as if it were. On 24 Dec 2026, 630 trials were left out because
they were "not a treatment of Alzheimer's" and nobody was told. This makes that impossible to do quietly.

`review/scope/alzheimers.json` gives every finished, stopped or silent trial the registry lists under Alzheimer's one
state, with a reason from a closed list. There is no reason that means "wrong topic": a trial left out for its topic can
only be `not_alzheimers`, and that is tested against the registry entry's own words.

  python -I review/scope_check.py                         the ledger's own rules (every push, tests/test_scope_check.py)
  python -I review/scope_check.py --registry a.json ...   also: every trial in these registry downloads is in the ledger,
                                                          and each `not_alzheimers` is true of its entry
  python -I review/scope_check.py --store ../deepfind-records   also: no trial with a live ID is marked left out
"""
import argparse
import collections
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(HERE, "scope", "alzheimers.json")

# state -> the reasons it may have. A new reason is a change to this file, so it is seen and argued for.
REASONS = {
    "drafted": {"no_benefit", "small_or_pilot", "unsettled"},
    "to_draft": {"failure_in_its_paper", "secondary_result_flat", "small_and_unsettled"},
    "to_read": {"looks_flat_no_test_posted", "three_people_or_fewer", "mixed_or_cannot_be_told", "not_read"},
    "left_out": {
        "worked": "its main result went the hoped-for way",
        "no_failure_seen": "its posted results and its papers' abstracts were read and show no failed attempt",
        "no_result_anywhere": "no result in the registry or in a paper",
        "stopped_for_practical_reason": "money, enrolment, staff or logistics, and no result of its own",
        "no_control_no_effect_result": "one group, and no result that tests an idea",
        "safety_only_no_effect_result": "only safety or drug levels, and no flat or harmful result reported",
        "not_alzheimers": "the registry entry does not name Alzheimer's, dementia or memory decline as its subject",
    },
}
# "App" and "AD" are Alzheimer's terms to the registry's search (amyloid precursor protein), so it returns phone apps.
ABOUT = re.compile(r"alzheimer|dementia|demented|amyloid|\btau\b(?! \()|cognitive (?:impair|declin|dysfunction|disorder|ag)|"
                   r"memory|\bapoe|neurodegenerat|\badrd\b|\bmci\b|cognition|brain ag|\bmoca\b|cognitive (?:assess|symptom)", re.I)
NAMED = re.compile(r"alzheimer|dementia|demented|\bADRD\b", re.I)
OTHER_AMYLOID = re.compile(r"transthyretin|\battr\b|light[- ]chain|\bal amyloidosis|primary amyloidosis|polyneuropathy", re.I)
SILENT = {"COMPLETED", "TERMINATED", "UNKNOWN"}


def subject(entry: dict) -> str:
    """The words that say what a trial is about: titles, conditions, keywords. Joining rules do not count: a back-pain
    trial that turns away people with dementia is not about dementia."""
    p = entry["protocolSection"]
    c = p.get("conditionsModule", {})
    i = p["identificationModule"]
    return " | ".join([i.get("briefTitle", ""), i.get("officialTitle", "")] + c.get("conditions", []) + c.get("keywords", []))


def about_alzheimers(entry: dict) -> bool:
    """Its titles, conditions or keywords are about Alzheimer's, dementia or memory, or its summary names one of the first two."""
    s = subject(entry)
    if NAMED.search(s) or NAMED.search(entry["protocolSection"].get("descriptionModule", {}).get("briefSummary", "")):
        return True
    return bool(ABOUT.search(s)) and not OTHER_AMYLOID.search(s)


def not_about_it(drafts: list, studies: dict) -> list:
    """IDs of ClinicalTrials.gov drafts that carry the condition Alzheimer Disease while their entry never names it."""
    out = []
    for d in drafts:
        s = d["source"]
        tagged = any(e.get("type") == "condition" and "alzheimer" in e.get("name", "").lower() for e in d.get("entities", []))
        if tagged and s["name"] == "ClinicalTrials.gov" and s["record_id"] in studies and not about_alzheimers(studies[s["record_id"]]):
            out.append(d["id"])
    return out


def check(ledger: dict, registry: dict | None = None, live: set | None = None) -> list:
    """Every problem, one line each. registry: {NCT: entry}. live: NCT numbers of active records."""
    bad = []
    for n, (state, reason) in sorted(ledger.items()):
        if not re.fullmatch(r"NCT\d{8}", n):
            bad.append(f"{n}: not a registry number")
        if state not in REASONS:
            bad.append(f"{n}: unknown state {state!r}")
        elif reason not in REASONS[state]:
            bad.append(f"{n}: {state} for {reason!r}, which is not an allowed reason. Leaving a trial out for its topic needs Web's yes")
        if live and n in live and state == "left_out":
            bad.append(f"{n}: marked left out, but it has a live record")
    for n, e in sorted((registry or {}).items()):
        status = e["protocolSection"]["statusModule"]["overallStatus"]
        if status not in SILENT or e["protocolSection"]["designModule"].get("studyType") != "INTERVENTIONAL":
            continue
        if n not in ledger:
            if n not in (live or ()):
                bad.append(f"{n}: finished, stopped or silent, and nowhere in the ledger")
        elif ledger[n][1] == "not_alzheimers" and about_alzheimers(e):
            bad.append(f"{n}: left out as not about Alzheimer's, but its entry names it: {subject(e)[:120]}")
        elif ledger[n][0] in ("drafted", "to_draft") and not about_alzheimers(e):
            bad.append(f"{n}: on its way in as Alzheimer's, but its entry never names it: {subject(e)[:120]}")
    return bad


def load_ledger(path=LEDGER) -> dict:
    d = json.load(open(path, encoding="utf-8"))
    out = {}
    for state, reasons in d["trials"].items():
        for reason, ids in reasons.items():
            for n in ids:
                if n in out:
                    raise ValueError(f"{n} is in the ledger twice: {out[n]} and {(state, reason)}")
                out[n] = (state, reason)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry", nargs="*", help="registry downloads (a JSON list of entries each)")
    ap.add_argument("--store", help="checkout of deepfind-records")
    a = ap.parse_args()
    ledger = load_ledger()
    registry = {e["protocolSection"]["identificationModule"]["nctId"]: e for f in a.registry or [] for e in json.load(open(f))}
    live = set()
    if a.store:
        for f in glob.glob(os.path.join(a.store, "records", "*", "DF*.json")):
            r = json.load(open(f, encoding="utf-8"))
            if r["status"] == "active":
                live.add(r["source"].get("record_id"))
    bad = check(ledger, registry or None, live or None)
    for (state, reason), n in sorted(collections.Counter(ledger.values()).items()):
        print(f"{n:5d}  {state}: {reason}")
    print(f"{len(ledger)} trials in the ledger, {len(bad)} problems")
    for b in bad:
        print("  " + b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
