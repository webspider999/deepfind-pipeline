"""Issues permanent DeepFind IDs (Day 8, 3 Dec 2026): the only step that turns a draft (DF9...) into an issued record.

A draft is issued only if every one of these holds, checked here again whatever earlier steps said:
  1. `review/issuable.py` cleared it, and here, again, no scan finds it (every scan in `review/scans.py`, run on the
     drafts given and, with --studies, their registry entries) and no open gold item names it (5 Dec 2026: the lesson
     audit found this step trusted issuable.py's output, run by hand, and ran no scan itself);
  2. the gate's ledger holds `ok` for exactly what a reader sees in it now (its reading hash, the model, the brief);
  3. a separate agent read it blind and called it `ok` (Web, 3 Dec 17:02: every cleared record is read before issue);
  4. its source record has never been issued before (one source record, one ID, for ever);
  5. the issued record validates against format 0.1 and its body is unchanged: same content hash as the draft.

IDs come from the running numbers in order, from the store's ledger: never reused, never changed, no meaning. Numbers 1
and 2 are the format's two worked examples' IDs (`DF000000000195`, `DF000000000292`) and are never issued (Web, 5 Dec
2026: a model may have learned the examples, so no real record carries their IDs; DeepFind's records of those two
studies take ordinary numbers; `ledger/reserved.json`). A batch is issued in source order (source name, then
the source's own ID), so the same batch gives the same numbers.

  python -I review/issue.py --format ../negative-result-record --store ../deepfind-records \
      --records records.jsonl.gz --issuable issuable.json --gate-ledger ledger.jsonl --reads reads.json \
      --run 47190096579 --checks-commit 6b85ce0 --date 2026-12-04 [--dry-run]

reads.json: {draft ID: {"verdict": "ok", "agent": "A-71"}}. Prints counts and IDs only, never record text.

Corrections (round 5, 6 Dec 2026): with --correct why.json ({issued ID: why}), a cleared draft of a source record that
already has an ID becomes that record's next version, under the same five conditions but the fourth: the version it
replaces is kept byte for byte under versions/, the new one keeps dates.added and gets dates.updated, and its ledger line
says "corrected", why (from why.json, written from the known-problem classes the version leaves, never typed), which
fields changed (worked out here from the two files) and whether any is a field a reader concludes from (MATERIAL, as
the store's check holds it).

The run's figures in the store's `ledger/runs.json` are written here, from the run's own files, never typed (lesson
audit, 5 Dec 2026, A-89: figures that still added up could be raised unseen): the trials read (--studies, one line each),
the records made (--records) and how many count against their claim. A run already there must have exactly these
figures, or nothing is written.
"""
import argparse
import collections
import gzip
import importlib.util
import itertools
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHARD = 1000


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def record_path(store, df_id):
    number = int(df_id[2:12])
    return os.path.join(store, "records", f"{number // SHARD:07d}", f"{df_id}.json")


def load_ledger(store):
    path = os.path.join(store, "ledger", "issued.jsonl")
    lines = [json.loads(l) for l in open(path)] if os.path.exists(path) else []
    reserved = json.load(open(os.path.join(store, "ledger", "reserved.json")))["reserved"]
    return lines, reserved


def maker(rec: dict):
    """What made a record: its mapper and version, or for a record a model wrote (23 Dec 2026) that model and its
    instructions' version, from the record's own `extraction`."""
    m = re.search(r"DeepFind [^:;,]*?mapper [0-9]+(?:\.[0-9]+)*", rec["source"].get("changes", ""))
    if m:
        return m[0]
    x = rec.get("extraction") or {}
    if x.get("model") and x.get("prompt_version"):
        return f"written by {x['model']} for DeepFind, instructions {x['prompt_version']}"
    return None


def one_writer(makers: set):
    """One name for a run that several models wrote to the same instructions, one record each (papers, 1 Jan 2027: most by
    Claude Opus 5.6, some written or corrected by Opus 5). None when they are not that."""
    got = [re.fullmatch(r"written by (.+) for DeepFind, instructions (.+)", m or "") for m in makers]
    if not all(got) or len({g[2] for g in got}) != 1:
        return None
    names = sorted({n for g in got for n in g[1].split(" and ")}, reverse=True)
    return f"written by {' and '.join(names)} for DeepFind, instructions {got[0][2]}"


