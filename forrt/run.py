"""Map FReD onto the record format and write a report.

  python -m forrt.run --source data/forrt/source --out data/forrt

SOURCE holds fred/fred.csv (the FReD release from Zenodo) and fetch.json (what forrt.fetch read). When the
FLoRA release is there too (flora/flora.csv), its size is reported beside FReD's, to reconcile the counts.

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

from .mapper import MAPPER, map_row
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

    records, left, reasons, ids = [], [], collections.Counter(), set()
    for row in rows:
        rec, why = map_row(row, retrieved=retrieved, added=added, release=release)
        if rec is None:
            reasons[why] += 1
            left.append({"effect_uid": row.get("effect_uid"), "reported_success": row.get("reported_success"), "reason": why})
            continue
        errors, _ = nrr.validate(rec)
        if errors:
            raise SystemExit(f"invalid record for {row.get('effect_uid')}: {errors}")
        if rec["id"] in ids:
            raise SystemExit(f"draft ID clash: {rec['id']} ({row.get('effect_uid')})")
        ids.add(rec["id"])
        records.append(rec)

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
        "by_outcome": dict(c(r["source"]["original_labels"]["reported_success"] for r in records)),
        "by_tier": dict(c(r["confidence_tier"] for r in records)),
        "by_field": dict(c(r.get("field", "none") for r in records).most_common(12)),
        "with_effect": sum("effect" in r["outcome"] for r in records),
        "with_quote": sum("In their words" in r["outcome"]["description"] for r in records),
        "summary_kind": dict(c("topic" if r["summary"].startswith("A finding on ") else "description" for r in records)),
    }
    flora = src / "flora" / "flora.csv"
    if flora.exists():
        frows = read_csv(flora)
        report["flora_rows"] = len(frows)
        report["flora_columns"] = list(frows[0].keys()) if frows else []
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    md = [f"# FORRT run ({MAPPER})", "", f"FReD release {report['fred_release']} ({report['fred_doi']}), read {retrieved}.", "",
          f"- FReD rows: {len(rows):,}", f"- records: {len(records):,}"]
    md += [f"  - {k}: {v:,}" for k, v in report["by_outcome"].items()]
    md += [f"- tiers: " + ", ".join(f"{k} {v:,}" for k, v in report["by_tier"].items()), "- left out:"]
    md += [f"  - {k}: {v:,}" for k, v in reasons.most_common()]
    (out / "report.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
