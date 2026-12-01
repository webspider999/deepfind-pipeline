"""Download the latest FLoRA and FReD releases from Zenodo, with what is needed to cite them, and OpenAlex's classification
of the original papers they give no field for.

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


OPENALEX = "https://api.openalex.org/works"


def openalex(out: Path) -> dict:
    """OpenAlex's classification (primary topic: domain, field, subfield) of the original papers that FLoRA and FReD give
    no field for: FLoRA rows by their OpenAlex ID, FReD rows with no discipline by their DOI. OpenAlex's data is CC0.
    Mapper 0.4 (Day 7 review): also what kind of work each replication or reproduction report is (OpenAlex's `type`, and
    the type of the venue it appeared in), so the tier can tell a journal article from a thesis, a working paper or an
    unpublished manuscript (about 20 to 36 FLoRA records were `published` that were none of these).
    Written to OUT/openalex.json. If OpenAlex cannot be reached the run goes on: those records get no field, and the tier
    falls back to the report's DOI and reference."""
    import csv
    import sys
    import urllib.parse
    csv.field_size_limit(sys.maxsize)

    def rows(path):
        if not path.exists():
            return []
        with open(path, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def clean(v):
        v = (v or "").strip()
        return "" if v.upper() == "NA" else v

    ids, dois = set(), set()
    for r in rows(out / "flora" / "flora.csv"):
        w = clean(r.get("oa_work_id_o"))
        if w.startswith("W"):
            ids.add(w)
        elif clean(r.get("doi_o")).startswith("10."):
            dois.add(clean(r.get("doi_o")).lower())
        w = clean(r.get("oa_work_id_r"))      # the report: what kind of work it is
        if w.startswith("W"):
            ids.add(w)
        elif clean(r.get("doi_r")).startswith("10."):
            dois.add(clean(r.get("doi_r")).split()[0].lower())
    for r in rows(out / "fred" / "fred.csv"):
        if not clean(r.get("discipline")) and clean(r.get("doi_o")).startswith("10."):
            dois.add(clean(r.get("doi_o")).split()[0].lower())
        if clean(r.get("doi_r")).startswith("10."):
            dois.add(clean(r.get("doi_r")).split()[0].lower())
    works, errors = {}, []
    for kind, keys in (("openalex", sorted(ids)), ("doi", sorted(dois))):
        for i in range(0, len(keys), 50):
            batch = keys[i:i + 50]
            q = urllib.parse.urlencode({"filter": f"{kind}:" + "|".join(batch), "per-page": 50,
                                        "select": "id,doi,primary_topic,type,primary_location", "mailto": "deepfind-pipeline@users.noreply.github.com"})
            try:
                data = json.loads(get(f"{OPENALEX}?{q}"))
            except Exception as exc:  # noqa: BLE001 - recorded, the run goes on without these fields
                errors.append(f"{kind} batch {i // 50}: {exc}")
                continue
            for w in data.get("results", []):
                wid = (w.get("id") or "").rsplit("/", 1)[-1]
                t = w.get("primary_topic") or {}
                works[wid] = {"id": wid, "doi": (w.get("doi") or "").replace("https://doi.org/", "").lower() or None,
                              "topic": t.get("display_name"), "subfield": (t.get("subfield") or {}).get("display_name"),
                              "field": (t.get("field") or {}).get("display_name"), "domain": (t.get("domain") or {}).get("display_name"),
                              "type": w.get("type"),
                              "source_type": (((w.get("primary_location") or {}).get("source") or {}).get("type")),
                              "source_name": (((w.get("primary_location") or {}).get("source") or {}).get("display_name"))}
            time.sleep(0.2)
    res = {"source": OPENALEX, "licence": "CC0-1.0", "retrieved": time.strftime("%Y-%m-%d", time.gmtime()),
           "asked": {"openalex_ids": len(ids), "dois": len(dois)}, "found": len(works), "errors": errors, "works": works,
           "note": f"works: {len(works)} of {len(ids) + len(dois)} asked" + (f"; {len(errors)} batches failed" if errors else "")}
    (out / "openalex.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print("OpenAlex:", res["note"])
    return {k: res[k] for k in ("source", "licence", "retrieved", "asked", "found", "errors")}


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
    meta["openalex"] = openalex(out)
    (out / "fetch.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(json.dumps({k: (v if k in ("retrieved", "openalex") else {x: v[x] for x in ("record_id", "version", "licence")})
                      for k, v in meta.items()}, indent=1))


if __name__ == "__main__":
    main()