# What code may fill in on a record after the gate has read it: a label with one value for a whole source, never a word a
# reader concludes from. 1 Jan 2027: 561 paper records were written without `field`, which every issued record has.
FILLED = {"PubMed Central": {"field": "Medicine"}}


def read_ok(read, sampled) -> bool:
    """Every record is read blind before it is issued (Web, 3 Dec 2026), unless this batch was let through on a random sample:
    then --sampled names who allowed it and when, and a record outside the sample says `sampled` in the ledger, never `ok`."""
    v = (read or {}).get("verdict")
    if v == "settled":          # 1 Jan 2027: the reader objected and Web decided; the ledger keeps the objection, who and why
        r = read or {}
        return bool(r.get("read_as") in ("misleading", "wrong", "unclear") and r.get("settled_by") and r.get("why"))
    return v == "ok" or (v == "sampled" and bool(sampled))


def settle_gate(d, entries, settled, gate):
    """The ledger's gate line for a record whose text the gate passed but whose answer it disputed (2 Jan 2027: the gate says
    `yes`, a separate reader `unclear`). Only towards caution: the record says `unclear`, the gate's one objection, to exactly
    this text, is that it should say `yes`, and the one who decided and why are named. Anything else is None: refused."""
    s = (settled or {}).get(d["id"]) or {}
    seen = {gate.reading_hash(x) for x in as_read(d)}
    last = next((e for e in reversed(entries) if e["id"] == d["id"] and e["content_hash"] in seen), None)
    if not (last and last["verdict"] != "ok" and last.get("only_the_count") and last.get("count_should_be") == "yes"
            and d["counts_against_claim"] == "unclear" and s.get("settled_by") and s.get("why")):
        return None
    return {"verdict": "settled", "gate_said": "the answer should be yes", "settled_by": s["settled_by"], "why": s["why"]}


def as_read(d: dict) -> list:
    """the draft as the gate may have read it: as it is; without the labels code filled in afterwards, when they hold exactly
    the value allowed; and without its address, which is its own ID again"""
    fill = {**FILLED.get(d["source"]["name"], {}), "url": "https://deepfind.com/r/" + d["id"]}
    drop = [k for k in fill if d.get(k) == fill[k]]
    return [{k: v for k, v in d.items() if k not in cut} for cut in
            [set(c) for n in range(len(drop) + 1) for c in itertools.combinations(drop, n)]]


def run_figures(drafts, run, n_studies):
    """The figures runs.json gives for a run, from the run's records and the number of registry entries it read."""
    rs = list(drafts.values())
    c = collections.Counter(r["counts_against_claim"] for r in rs)
    mappers = {maker(r) for r in rs}
    if len(mappers) > 1 and None not in mappers and one_writer(mappers):
        mappers = {one_writer(mappers)}
    sources = {r["source"]["name"] for r in rs}
    if len(mappers) != 1 or len(sources) != 1 or None in mappers:
        sys.exit("refused: the records given are not one run of one mapper on one source")
    return {"run": run, "mapper": mappers.pop(), "source": sources.pop(), "trials_read": n_studies, "records": len(rs),
            "counts_against_claim": {k: c.get(k, 0) for k in ("yes", "unclear", "no")}}


def write_run(store, fig):
    """Adds the run's figures to ledger/runs.json, or checks the ones there. Returns an error or None."""
    p = os.path.join(store, "ledger", "runs.json")
    data = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"runs": []}
    have = next((r for r in data["runs"] if r["run"] == fig["run"]), None)
    if have is not None:
        diff = [k for k in fig if have.get(k) != fig[k]]
        return f"ledger/runs.json gives run {fig['run']} other figures ({', '.join(diff)})" if diff else None
    data["runs"].append(fig)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return None


MATERIAL = {"claim", "counts_against_claim", "failure_type", "stop_reasons", "stop_reasons_by", "failure_degree",
            "failure_degree_by", "transferability", "tested_on", "method", "outcome", "confidence_tier", "advice"}
UNCOMPARED = {"id", "url", "version", "status", "withdrawal_reason", "content_hash", "dates"}


