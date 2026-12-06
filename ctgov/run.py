"""Map fetched, classified trials onto the record format and write a report.

  python -m ctgov.run --studies work/studies.jsonl --labels work/labels.jsonl --out data/ctgov

Writes:
  OUT/records.jsonl.gz   every mapped record (draft IDs, DF9 + the NCT number)
  OUT/labels.jsonl.gz    the classifier's labels and scores for every trial (fix 8)
  OUT/review/            for a person: every record that counts against its claim, every held trial with the
                         words that held it, and every skipped trial with its reason (fixes 3, 8; 0.3 fix 9)
  OUT/sample/<ID>.json   a fixed random sample for the Day 7 review
  OUT/report.json        counts: fetched, mapped, skipped by reason, by stop reason, by tier
  OUT/report.md          the same, readable
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import random
import sys
import time
from pathlib import Path

from .mapper import HOLD, MAPPER, map_study
from .outside import Outside
from .nrr_import import nrr


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--studies", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--sample", type=int, default=100)
    ap.add_argument("--seed", type=int, default=29112026)
    a = ap.parse_args(argv)

    studies_meta = json.loads(Path(a.studies).with_suffix(".meta.json").read_text()) \
        if Path(a.studies).with_suffix(".meta.json").exists() else {}
    card = json.loads(Path(a.labels).with_suffix(".model.json").read_text())
    labelled_by = f"model:{card['model']}@{card['revision'][:12]}"
    labels, label_rows = {}, {}
    for line in Path(a.labels).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        labels[row["nct"]] = row["labels"]
        label_rows[row["nct"]] = row

    studies = [json.loads(l) for l in Path(a.studies).read_text(encoding="utf-8").splitlines() if l.strip()]
    studies.sort(key=lambda s: s["protocolSection"]["identificationModule"]["nctId"])
    retrieved = studies_meta.get("retrieved") or time.strftime("%Y-%m-%d", time.gmtime())
    added = time.strftime("%Y-%m-%d", time.gmtime())

    records, skips, held, skipped = [], collections.Counter(), [], []
    for s in studies:
        nct = s["protocolSection"]["identificationModule"]["nctId"]
        rec, why = map_study(s, labels.get(nct), labelled_by=labelled_by, retrieved=retrieved, added=added,
                             scores=(label_rows.get(nct) or {}).get("scores"))
        if rec:
            records.append(rec)
            continue
        skips[why.split(":")[0] if why.startswith("invalid") else str(why)] += 1
        row = {"nct": nct, "reason": str(why), "detail": getattr(why, "detail", None),
               "whyStopped": s["protocolSection"]["statusModule"].get("whyStopped")}
        if why.startswith(HOLD):
            held.append(row | {"labels": labels.get(nct), "scores": (label_rows.get(nct) or {}).get("scores")})
        else:
            skipped.append(row)

    by_nct = {s["protocolSection"]["identificationModule"]["nctId"]: s for s in studies}
    # Mapper 0.13 (round 5; format 0.1.3): a stop counting against its claim is read across the registry's other entries
    # (ctgov/outside.py); where they show it may rest on evidence from outside the trial, the trial is mapped again so.
    outside, ev_by_nct = Outside(by_nct), {}
    for i, r in enumerate(records):
        ev = outside.evidence(r)
        if ev:
            ev_by_nct[r["source"]["record_id"]] = ev
            nct = r["source"]["record_id"]
            rec, why2 = map_study(by_nct[nct], labels.get(nct), labelled_by=labelled_by, retrieved=retrieved, added=added,
                                  scores=(label_rows.get(nct) or {}).get("scores"), outside_evidence=ev)
            records[i] = rec if rec else r
            if not rec:
                print(f"{nct}: read as resting on outside evidence, then {why2}; kept as first mapped")
    # Two records must never share a sentence or a claim: a reader, or a model, could not tell them apart (mapper 0.5;
    # mapper 0.13: claims too). Twins are told apart first by the enrolment and the official title, and only where those
    # are the same too by the registry number (name_entry="number").
    twinned = {}
    for level in (True, "number"):
        lines_ = collections.Counter(r["summary"] for r in records)
        claims_ = collections.Counter(r["claim"] for r in records)
        for i, r in enumerate(records):
            nct = r["source"]["record_id"]
            # a part told apart at the first level stays so at the next (mapper 0.13.1)
            parts = tuple(p for p, c in (("summary", lines_[r["summary"]]), ("claim", claims_[r["claim"]]))
                          if c > 1 or p in twinned.get(nct, ()))
            if parts and level is True:
                twinned[nct] = parts
            if level != True and not (lines_[r["summary"]] > 1 or claims_[r["claim"]] > 1):
                continue
            if parts:
                nct = r["source"]["record_id"]
                rec, _ = map_study(by_nct[nct], labels.get(nct), labelled_by=labelled_by, retrieved=retrieved, added=added,
                                   scores=(label_rows.get(nct) or {}).get("scores"), name_entry=level, twin_parts=parts,
                                   outside_evidence=ev_by_nct.get(nct))
                records[i] = rec or r

    out = Path(a.out)
    (out / "sample").mkdir(parents=True, exist_ok=True)
    for old in (out / "sample").glob("*.json"):
        old.unlink()
    with gzip.open(out / "records.jsonl.gz", "wt", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    # Fix 8: every trial's classifier labels and scores, so thresholds can be set from data.
    with gzip.open(out / "labels.jsonl.gz", "wt", encoding="utf-8") as f:
        for nct in sorted(label_rows):
            f.write(json.dumps(label_rows[nct], ensure_ascii=False) + "\n")
    # Fixes 3 and 8: what a person must look at before any ID is issued.
    (out / "review").mkdir(exist_ok=True)
    against = [{"id": r["id"], "nct": r["source"]["record_id"], "stop_reasons": r["stop_reasons"],
                "whyStopped": r["source"]["original_labels"]["whyStopped"],
                "scores": {k: v for k, v in ((label_rows.get(r["source"]["record_id"]) or {}).get("scores") or {}).items()
                           if v >= 0.05}}
               for r in records if r["counts_against_claim"] == "yes"]
    # Mapper 0.7: every trial whose stop reason DeepFind's rules read in place of the classifier, for a person to check.
    relabelled = [{"id": r["id"], "nct": r["source"]["record_id"], "stop_reasons": r["stop_reasons"],
                   "counts_against_claim": r["counts_against_claim"],
                   "whyStopped": r["source"]["original_labels"]["whyStopped"],
                   "rules_read": r["outcome"]["description"].split("Results posted on ClinicalTrials.gov: ")[-1][4:].strip()}
                  for r in records if r["stop_reasons_by"].startswith("rules:")]
    for name, rows in (("counts-against.jsonl", against), ("held.jsonl", held), ("skipped.jsonl", skipped),
                       ("read-by-rules.jsonl", relabelled)):
        (out / "review" / name).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows))
    rng = random.Random(a.seed)
    for r in rng.sample(records, min(a.sample, len(records))):
        (out / "sample" / f"{r['id']}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n")

    by_reason = collections.Counter(c for r in records for c in r["stop_reasons"])
    report = {
        "mapper": MAPPER,
        "run_date": added,
        "source": studies_meta,
        "classifier": card,
        "studies_read": len(studies),
        "records_mapped": len(records),
        "summaries_shared": sum(n for n in collections.Counter(r["summary"] for r in records).values() if n > 1),
        "skipped": dict(skips.most_common()),
        "by_status": dict(collections.Counter(r["source"]["original_labels"]["overallStatus"] for r in records)),
        "counts_against_claim": dict(collections.Counter(r["counts_against_claim"] for r in records)),
        "by_stop_reason": dict(by_reason.most_common()),
        "several_stop_reasons": sum(1 for r in records if len(r["stop_reasons"]) > 1),
        "by_tier": dict(collections.Counter(r["confidence_tier"] for r in records)),
        "review_counts_against": len(against),
        "review_held": len(held),
        "stop_reasons_by": dict(collections.Counter(r["stop_reasons_by"].split("@")[0] for r in records)),
        "review_read_by_rules": len(relabelled),
        "held_by_reason": dict(collections.Counter(h["reason"] for h in held).most_common()),
        "sample_size": min(a.sample, len(records)),
        "sample_seed": a.seed,
    }
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")

    def table(d):
        return "\n".join(f"| {k} | {v:,} |" for k, v in d.items())
    md = f"""# ClinicalTrials.gov stopped trials: mapping report

