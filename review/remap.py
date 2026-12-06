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
    ap.add_argument("--raw", help="glob of fetched registry entries, e.g. 'work/raw*/ctgov-raw/NCT*.json'")
    ap.add_argument("--studies", help="a whole fetch (ctgov-source or a run's studies.jsonl.gz): every trial, as a run sees them")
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
    studies = {}
    if a.studies:  # loop run 1, round 2 (L-check-9): the whole fetch, so every trial a rule can move is predicted
        op = gzip.open if a.studies.endswith(".gz") else open
        for line in op(a.studies, "rt"):
            st = json.loads(line)
            studies[st["protocolSection"]["identificationModule"]["nctId"]] = st
    if a.raw:
        for f in sorted(glob.glob(a.raw)):
            studies[os.path.basename(f)[:-5]] = json.load(open(f))
    out = {}
    for nct, st in sorted(studies.items()):
        lab = labels.get(nct)
        if not lab:
            continue
        rec, why = mapper.map_study(st, lab["labels"], labelled_by=by, retrieved=a.date, added=a.date,
                                    scores=lab.get("scores"))
        out[nct] = [rec, str(why) if why else None]
    # as the run does (ctgov/run.py, mapper 0.13): a stop counting against its claim read across the other entries
    ev_by_nct = {}
    if hasattr(mapper, "OUTSIDE_ACROSS_READ"):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
        from ctgov.outside import Outside
        outside = Outside(studies)
        for nct, (rec, _) in list(out.items()):
            ev = outside.evidence(rec) if rec else None
            if ev:
                ev_by_nct[nct] = ev
                lab = labels[nct]
                r2, w2 = mapper.map_study(studies[nct], lab["labels"], labelled_by=by, retrieved=a.date, added=a.date,
                                          scores=lab.get("scores"), outside_evidence=ev)
                if r2:
                    out[nct] = [r2, None]
    # as the run does (ctgov/run.py, mapper 0.5): a trial whose sentence is another's names its registry number. The run sees
    # every trial, the re-map only the fetched ones, so a twin outside the fetched set shows as a difference in the run diff.
    import collections
    levels = (True, "number") if hasattr(mapper, "_compared_with") else (True,)    # mapper 0.13: claims too, two levels
    twinned = {}
    for level in levels:
        lines_ = collections.Counter(r["summary"] for r, _ in out.values() if r)
        claims_ = collections.Counter(r["claim"] for r, _ in out.values() if r) if len(levels) > 1 else collections.Counter()
        for nct, (rec, _) in out.items():
            # a part told apart at the first level stays so at the next (mapper 0.13.1: a twin's line went back to its
            # shared form when only its claim needed the registry number)
            parts = tuple(p for p, c in (("summary", lines_[rec["summary"]] if rec else 0),
                                         ("claim", claims_[rec["claim"]] if rec else 0)) if c > 1 or p in twinned.get(nct, ()))
            if rec and parts and level is True:
                twinned[nct] = parts
            if rec and level != True and not (lines_[rec["summary"]] > 1 or claims_[rec["claim"]] > 1):
                continue
            if rec and parts:
                lab = labels[nct]
                extra = {"twin_parts": parts} if len(levels) > 1 else {}
                out[nct] = [mapper.map_study(studies[nct], lab["labels"], labelled_by=by, retrieved=a.date,
                                             added=a.date, scores=lab.get("scores"), name_entry=level, **extra,
                                             **({"outside_evidence": ev_by_nct.get(nct)} if ev_by_nct.get(nct) else {}))[0] or rec,
                            None]
    json.dump(out, open(a.out, "w"))
    print(mapper.MAPPER, len(out), "trials re-mapped")


if __name__ == "__main__":
    main()