def changed_fields(a: dict, b: dict) -> list:
    return sorted(k for k in (set(a) | set(b)) - UNCOMPARED if a.get(k) != b.get(k))


def scans_line(n_scans, checks_commit, found=None):
    """The ledger's scans line. found: [(scan, date it was allowed)] for scans that find the record but are allowed as
    known limits (review/issue-allow.json). L-day13-22, 19 Dec 2026: once scans could be allowed, "none find it" was
    false for every record an allowed scan finds, in a ledger that is never edited."""
    head = f"run again at issue (pipeline {checks_commit})"
    if not found:
        return f"none of {n_scans} find it, {head}"
    names = ", ".join(f"{n} (allowed {d})" for n, d in found)
    return (f"none of {n_scans} block it, {head}; found by {names}: known limits at Web's agreement, "
            "listed in review/issue-allow.json")


def known_problem_blocks(drafts, studies, store_claims, allow):
    """Known-problem classes (review/known_problems.py) a draft is in, beyond those an allowed scan covers. L-day13-23,
    19 Dec 2026: a class still to be read was not a blocking scan, so a draft in it was issued; it now blocks until a read
    takes it out (a class flagged "to be read" is never turned into a verdict without the read: L-ctgov-71)."""
    if studies is None:
        return {}
    kp = load_module("known_problems", os.path.join(HERE, "known_problems.py"))
    ctx = kp.Ctx(studies)
    kp.SHARED.clear()
    kp.SHARED.update(list(store_claims) + [d["claim"] for d in drafts])
    covered = {k for k, scan in KP_COVERED_BY.items() if scan in allow}
    out = {}
    for d in drafts:
        if d["source"]["name"] != "ClinicalTrials.gov" or d["source"]["record_id"] not in studies:
            continue
        for key, c in kp.CLASSES.items():
            if key not in covered and c["check"](d, ctx):
                out.setdefault(d["id"], []).append("known problem " + key)
    return out


# known-problem classes that are the same finding as a scan: an allowed scan allows its class too
KP_COVERED_BY = {"stop_reason_quote_cut": "quote_cut", "measure_cut": "measure_cut", "measure_cut_unmarked": "measure_cut_silent",
                 "title_cut": "title_cut", "phase_not_named": "phase_missing"}


def correct(drafts, issuable, gate_ok, reads, ledger, current, whys, nrr, gate, date, run, checks_commit, blocked, n_scans,
            allowed_found=None, sampled=None):
    """The next version of issued records. current: {issued ID: its record now}. Returns (records, ledger lines, refused)."""
    by_source = {}
    for e in ledger:
        by_source[(e["source"]["name"], e["source"]["record_id"])] = e
    out, lines, refused = [], [], {}
    for d in sorted(drafts, key=lambda r: (r["source"]["name"], r["source"]["record_id"])):
        did, src = d["id"], (d["source"]["name"], d["source"]["record_id"])
        e = by_source.get(src)
        why = None
        if not e:
            why = "its source record has no ID: a correction needs an issued record"
        elif e["id"] not in whys:
            why = "no why for its correction"
        elif did not in issuable:
            why = "not cleared by issuable.py"
        elif did in blocked:
            why = "found now by " + ", ".join(blocked[did])
        elif gate_ok.get(did) not in [gate.reading_hash(x) for x in as_read(d)]:
            why = "no gate `ok` for what a reader sees in it now"
        elif not read_ok(reads.get(did), sampled):
            why = "not read blind as `ok`"
        if why:
            refused[did] = why
            continue
        old = current[e["id"]]
        r = json.loads(json.dumps(d))
        r["id"], r["url"], r["version"], r["status"] = e["id"], old["url"], old["version"] + 1, "active"
        r["dates"]["added"] = old["dates"]["added"]
        r["dates"]["updated"] = date
        ch = changed_fields(old, r)
        if not ch:
            refused[did] = "no field differs from the version it would replace"
            continue
        if nrr.content_hash(r) != d["content_hash"]:
            refused[did] = "its body changed on issue"
            continue
        errors, _ = nrr.validate(r)
        if errors:
            refused[did] = "fails format 0.1: " + "; ".join(errors[:3])
            continue
        if re.search(r"DF9\d{11}", json.dumps(r)):
            refused[did] = "a draft ID is left in its text"
            continue
        out.append(r)
        lines.append({
            "id": e["id"], "number": e["number"], "version": r["version"], "event": "corrected", "date": date,
            "source": e["source"], "draft_id": did, "content_hash": r["content_hash"], "run": run,
            "mapper": maker(d),
            "why": whys[e["id"]], "changed": ch, "material": bool(set(ch) & MATERIAL),
            "checks": {"gate": "ok", "scans": scans_line(n_scans, checks_commit, (allowed_found or {}).get(did)),
                       "open_gold_items": "none", "blind_read": reads[did]},
        })
    return out, lines, refused


