"""Re-map fetched ClinicalTrials.gov registry entries with a given checkout of this repo, using a run's own labels.

  python -I review/remap.py --repo <checkout> --run <decrypted run dir> --raw '<glob of NCT*.json>' --out remap.json

<checkout> is any commit of deepfind-pipeline (a `git worktree add` of the old mapper, or this repo for the new one).
The labels and the classifier card come from the run (<run>/ctgov/labels.jsonl.gz, classifier.json), so two
re-maps differ only by the mapper. Later files in the glob win when an NCT number is fetched twice.
Output: {nct: [record or null, skip or hold reason or null]}.
"""
import argparse
import glob
import gzip
import json
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--raw", required=True, help="glob of fetched registry entries, e.g. 'work/raw*/ctgov-raw/NCT*.json'")
    ap.add_argument("--out", required=True)
    ap.add_argument("--date", default="2026-12-01")
    a = ap.parse_args()
    sys.path.insert(0, os.path.abspath(a.repo))
    from ctgov import mapper
    labels = {}
    for line in gzip.open(os.path.join(a.run, "ctgov", "labels.jsonl.gz"), "rt"):
        x = json.loads(line)
        labels[x["nct"]] = x
    card = json.load(open(os.path.join(a.run, "ctgov", "classifier.json")))
    by = f"model:{card['model']}@{card['revision'][:12]}"
    files = {os.path.basename(f)[:-5]: f for f in sorted(glob.glob(a.raw))}
    out = {}
    for nct, f in sorted(files.items()):
        lab = labels.get(nct)
        if not lab:
            continue
        rec, why = mapper.map_study(json.load(open(f)), lab["labels"], labelled_by=by, retrieved=a.date, added=a.date,
                                    scores=lab.get("scores"))
        out[nct] = [rec, str(why) if why else None]
    # as the run does (ctgov/run.py, mapper 0.5): a trial whose sentence is another's names its registry number. The run sees
    # every trial, the re-map only the fetched ones, so a twin outside the fetched set shows as a difference in the run diff.
    import collections
    same = collections.Counter(r["summary"] for r, _ in out.values() if r)
    for nct, (rec, _) in out.items():
        if rec and same[rec["summary"]] > 1:
            lab = labels[nct]
            out[nct] = [mapper.map_study(json.load(open(files[nct])), lab["labels"], labelled_by=by, retrieved=a.date,
                                         added=a.date, scores=lab.get("scores"), name_entry=True)[0], None]
    json.dump(out, open(a.out, "w"))
    print(mapper.MAPPER, len(out), "trials re-mapped")


if __name__ == "__main__":
    main()
