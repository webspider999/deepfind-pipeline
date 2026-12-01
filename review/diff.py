"""Compare two re-maps (review/remap.py) or two decrypted runs, trial by trial.

  python -I review/diff.py old.json new.json            two re-maps
  python -I review/diff.py --runs <old run dir> <new run dir>

Prints the counts of each move (yes, no, unclear, or a skip or hold reason) and every trial whose claim, count or
summary changed, so each change can be read beside its source. A change nobody predicted is a finding.
"""
import argparse
import collections
import gzip
import json
import os


def from_remap(path):
    out = {}
    for nct, (rec, why) in json.load(open(path)).items():
        out[nct] = (rec["counts_against_claim"], rec["claim"], rec["summary"]) if rec else (why, why, None)
    return out


def from_run(d):
    out = {}
    for line in gzip.open(os.path.join(d, "ctgov", "records.jsonl.gz"), "rt"):
        r = json.loads(line)
        out[r["source"]["record_id"]] = (r["counts_against_claim"], r["claim"], r["summary"])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--runs", action="store_true", help="the arguments are decrypted run directories")
    ap.add_argument("--summaries", action="store_true", help="also list trials whose summary alone changed")
    a = ap.parse_args()
    load = from_run if a.runs else from_remap
    old, new = load(a.old), load(a.new)
    moves = collections.Counter()
    changed = []
    for k in sorted(set(old) | set(new)):
        o, n = old.get(k, ("absent", None, None)), new.get(k, ("absent", None, None))
        if o[0] != n[0] or o[1] != n[1] or (a.summaries and o[2] != n[2]):
            moves[(str(o[0])[:60], str(n[0])[:60])] += 1
            changed.append((k, o, n))
    print(f"{len(old)} -> {len(new)} trials; {len(changed)} changed")
    for (x, y), c in moves.most_common():
        print(f"  {c:6}  {x}  ->  {y}")
    for k, o, n in changed:
        print(f"== {k}  {str(o[0])[:40]} -> {str(n[0])[:40]}")
        if o[1] != n[1]:
            print(f"   old: {str(o[1])[:300]}\n   new: {str(n[1])[:300]}")
        if a.summaries and o[2] != n[2]:
            print(f"   old summary: {str(o[2])[:300]}\n   new summary: {str(n[2])[:300]}")


if __name__ == "__main__":
    main()