{MAPPER}, run {added}. Classifier: `{card['model']}` revision `{card['revision']}` ({'multi-label' if card['multi_label'] else 'single-label'}, threshold {card['threshold']}).

Source: {studies_meta.get('api', 'ClinicalTrials.gov API v2')}, statuses {studies_meta.get('filter', 'TERMINATED,WITHDRAWN')}, {studies_meta.get('total_in_registry', '?')} in the registry, {len(studies):,} read on {retrieved}.

**{len(records):,} records mapped**; {sum(skips.values()):,} skipped. All IDs are drafts (DF9 + the NCT number, never issued).

For review before any ID is issued: {len(against):,} records that count against their claim (`review/counts-against.jsonl`), {len(held):,} held trials (`review/held.jsonl`) and {len(relabelled):,} trials whose stop reason DeepFind's rules read in place of the classifier (`review/read-by-rules.jsonl`).

## Counts against the claim

| | Records |
|---|---|
{table(report['counts_against_claim'])}

## Stop reasons (a record can have several; {report['several_stop_reasons']:,} do)

| Category | Records |
|---|---|
{table(report['by_stop_reason'])}

## Held for a person, and why

| Reason | Trials |
|---|---|
{table(report['held_by_reason'])}

## Skipped, and why

| Reason | Trials |
|---|---|
{table(report['skipped'])}

## Status and tier

| | Records |
|---|---|
{table(report['by_status'])}
{table(report['by_tier'])}
"""
    (out / "report.md").write_text(md)
    print(json.dumps({k: report[k] for k in ("studies_read", "records_mapped", "counts_against_claim")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
