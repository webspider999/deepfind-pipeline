"""Which records may take a first DeepFind ID: the last check before Day 8's ID issuing (Web, 3 Dec 2026: no issue that
any check has caught may ship, and the loops must never forget one).

A record is issuable only if all three hold:
  1. the gate passed it as it is now (review/gate.py status: "pass"; wording and hold never issue);
  2. no scan in review/scans.py finds it. Every scan was added after a confirmed finding, so every scan blocks by
     default, including any scan added later. A scan stops blocking only when review/issue-allow.json lists it as a
     known limit with Web's agreement (who agreed, when, why);
  3. no open item in a gold file names its source (review/gold.py: "status": "open" is a finding not yet fixed).

  python -I review/issuable.py --status status.json [...] --remap remap.json [...] --gold review/gold-ctgov.json \
      [--allow review/issue-allow.json] [--out issuable.json]

Prints counts and IDs only, never record text.
"""
import argparse
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load_scans():
    spec = importlib.util.spec_from_file_location("scans", os.path.join(HERE, "scans.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_allow(path):
    if not path or not os.path.exists(path):
        return {}
    allow = json.load(open(path)).get("allowed", {})
    for name, why in allow.items():
        if not all(why.get(k) for k in ("agreed_by", "date", "reason")):
            sys.exit(f"refused: {path} allows {name} without agreed_by, date and reason")
    return allow


def open_sources(gold_files):
    out = set()
    for f in gold_files:
        for item in json.load(open(f)).get("items", []):
            if item.get("status") == "open":
                out.add(item.get("nct") or item.get("source_id") or item.get("id"))
    return out - {None}


def issuable(passed, records, hits, allow, open_src):
    """passed: IDs the gate passed; records: {id: record}; hits: {scan: [ids]}. Returns (issuable, blocked)."""
    blocked = {}
    for name, ids in hits.items():
        if name in allow:
            continue
        for rid in ids:
            blocked.setdefault(rid, []).append(name)
    for rid, rec in records.items():
        if rec["source"].get("record_id") in open_src:
            blocked.setdefault(rid, []).append("open_gold_item")
    ok = sorted(rid for rid in passed if rid in records and rid not in blocked)
    return ok, {rid: blocked[rid] for rid in passed if rid in blocked}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", nargs="+", required=True)
    ap.add_argument("--remap", nargs="+", required=True)
    ap.add_argument("--gold", nargs="*", default=[])
    ap.add_argument("--allow", default=os.path.join(HERE, "issue-allow.json"))
    ap.add_argument("--studies", help="the run's registry entries (studies.jsonl.gz): needed for ClinicalTrials.gov")
    ap.add_argument("--out")
    a = ap.parse_args()
    scans = load_scans()
    allow = load_allow(a.allow)
    unknown = set(allow) - set(scans.NAMES)
    if unknown:
        sys.exit(f"refused: {a.allow} allows scans that do not exist: {', '.join(sorted(unknown))}")
    records = {}
    for f in a.remap:
        records.update({r["id"]: r for r, _ in json.load(open(f)).values() if r})
    passed = [rid for f in a.status for rid in json.load(open(f)).get("pass", [])]
    missing = [rid for rid in passed if rid not in records]
    if missing:
        sys.exit(f"refused: {len(missing)} passed records are not in the remap given, e.g. {missing[0]}")
    if any(r["source"]["name"] == "ClinicalTrials.gov" for r in records.values()) and not a.studies:
        sys.exit("refused: ClinicalTrials.gov records need --studies, so the scans that read the registry run too")
    studies = scans.load_studies(a.studies) if a.studies else None
    hits = scans.scan(list(records.values()), studies)
    hits["registry_entry_not_given"] = [rid for rid, r in records.items() if r["source"]["name"] == "ClinicalTrials.gov"
                                        and r["source"]["record_id"] not in (studies or {})]
    ok, blocked = issuable(passed, records, hits, allow, open_sources(a.gold))
    by = {}
    for names in blocked.values():
        for n in names:
            by[n] = by.get(n, 0) + 1
    print(f"{len(passed)} gate passes: {len(ok)} issuable, {len(blocked)} blocked")
    for n, k in sorted(by.items(), key=lambda x: -x[1]):
        print(f"  {n:20} {k:5}")
    if allow:
        print("allowed as known limits: " + ", ".join(sorted(allow)))
    if a.out:
        json.dump({"issuable": ok, "blocked": blocked}, open(a.out, "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
