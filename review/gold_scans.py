"""Every open gold item names the scan written for its own class, and that scan must find the item's record in the run
(lesson audit fix round, 5 Dec 2026: an open item blocked its own record, but nothing found the next record of its
class, and five classes had no scan at all). An item with no scan says why in `no_class_scan`.

  python -I review/gold_scans.py <records.jsonl.gz> --studies <studies.jsonl.gz> [--gold review/gold-ctgov.json]

Exits 1 if an open item names no scan and gives no reason, names a scan that does not exist, or names a scan that does not
find its record in this run. An item whose trial is not in the run is listed, not failed. Prints IDs only.
"""
import argparse
import gzip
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


def check(items, records, hits, names):
    """items: gold items; records: {nct: record}; hits: {scan: [ids]}. Returns (problems, not_in_run)."""
    problems, absent = [], []
    for it in items:
        if it.get("status") != "open":
            continue
        nct, named = it.get("nct"), it.get("class_scans") or []
        if not named:
            if not it.get("no_class_scan"):
                problems.append(f"{nct}: names no scan for its class and gives no reason")
            continue
        unknown = [n for n in named if n not in names]
        if unknown:
            problems.append(f"{nct}: names scans that do not exist: {', '.join(unknown)}")
            continue
        r = records.get(nct)
        if r is None:
            absent.append(nct)
            continue
        missed = [n for n in named if r["id"] not in hits.get(n, [])]
        if missed:
            problems.append(f"{nct}: {', '.join(missed)} no longer finds its record {r['id']}")
    return problems, absent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("records")
    ap.add_argument("--studies", required=True)
    ap.add_argument("--gold", default=os.path.join(HERE, "gold-ctgov.json"))
    a = ap.parse_args()
    scans = load_scans()
    recs = [json.loads(l) for l in gzip.open(a.records, "rt")]
    by_nct = {r["source"]["record_id"]: r for r in recs if r["source"]["name"] == "ClinicalTrials.gov"}
    hits = scans.scan(recs, scans.load_studies(a.studies))
    items = json.load(open(a.gold))["items"]
    problems, absent = check(items, by_nct, hits, set(scans.NAMES))
    opened = [it for it in items if it.get("status") == "open"]
    noscan = [it["nct"] for it in opened if not it.get("class_scans") and it.get("no_class_scan")]
    print(f"{len(opened)} open gold items: {len(opened) - len(problems) - len(absent) - len(noscan)} found by their own "
          f"class's scan, {len(noscan)} with no scan and the reason given ({', '.join(noscan) or 'none'}), "
          f"{len(absent)} not in this run" + (f" ({', '.join(absent)})" if absent else ""))
    for p in problems:
        print("  " + p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