def issue(drafts, issuable, gate_ok, reads, ledger, reserved, nrr, gate, date, run, checks_commit, blocked=None, n_scans=None,
          allowed_found=None, sampled=None, gate_settled=None):
    """Returns (new records, ledger lines, refused {draft id: reason}). Nothing is written here."""
    issued_sources = {(e["source"]["name"], e["source"]["record_id"]) for e in ledger}
    taken = {e["number"] for e in ledger} | {r["number"] for r in reserved}
    nxt = max(taken | {0}) + 1
    out, lines, refused = [], [], {}
    for d in sorted(drafts, key=lambda r: (r["source"]["name"], r["source"]["record_id"])):
        did, src = d["id"], (d["source"]["name"], d["source"]["record_id"])
        why = None
        if did not in issuable:
            why = "not cleared by issuable.py"
        elif blocked is None:
            why = "the scans and gold items were not run again at issue"
        elif did in blocked:
            why = "found now by " + ", ".join(blocked[did])
        elif did not in (gate_settled or {}) and gate_ok.get(did) not in [gate.reading_hash(x) for x in as_read(d)]:
            why = "no gate `ok` for what a reader sees in it now"
        elif not read_ok(reads.get(did), sampled):
            why = "not read blind as `ok`"
        elif src in issued_sources:
            why = "its source record already has an ID (a change is a new version, not a new ID)"
        elif not nrr.is_draft_id(did):
            why = "not a draft ID"
        if why:
            refused[did] = why
            continue
        number, nxt = nxt, nxt + 1                     # never a reserved number: they are above `taken`'s max
        new_id = nrr.id_make(number)
        r = json.loads(json.dumps(d))
        r["id"], r["url"], r["version"], r["status"] = new_id, "https://deepfind.com/r/" + new_id, 1, "active"
        r["dates"]["added"] = date
        if nrr.content_hash(r) != d["content_hash"]:
            refused[did] = "its body changed on issue"
            continue
        errors, _ = nrr.validate(r)
        if errors:
            refused[did] = "fails format 0.1: " + "; ".join(errors[:3])
            continue
        if re.search(r"DF9\d{11}", json.dumps(r)):
            refused[did] = "a draft ID is left in its text"
            continue
        out.append(r)
        lines.append({
            "id": new_id, "number": number, "version": 1, "event": "issued", "date": date,
            "source": {"name": d["source"]["name"], "record_id": d["source"]["record_id"], "url": d["source"].get("url")},
            "draft_id": did, "content_hash": r["content_hash"], "run": run,
            "mapper": maker(d),
            "checks": {"gate": (gate_settled or {}).get(did, "ok"), "scans": scans_line(n_scans, checks_commit, (allowed_found or {}).get(did)),
                       "open_gold_items": "none",
                       "blind_read": reads[did]},
        })
        issued_sources.add(src)
    return out, lines, refused


