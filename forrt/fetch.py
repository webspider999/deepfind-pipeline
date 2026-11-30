"""Download the latest FLoRA and FReD releases from Zenodo, with what is needed to cite them.

FLoRA (FORRT Library of Replication Attempts) and FReD (FORRT Replication Database) are
CC BY 4.0. Their Zenodo records are resolved to the latest version; the version, DOI, licence
and a SHA-256 of every file are written to OUT/fetch.json so a run says exactly what it read.

Usage: python -m forrt.fetch --out work/forrt
"""
import argparse
import hashlib
import json
import time
import urllib.request
from pathlib import Path

RECORDS = {
    # name: (Zenodo record or concept id, files to keep)
    "flora": ("24477135", None),          # every file of the release (flora.csv, CODEBOOK.md, ...)
    "fred": ("24461606", None),
}
API = "https://zenodo.org/api/records/"


def get(url, tries=5):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "deepfind-pipeline (https://github.com/webspider999/deepfind-pipeline)"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception as exc:  # noqa: BLE001 - retried, then raised
            if i == tries - 1:
                raise
            print(f"retry {i + 1} for {url}: {exc}")
            time.sleep(5 * (i + 1))


def latest(record_id):
    rec = json.loads(get(API + record_id))
    try:
        newest = json.loads(get(API + record_id + "/versions/latest"))
        if newest.get("id"):
            rec = newest
    except Exception as exc:  # noqa: BLE001
        print(f"could not resolve the latest version of {record_id}, using it as given: {exc}")
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    meta = {}
    for name, (rid, keep) in RECORDS.items():
        rec = latest(rid)
        folder = out / name
        folder.mkdir(parents=True, exist_ok=True)
        files = {}
        for f in rec.get("files", []):
            key = f["key"]
            if keep and key not in keep:
                continue
            data = get(f["links"]["self"])
            (folder / key).write_bytes(data)
            files[key] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            print(name, key, len(data))
        md = rec.get("metadata", {})
        meta[name] = {
            "record_id": str(rec.get("id")), "asked_for": rid, "doi": rec.get("doi") or md.get("doi"),
            "concept_doi": rec.get("conceptdoi"), "title": md.get("title"), "version": md.get("version"),
            "publication_date": md.get("publication_date"), "licence": (md.get("license") or {}).get("id"),
            "url": rec.get("links", {}).get("html"), "files": files,
            "creators": [c.get("name") for c in md.get("creators", [])],
        }
    meta["retrieved"] = time.strftime("%Y-%m-%d", time.gmtime())
    (out / "fetch.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(json.dumps({k: (v if k == "retrieved" else {x: v[x] for x in ("record_id", "version", "licence")}) for k, v in meta.items()}, indent=1))


if __name__ == "__main__":
    main()
