"""Download the Null Registry: its public index, every record file the index points to, and its spec.

Null Registry records are CC0. This workspace cannot reach nullregistry.org, so the `nullregistry` workflow
runs this on GitHub's runners. Every file's SHA-256 goes to OUT/fetch.json.

Usage: python -m nullreg.fetch --out data/nullreg/source
"""
import argparse
import hashlib
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://nullregistry.org/"
INDEX = BASE + "registry-index.json"
SPEC = BASE + "SPEC.md"


def get(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "deepfind-pipeline (https://github.com/webspider999/deepfind-pipeline)"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception as exc:  # noqa: BLE001 - retried, then raised
            if i == tries - 1:
                raise
            print(f"retry {i + 1} for {url}: {exc}")
            time.sleep(3 * (i + 1))


def links(obj):
    """Every string in the index that names a .json file on the registry (absolute or relative)."""
    if isinstance(obj, dict):
        for v in obj.values():
            yield from links(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from links(v)
    elif isinstance(obj, str) and obj.endswith(".json") and not obj.startswith("sha256:"):
        url = urllib.parse.urljoin(BASE, obj)
        if urllib.parse.urlparse(url).netloc.endswith("nullregistry.org"):
            yield url


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    (out / "records").mkdir(parents=True, exist_ok=True)
    files = {}
    raw = get(INDEX)
    (out / "registry-index.json").write_bytes(raw)
    files["registry-index.json"] = hashlib.sha256(raw).hexdigest()
    try:
        spec = get(SPEC)
        (out / "SPEC.md").write_bytes(spec)
        files["SPEC.md"] = hashlib.sha256(spec).hexdigest()
    except Exception as exc:  # noqa: BLE001
        print("no SPEC.md:", exc)
    index = json.loads(raw)
    seen = sorted(set(links(index)) - {INDEX})[:500]
    for url in seen:
        try:
            data = get(url)
        except Exception as exc:  # noqa: BLE001
            print("could not fetch", url, exc)
            continue
        name = urllib.parse.urlparse(url).path.strip("/").replace("/", "__")
        (out / "records" / name).write_bytes(data)
        files["records/" + name] = hashlib.sha256(data).hexdigest()
    meta = {"index": INDEX, "retrieved": time.strftime("%Y-%m-%d", time.gmtime()), "files": files,
            "linked_record_files": len(seen)}
    (out / "fetch.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps({k: v for k, v in meta.items() if k != "files"}, indent=1), len(files), "files")


if __name__ == "__main__":
    main()
