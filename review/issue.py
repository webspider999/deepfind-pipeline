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
"""
import argparse
import gzip
import importlib.util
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


def issue(drafts, issuable, gate_ok, reads, ledger, reserved, nrr, gate, date, run, checks_commit, blocked=None, n_scans=None):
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
        elif gate_ok.get(did) != gate.reading_hash(d):
            why = "no gate `ok` for what a reader sees in it now"
        elif (reads.get(did) or {}).get("verdict") != "ok":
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
            "mapper": (re.search(r"DeepFind [^:;,]*?mapper [0-9.]+", d["source"].get("changes", "")) or [None])[0],
            "checks": {"gate": "ok", "scans": f"none of {n_scans} find it, run again at issue (pipeline {checks_commit})",
                       "open_gold_items": "none",
                       "blind_read": reads[did]},
        })
        issued_sources.add(src)
    return out, lines, refused


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", required=True, help="checkout of negative-result-record (nrr.py)")
    ap.add_argument("--store", required=True, help="checkout of deepfind-records")
    ap.add_argument("--records", nargs="+", required=True)
    ap.add_argument("--issuable", required=True)
    ap.add_argument("--gate-ledger", required=True)
    ap.add_argument("--model", default="claude-opus-5-5")
    ap.add_argument("--brief", default="v5")
    ap.add_argument("--reads", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--checks-commit", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--gold", nargs="*", default=[os.path.join(HERE, "gold-ctgov.json")])
    ap.add_argument("--allow", default=os.path.join(HERE, "issue-allow.json"))
    ap.add_argument("--studies", help="the run's registry entries (studies.jsonl.gz): needed for ClinicalTrials.gov drafts")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    nrr = load_module("nrr", os.path.join(a.format, "nrr.py"))
    gate = load_module("gate", os.path.join(HERE, "gate.py"))
    drafts = {}
    for f in a.records:
        opener = gzip.open if f.endswith(".gz") else open
        for line in opener(f, "rt"):
            r = json.loads(line)
            drafts[r["id"]] = r
    issuable = set(json.load(open(a.issuable))["issuable"])
    gate_ok = {}
    for line in open(a.gate_ledger):
        e = json.loads(line)
        if e["model"] == a.model and e["brief"] == a.brief and e["verdict"] == "ok":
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
    _, blocked = clear.issuable([d["id"] for d in batch], {d["id"]: d for d in batch}, hits, clear.load_allow(a.allow),
                                clear.open_sources(a.gold))
    out, lines, refused = issue(batch, issuable, gate_ok, reads, ledger, reserved, nrr, gate, a.date, a.run,
                                a.checks_commit, blocked=blocked, n_scans=len(scans.NAMES))
    missing = sorted(issuable - set(drafts))
    print(f"{len(issuable)} cleared: {len(out)} issued, {len(refused)} refused, {len(missing)} not in the records given")
    for did, why in sorted(refused.items()):
        print(f"  refused {did}: {why}")
    if out:
        print(f"  numbers {lines[0]['number']} to {lines[-1]['number']}: {out[0]['id']} to {out[-1]['id']}")
    if a.dry_run or not out:
        return 1 if refused or missing else 0
    for r in out:
        p = record_path(a.store, r["id"])
        if os.path.exists(p):
            sys.exit(f"refused: {p} exists; an ID is never written twice")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh:
            fh.write(json.dumps(r, ensure_ascii=False, indent=2) + "\n")
    with open(os.path.join(a.store, "ledger", "issued.jsonl"), "a") as fh:
        for e in lines:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    return 1 if refused or missing else 0


if __name__ == "__main__":
    sys.exit(main())
