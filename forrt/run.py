"""Map FReD onto the record format and write a report.

  python -m forrt.run --source data/forrt/source --out data/forrt

SOURCE holds fred/fred.csv (the FReD release from Zenodo), flora/flora.csv (the FLoRA release), openalex.json (OpenAlex's
classification of the original papers that have no field) and fetch.json (what forrt.fetch read). FReD is mapped first, one
record per finding per study of a replication report (FReD's rows for its several effects are one attempt); then every
FLoRA pair that FReD does not hold.

Writes:
  OUT/records.jsonl.gz   every mapped record (draft IDs from 9,100,000,000 up: never issued)
  OUT/review/left-out.jsonl  every FReD row not taken in, with the reason
  OUT/report.json, OUT/report.md
"""
from __future__ import annotations

import argparse
import collections
import csv
import gzip
import json
import sys
import time
from pathlib import Path

from .mapper import FLORA_NAME, MAPPER, field_lookup, fred_keys, map_flora_row, map_fred, report_kinds, shared_words, telling_apart
from ctgov.nrr_import import nrr

csv.field_size_limit(sys.maxsize)


def read_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    src, out = Path(a.source), Path(a.out)
    meta = json.loads((src / "fetch.json").read_text()) if (src / "fetch.json").exists() else {}
    fred_meta = meta.get("fred", {})
    release = {"version": fred_meta.get("version"), "doi": fred_meta.get("doi"),
               "url": ("https://doi.org/" + fred_meta["doi"]) if fred_meta.get("doi") else None}
    retrieved = meta.get("retrieved") or time.strftime("%Y-%m-%d", time.gmtime())
    added = time.strftime("%Y-%m-%d", time.gmtime())
    rows = read_csv(src / "fred" / "fred.csv")

    oa_path = src / "openalex.json"
    openalex = json.loads(oa_path.read_text()) if oa_path.exists() else None
    fields = field_lookup(rows, openalex)
    kinds = report_kinds(openalex)         # mapper 0.4: what kind of work each report is, for the tier

    records, left, reasons, ids = [], [], collections.Counter(), set()
    fred_records, fred_left = map_fred(rows, retrieved=retrieved, added=added, release=release, fields=fields, kinds=kinds)
    for row, why in fred_left:
        reasons[why] += 1
        left.append({"effect_uid": row.get("effect_uid"), "reported_success": row.get("reported_success"), "reason": why})
    for rec in fred_records:
        errors, _ = nrr.validate(rec)
        if errors:
            raise SystemExit(f"invalid record for {rec['source']['record_id']}: {errors}")
        if rec["id"] in ids:
            raise SystemExit(f"draft ID clash: {rec['id']} ({rec['source']['record_id']})")
        ids.add(rec["id"])
        records.append(rec)

    flora = src / "flora" / "flora.csv"
    frows = read_csv(flora) if flora.exists() else []
    if frows:
        fl_meta = meta.get("flora", {})
        fl_release = {"version": fl_meta.get("version"), "doi": fl_meta.get("doi"),
                      "url": ("https://doi.org/" + fl_meta["doi"]) if fl_meta.get("doi") else None}
        pairs = set()
        for row in rows:
            pairs |= fred_keys(row)
        shared = shared_words([r for r in frows if (r.get("type") or "").lower() == "replication"])   # FORRT mapper 0.8
        for row in frows:
            rec, why = map_flora_row(row, retrieved=retrieved, added=added, release=fl_release, fred_pairs=pairs, fields=fields,
                                     kinds=kinds, shared=shared)
            if rec is None:
                reasons["FLoRA: " + why] += 1
                left.append({"flora_id": row.get("id"), "type": row.get("type"), "reason": why})
                continue
            errors, _ = nrr.validate(rec)
            if errors:
                raise SystemExit(f"invalid record for {row.get('id')}: {errors}")
            if rec["id"] in ids:
                raise SystemExit(f"draft ID clash: {rec['id']} ({row.get('id')})")
            ids.add(rec["id"])
            records.append(rec)

    # Two records must never share a sentence. A FLoRA record that shares one with another names what tells its report
    # apart: the words of the report's title that differ, or the report's DOI.
    by_id = {r["id"]: r for r in records}
    flora_rows = {row.get("id"): row for row in frows}
    for _ in range(2):
        seen = collections.defaultdict(list)
        for r in records:
            seen[r["summary"]].append(r)
        clash = [rs for rs in seen.values() if len(rs) > 1 and any(r["source"]["name"] == FLORA_NAME for r in rs)]
        if not clash:
            break
        for rs in clash:
            fl = [r for r in rs if r["source"]["name"] == FLORA_NAME]
            rws = [flora_rows[r["source"]["record_id"]] for r in fl]
            titles = [(row.get("title_r") or "").strip() for row in rws]
            if len(set(t.lower() for t in titles)) == len(titles) and all(titles):
                notes = [f"\"{t.rstrip('.')}\"" if len(t) <= 90 else f"\"{d}\"" for t, d in zip(titles, telling_apart(titles))]
            else:
                notes = ["DOI " + (row.get("doi_r") or row.get("url_r") or row.get("id")) for row in rws]
            for r, row, nt in zip(fl, rws, notes):
                new, why = map_flora_row(row, retrieved=retrieved, added=added, release=fl_release, fred_pairs=pairs,
                                         fields=fields, note=nt, kinds=kinds, shared=shared)
                if new is None:
                    raise SystemExit(f"{row.get('id')} could not be told apart: {why}")
                records[records.index(by_id[r["id"]])] = new
                by_id[r["id"]] = new
    out.mkdir(parents=True, exist_ok=True)
    (out / "review").mkdir(exist_ok=True)
    with gzip.open(out / "records.jsonl.gz", "wt", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(out / "review" / "left-out.jsonl", "w", encoding="utf-8") as f:
        for x in left:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    c = collections.Counter
    report = {
        "mapper": MAPPER, "fred_release": fred_meta.get("version"), "fred_doi": fred_meta.get("doi"),
        "flora_release": meta.get("flora", {}).get("version"), "retrieved": retrieved,
        "fred_rows": len(rows), "records": len(records), "left_out": dict(reasons.most_common()),
        "by_source": dict(c(r["source"]["name"] for r in records)),
        "by_outcome": dict(c(r["source"]["original_labels"].get("reported_success") or r["source"]["original_labels"].get("outcome")
                             or "reproduction: " + r["source"]["original_labels"].get("outcome_robustness", "") + " / "
                             + r["source"]["original_labels"].get("outcome_computation", "") for r in records)),
        "by_counts": dict(c(r["counts_against_claim"] for r in records)),
        "by_failure_type": dict(c(r["failure_type"] for r in records)),
        "by_tier": dict(c(r["confidence_tier"] for r in records)),
        "by_degree": dict(c(r.get("failure_degree", "none") for r in records)),
        "attempts_fred": len({(r["links"].get("tested_work"), r["links"].get("report")) for r in records
                              if r["source"]["name"].startswith("FORRT Replication")}),
        "report_types_known": len(kinds),
        "by_field": dict(c(r.get("field", "none") for r in records).most_common(12)),
        "with_effect": sum("effect" in r["outcome"] for r in records),
        "with_quote": sum("In their words" in r["outcome"]["description"] for r in records),
        "summary_kind": dict(c("topic" if r["summary"].startswith("A finding on ") else "description" for r in records)),
        "summaries_shared": sum(n for n in c(r["summary"] for r in records).values() if n > 1),
        "fred_effect_rows_in_records": sum(len(r["source"]["original_labels"]["effect_uid"]) if isinstance(r["source"]["original_labels"].get("effect_uid"), list) else 1
                                           for r in records if r["source"]["name"].startswith("FORRT Replication")),
        "field_from": dict(c("none" if not r.get("field") else "OpenAlex" if "field from OpenAlex" in r["source"]["changes"]
                             else "FReD, same original paper" if "field from FReD" in r["source"]["changes"] else "the source" for r in records)),
        "openalex": (openalex or {}).get("note") or ("works: " + str(len((openalex or {}).get("works", {}))) if openalex else "not fetched"),
    }
    if frows:
        report["flora_rows"] = len(frows)
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    md = [f"# FORRT run ({MAPPER})", "", f"FReD release {report['fred_release']} ({report['fred_doi']}); FLoRA release {report['flora_release']}; read {retrieved}.", "",
          f"- FReD rows: {len(rows):,}; FLoRA rows: {len(frows):,}", f"- records: {len(records):,} (FReD effect rows in them: {report['fred_effect_rows_in_records']:,})",
          f"- summary sentences shared by more than one record: {report['summaries_shared']:,}",
          "- field from: " + ", ".join(f"{k} {v:,}" for k, v in report["field_from"].items()) + f" (OpenAlex: {report['openalex']})"]
    md += [f"  - from {k}: {v:,}" for k, v in report["by_source"].items()]
    md += [f"  - {k}: {v:,}" for k, v in report["by_outcome"].items()]
    md += [f"- tiers: " + ", ".join(f"{k} {v:,}" for k, v in report["by_tier"].items()),
           f"- failure degree: " + ", ".join(f"{k} {v:,}" for k, v in report["by_degree"].items()),
           f"- FReD replication attempts (original and report pairs) in the records: {report['attempts_fred']:,}",
           f"- reports whose kind OpenAlex gives: {report['report_types_known']:,}", "- left out:"]
    md += [f"  - {k}: {v:,}" for k, v in reasons.most_common()]
    (out / "report.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