def gate_failed(paths):
    """The records files whose run's gate failed (L-check-38): since 6 Dec 2026 a run whose gate fails is still encrypted,
    with gate.json beside its records saying so. A run from before has no gate.json and was kept only if its gate passed."""
    out = []
    for f in paths:
        g = os.path.join(os.path.dirname(os.path.abspath(f)), "gate.json")
        if os.path.isfile(g) and json.load(open(g)).get("passed") is not True:
            out.append(g)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", required=True, help="checkout of negative-result-record (nrr.py)")
    ap.add_argument("--store", required=True, help="checkout of deepfind-records")
    ap.add_argument("--records", nargs="+", required=True)
    ap.add_argument("--issuable", required=True)
    ap.add_argument("--gate-ledger", required=True)
    ap.add_argument("--model", default="claude-opus-5-5")
    ap.add_argument("--brief", help="the gate brief's version, or several with commas (default: "
                    "review/checker-brief.md's own, so they never differ)")
    ap.add_argument("--reads", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--checks-commit", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--gold", nargs="*", default=[os.path.join(HERE, "gold-ctgov.json")])
    ap.add_argument("--allow", default=os.path.join(HERE, "issue-allow.json"))
    ap.add_argument("--studies", help="the run's registry entries (studies.jsonl.gz): needed for ClinicalTrials.gov drafts")
    ap.add_argument("--entries-read", type=int, help="for any other source: how many source entries the run read (the run's "
                    "report, e.g. the Null Registry's record_files), which runs.json gives as the run's figure")
    ap.add_argument("--sampled", help="who allowed this batch to be read by sample, and when: 'Web, 1 Jan 2027'")
    ap.add_argument("--gate-settled", help="{draft ID: {settled_by, why}}: records the gate passed but for a `yes` it asks for "
                    "where the record says `unclear`; the ledger keeps the objection (new records only)")
    ap.add_argument("--correct", help="why.json ({issued ID: why}): issue the next version of these issued records")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if not a.brief:
        a.brief = load_module("gate", os.path.join(HERE, "gate.py")).brief_version(os.path.join(HERE, "checker-brief.md"))
    failed = gate_failed(a.records)
    if failed:
        sys.exit("refused: the run's own gate failed (" + ", ".join(failed) + "); no record of that run may be issued")
    nrr = load_module("nrr", os.path.join(a.format, "nrr.py"))
    gate = load_module("gate", os.path.join(HERE, "gate.py"))
    drafts = {}
    for f in a.records:
        opener = gzip.open if f.endswith(".gz") else open
        for line in opener(f, "rt"):
            r = json.loads(line)
            drafts[r["id"]] = r
    issuable = set(json.load(open(a.issuable))["issuable"])
    gate_ok, objections = {}, []
    for line in open(a.gate_ledger):
        e = json.loads(line)
        if e["model"] == a.model and e["brief"] in a.brief.split(","):
            objections.append(e)
        if e["model"] == a.model and e["brief"] in a.brief.split(",") and e["verdict"] == "ok":
            gate_ok[e["id"]] = e["content_hash"]
    reads = json.load(open(a.reads))
    ledger, reserved = load_ledger(a.store)
    batch = [drafts[i] for i in issuable if i in drafts]
    scans = load_module("scans", os.path.join(HERE, "scans.py"))
    clear = load_module("issuable", os.path.join(HERE, "issuable.py"))
    if any(d["source"]["name"] == "ClinicalTrials.gov" for d in batch) and not a.studies:
        sys.exit("refused: ClinicalTrials.gov drafts need --studies, so the scans that read the registry run too")
    studies = scans.load_studies(a.studies) if a.studies else None
    hits = scans.scan(list(drafts.values()), studies)
    # a ClinicalTrials.gov draft whose registry entry was not given would skip the three scans that read it
    hits["registry_entry_not_given"] = [d["id"] for d in batch if d["source"]["name"] == "ClinicalTrials.gov"
                                        and d["source"]["record_id"] not in (studies or {})]
    allow = clear.load_allow(a.allow)
    _, blocked = clear.issuable([d["id"] for d in batch], {d["id"]: d for d in batch}, hits, allow,
                                clear.open_sources(a.gold))
    # each issued record's claim once, leaving out records this batch would give a next version (their draft stands for them)
    in_batch = {(d["source"]["name"], d["source"]["record_id"]) for d in batch}
    store_claims = []
    for rid in sorted({e["id"] for e in ledger if (e["source"]["name"], e["source"]["record_id"]) not in in_batch}):
        p = record_path(a.store, rid)
        if os.path.exists(p):
            store_claims.append(json.load(open(p))["claim"])
    for did, names in known_problem_blocks(batch, studies, store_claims, allow).items():
        blocked.setdefault(did, []).extend(names)
    # Web, 28 Dec 2026: nothing that is not about Alzheimer's is listed as Alzheimer's (review/scope_check.py, L-scope-2)
    scope = load_module("scope_check", os.path.join(HERE, "scope_check.py"))
    for did in scope.not_about_it(batch, studies or {}):
        blocked.setdefault(did, []).append("listed as Alzheimer's, but its registry entry never names it")
    allowed_found = {}
    for name in sorted(allow):
        for did in hits.get(name, []):
            allowed_found.setdefault(did, []).append((name, allow[name]["date"]))
    gate_settled = {}
    if a.gate_settled:
        given = json.load(open(a.gate_settled))
        gate_settled = {d["id"]: x for d in batch for x in [settle_gate(d, objections, given, gate)] if x}
    if a.correct:
        whys = json.load(open(a.correct))
        current = {}
        for e in ledger:
            current[e["id"]] = json.load(open(record_path(a.store, e["id"])))
        out, lines, refused = correct(batch, issuable, gate_ok, reads, ledger, current, whys, nrr, gate, a.date, a.run,
                                      a.checks_commit, blocked, len(scans.NAMES), allowed_found, a.sampled)
    else:
        out, lines, refused = issue(batch, issuable, gate_ok, reads, ledger, reserved, nrr, gate, a.date, a.run,
                                    a.checks_commit, blocked=blocked, n_scans=len(scans.NAMES),
                                    allowed_found=allowed_found, sampled=a.sampled, gate_settled=gate_settled)
    missing = sorted(issuable - set(drafts))
    print(f"{len(issuable)} cleared: {len(out)} issued, {len(refused)} refused, {len(missing)} not in the records given")
    for did, why in sorted(refused.items()):
        print(f"  refused {did}: {why}")
    if out:
        print(f"  numbers {lines[0]['number']} to {lines[-1]['number']}: {out[0]['id']} to {out[-1]['id']}")
    # 20 Dec 2026: without --studies this was 0, so runs.json (and the site) would say a Null Registry run "read 0 entries"
    if a.studies:
        n_studies = sum(1 for _ in (gzip.open if a.studies.endswith(".gz") else open)(a.studies, "rt"))
    elif a.entries_read:
        n_studies = a.entries_read
    else:
        sys.exit("refused: give --studies (ClinicalTrials.gov) or --entries-read (any other source): runs.json says how "
                 "many entries the run read")
    fig = run_figures(drafts, a.run, n_studies)
    p = os.path.join(a.store, "ledger", "runs.json")
    have = next((r for r in (json.load(open(p))["runs"] if os.path.exists(p) else []) if r["run"] == a.run), None)
    if have is not None and any(have.get(k) != fig[k] for k in fig):
        sys.exit(f"refused: ledger/runs.json gives run {a.run} other figures than its files: "
                 + ", ".join(k for k in fig if have.get(k) != fig[k]))
    print(f"  run {a.run}: {fig['trials_read']} read, {fig['records']} records, {fig['counts_against_claim']['yes']} "
          "counting against their claim" + (" (as runs.json gives them)" if have else " (added to runs.json)"))
    if a.dry_run or not out:
        return 1 if refused or missing else 0
    for r in out:
        p = record_path(a.store, r["id"])
        if a.correct:
            # the version it replaces is kept as published, byte for byte
            keep = os.path.join(a.store, "versions", f"{int(r['id'][2:12]) // SHARD:07d}", r["id"], f"v{r['version'] - 1}.json")
            if os.path.exists(keep):
                sys.exit(f"refused: {keep} exists; a kept version is never written twice")
            os.makedirs(os.path.dirname(keep), exist_ok=True)
            with open(p, "rb") as src_fh, open(keep, "wb") as fh:
                fh.write(src_fh.read())
        elif os.path.exists(p):
            sys.exit(f"refused: {p} exists; an ID is never written twice")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh:
            fh.write(json.dumps(r, ensure_ascii=False, indent=2) + "\n")
    with open(os.path.join(a.store, "ledger", "issued.jsonl"), "a") as fh:
        for e in lines:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    err = write_run(a.store, fig)
    if err:
        sys.exit("refused: " + err)
    return 1 if refused or missing else 0


if __name__ == "__main__":
    sys.exit(main())
