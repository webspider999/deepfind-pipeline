"""Download the Null Registry: its public index, every record file the index points to, and its spec.

Null Registry records are CC0. This workspace cannot reach nullregistry.org, so the `nullregistry` workflow
runs this on GitHub's runners. Every file's SHA-256 goes to OUT/fetch.json.

Usage: python -m nullreg.fetch --out data/nullreg/source
"""
import argparse
import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://nullregistry.org/"
INDEX = BASE + "registry-index.json"
SPEC = BASE + "SPEC.md"
# The site's landing page names this public Git repository as the registry itself (one JSON file per record,
# with the full record: environment, detail, evidence, created date, provenance, signature). The index above
# carries only a summary of each record.
REPO = "therealcodyinman/nullregistry"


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


PROBES = ["", "index.html", "v1/search?domain=software", "v1/search", "registry/", "records/", "schema.json",
          "nrs-0.1.schema.json", "robots.txt", "sitemap.xml"]
RECORD_PATHS = ["records/{h}.json", "r/{h}.json", "registry/{h}.json", "records/nr-sha256-{h}.json",
                "registry/records/{h}.json", "v1/records/{h}"]


def probe(url):
    """GET a URL that may not exist; return (status, bytes) without raising."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "deepfind-pipeline"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, b""
    except Exception as exc:  # noqa: BLE001
        return str(exc)[:80], b""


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
    # The index carries a summary of each record (no environment, detail, evidence, provenance or date).
    # Look for the full records: the spec's query endpoint, and a few likely per-record paths for one record.
    probes = {}
    (out / "probe").mkdir(exist_ok=True)
    first = (index.get("records") or [{}])[0].get("id", "").split(":")[-1]
    tries = [BASE + p for p in PROBES] + [BASE + p.format(h=first) for p in RECORD_PATHS if first]
    for url in tries:
        status, body = probe(url)
        probes[url] = {"status": status, "bytes": len(body), "start": body[:120].decode("utf-8", "replace")}
        if status == 200 and body:
            name = urllib.parse.quote(url[len(BASE):] or "root", safe="")[:120]
            (out / "probe" / name).write_bytes(body)
    (out / "probe.json").write_text(json.dumps(probes, indent=1))
    print(json.dumps({u: (v["status"], v["bytes"]) for u, v in probes.items()}, indent=1))
    # The full records: the repository at its current main commit.
    repo = {}
    try:
        commit = json.loads(get(f"https://api.github.com/repos/{REPO}/commits/main"))
        sha = commit["sha"]
        tar = get(f"https://codeload.github.com/{REPO}/tar.gz/{sha}")
        (out / "repo.tar.gz").write_bytes(tar)
        files["repo.tar.gz"] = hashlib.sha256(tar).hexdigest()
        repo = {"repo": f"https://github.com/{REPO}", "commit": sha,
                "commit_date": commit.get("commit", {}).get("committer", {}).get("date")}
        print("repository", repo)
    except Exception as exc:  # noqa: BLE001
        print("could not fetch the repository:", exc)
    meta = {"index": INDEX, **repo, "retrieved": time.strftime("%Y-%m-%d", time.gmtime()), "files": files,
            "linked_record_files": len(seen)}
    (out / "fetch.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps({k: v for k, v in meta.items() if k != "files"}, indent=1), len(files), "files")


if __name__ == "__main__":
    main()
