"""Map the Null Registry onto the record format and write a report.

  python -m nullreg.run --source data/nullreg/source --out data/nullreg

SOURCE holds repo.tar.gz (the registry's Git repository at one commit) and fetch.json (what nullreg.fetch read).
The archive is read in memory: only registry/records/**.json and registry/verifications/**.json are opened, and
nothing from it is written to disk or run.

Writes:
  OUT/records.jsonl.gz       every mapped record (draft IDs from 9,300,000,000 up: never issued)
  OUT/review/left-out.jsonl  every record not taken in, with the reason
  OUT/report.json, OUT/report.md
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import re
import sys
import tarfile
import time
from pathlib import Path

from .mapper import ID_RE, MAPPER, check, map_record
from ctgov.nrr_import import nrr

PATH_RE = re.compile(r"registry/(records|verifications)/[0-9a-f]{2}/([0-9a-f]{64})\.json")


def read_repo(archive: Path) -> tuple[dict, dict]:
    """{path: parsed JSON} for the record and verification files in the archive, keyed by repo-relative path."""
    records, verifications = {}, {}
    with tarfile.open(archive, "r:gz") as t:
        for m in t.getmembers():
            if not m.isfile():
                continue
            rel = m.name.split("/", 1)[1] if "/" in m.name else m.name  # drop GitHub's top folder
            if not PATH_RE.fullmatch(rel):
                continue
            try:
                data = json.loads(t.extractfile(m).read().decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                data = None
            (records if "/records/" in rel else verifications)[rel] = data
    return records, verifications


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    src, out = Path(a.source), Path(a.out)
    meta = json.loads((src / "fetch.json").read_text())
    commit = meta["commit"]
    retrieved = meta.get("retrieved") or time.strftime("%Y-%m-%d", time.gmtime())
    added = time.strftime("%Y-%m-%d", time.gmtime())
    files, vfiles = read_repo(src / "repo.tar.gz")

    # Verifications count only when their own hash and signature hold (same construction, nrv: prefix).
    confirms, refutes, bad_v = collections.defaultdict(list), collections.defaultdict(list), 0
    for rel, v in vfiles.items():
        if not isinstance(v, dict) or "tombstone_version" in v or not str(v.get("id", "")).startswith("nrv:"):
            bad_v += 1
            continue
        if check(dict(v, id="nr:" + v["id"][4:]), PATH_RE.fullmatch(rel).group(2)):
            bad_v += 1
            continue
        (confirms if v.get("verdict") == "confirmed" else refutes)[v.get("references")].append(v)

    superseded = {}
    for rel, r in files.items():
        sup = ((r or {}).get("provenance") or {}).get("supersedes") if isinstance(r, dict) else None
        if sup:
            superseded[sup] = r.get("id")

    records, left, reasons, ids = [], [], collections.Counter(), set()

    def leave(rel, nr_id, why):
        reasons[why] += 1
        left.append({"file": rel, "id": nr_id, "reason": why})

    for rel in sorted(files):
        r = files[rel]
        nr_id = r.get("id") if isinstance(r, dict) else None
        if not isinstance(r, dict):
            leave(rel, None, "not a JSON object")
            continue
        if "tombstone_version" in r:
            leave(rel, nr_id, "tombstoned by the registry (body removed)")
            continue
        problem = check(r, PATH_RE.fullmatch(rel).group(2))
        if problem:
            leave(rel, nr_id, problem)
            continue
        if nr_id in superseded:
            leave(rel, nr_id, f"superseded by {superseded[nr_id]}")
            continue
        if refutes.get(nr_id):
            leave(rel, nr_id, "refuted by a verification record: a person at DeepFind must look")
            continue
        rec, why = map_record(r, commit=commit, path=rel, retrieved=retrieved, added=added,
                              confirmations=confirms.get(nr_id))
        if rec is None:
            leave(rel, nr_id, why)
            continue
        errors, _ = nrr.validate(rec)
        if errors:
            raise SystemExit(f"invalid record for {nr_id}: {errors}")
        if rec["id"] in ids:
            raise SystemExit(f"draft ID clash: {rec['id']} ({nr_id})")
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
    lab = lambda k: c(r["source"]["original_labels"].get(k) for r in records)  # noqa: E731
    report = {
        "mapper": MAPPER, "repo": meta.get("repo"), "commit": commit, "commit_date": meta.get("commit_date"),
        "retrieved": retrieved, "record_files": len(files), "verification_files": len(vfiles),
        "verifications_not_valid": bad_v, "records": len(records), "left_out": dict(reasons.most_common()),
        "by_domain": dict(lab("problem.fingerprint.domain")), "by_mode": dict(lab("failure.mode")),
        "by_scope": dict(c(r["transferability"]["scope"] for r in records)),
        "by_tier": dict(c(r["confidence_tier"] for r in records)),
        "by_author_confidence": dict(lab("confidence.level")),
        "by_author": dict(lab("provenance.author.model")),
        "by_performed_by": dict(c(r["performed_by"] for r in records)),
        "with_detail": sum(r["source"]["changes"].find("approach.detail.") >= 0 for r in records),
    }
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    md = [f"# Null Registry run ({MAPPER})", "",
          f"Repository {meta.get('repo')} at commit {commit[:12]} ({meta.get('commit_date')}); read {retrieved}.", "",
          f"- record files: {len(files)}; verification files: {len(vfiles)} ({bad_v} not valid)",
          f"- records: {len(records)}",
          "- domains: " + ", ".join(f"{k} {v}" for k, v in report["by_domain"].items()),
          "- failure modes: " + ", ".join(f"{k} {v}" for k, v in report["by_mode"].items()),
          "- scope: " + ", ".join(f"{k} {v}" for k, v in report["by_scope"].items()),
          "- tiers: " + ", ".join(f"{k} {v}" for k, v in report["by_tier"].items()),
          "- the authors' own confidence (kept, not used): " + ", ".join(f"{k} {v}" for k, v in report["by_author_confidence"].items()),
          "- authors: " + "; ".join(f"{k} {v}" for k, v in report["by_author"].items()),
          "- left out:" + ("" if reasons else " none")]
    md += [f"  - {k}: {v}" for k, v in reasons.most_common()]
    (out / "report.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
