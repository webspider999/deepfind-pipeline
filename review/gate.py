"""The gate's ledger: a record is checked once, and again only when what the checker saw changes (round 4, 3 Dec 2026).

Web, 3 Dec: a model checks every record that counts against its claim or is unclear before any ID; Opus 5.5 runs it.
The ledger keeps, per record, the fingerprint the checker saw and its verdict:
  content_hash  SHA-256 of the record as a reader sees it: every field but its own content_hash, dates.added and
                source.retrieved, which change on every run (a rerun of an unchanged record is not checked again)
  source_hash   SHA-256 of the source entry in the packet (any change to the registry entry or source row)
  model         the checker model
  brief         the brief's version ("v5"), from its title; only a new version, not an edit of wording, re-checks

  python -I review/gate.py select --packets DIR/packets_*.json --ledger L --model claude-opus-5-5 \
      --brief review/checker-brief.md --out-prefix DIR/todo_ --batch 500
  python -I review/gate.py record --packets ... --results R.json ... --ledger L --model ... --brief ... --run <run id>
  python -I review/gate.py status --packets ... --ledger L --model ... --brief ... --out status.json

status sorts every packet's record: pass (`ok`), wording (`unclear`: a known limit only with Web's agreement), hold
(`misleading` or `wrong`), unchecked (no verdict for its current fingerprint). Errors, unparsed replies and records left
out at the cap are never written to the ledger, so the next run checks them again.
"""
import argparse
import hashlib
import json
import re
import sys

VERDICTS = {"ok", "misleading", "wrong", "unclear"}
STATE = {"ok": "pass", "unclear": "wording", "misleading": "hold", "wrong": "hold"}


def brief_version(path: str) -> str:
    # a point version is a version (L-check-39, 6 Dec 2026: brief v5.1 of f195d0d was refused here, unseen, because
    # no gate had run since it was written)
    # a brief for another kind of record carries its name, "(papers v1)", so two briefs never share a pass (1 Jan 2027)
    m = re.search(r"\((?:(\w+) )?v(\d+(?:\.\d+)*)\)", open(path).readline())
    if not m:
        sys.exit(f"refused: {path} has no version in its title, e.g. '# Reader audit: procedure (v5)'")
    return (m.group(1).lower() + "-" if m.group(1) else "") + "v" + m.group(2)


def reading_hash(rec: dict) -> str:
    r = json.loads(json.dumps(rec))
    r.pop("content_hash", None)
    (r.get("dates") or {}).pop("added", None)
    (r.get("source") or {}).pop("retrieved", None)
    return hashlib.sha256(json.dumps(r, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def source_hash(packet: dict) -> str:
    return hashlib.sha256(json.dumps(packet.get("source"), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def fingerprint(packet: dict, model: str, brief: str) -> dict:
    rec = packet["record"]
    return {"id": rec["id"], "content_hash": reading_hash(rec), "source_hash": source_hash(packet),
            "model": model, "brief": brief}


def key(fp: dict) -> tuple:
    return fp["id"], fp["content_hash"], fp["source_hash"], fp["model"], fp["brief"]


def load_ledger(path: str) -> dict:
    out = {}
    try:
        for line in open(path):
            if line.strip():
                e = json.loads(line)
                out[key(e)] = e
    except FileNotFoundError:
        pass
    return out


def load(files: list) -> list:
    return [x for f in files for x in json.load(open(f))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["select", "record", "status"])
    ap.add_argument("--packets", nargs="+", required=True)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--brief", required=True)
    ap.add_argument("--results", nargs="*", default=[])
    ap.add_argument("--run", default="")
    ap.add_argument("--out-prefix")
    ap.add_argument("--out")
    ap.add_argument("--batch", type=int, default=500)
    a = ap.parse_args()
    brief = brief_version(a.brief)
    packets = load(a.packets)
    ledger = load_ledger(a.ledger)
    fps = {p["record"]["id"]: fingerprint(p, a.model, brief) for p in packets}

    if a.command == "select":
        todo = [p for p in packets if key(fps[p["record"]["id"]]) not in ledger]
        for n in range(0, len(todo), a.batch):
            json.dump(todo[n:n + a.batch], open(f"{a.out_prefix}{n // a.batch + 1}.json", "w"), ensure_ascii=False)
        print(f"{len(todo)} of {len(packets)} records need the check ({len(packets) - len(todo)} already checked "
              f"as they are now, by {a.model}, brief {brief})")
        return 0

    if a.command == "record":
        added = 0
        with open(a.ledger, "a") as out:
            for r in load(a.results):
                if r.get("verdict") not in VERDICTS or r.get("model") != a.model or r["id"] not in fps:
                    continue
                e = dict(fps[r["id"]], verdict=r["verdict"], problems=r.get("problems", []),
                         classes=r.get("classes", []), run=a.run)
                if r["verdict"] != "ok" and r.get("only_the_count"):      # 2 Jan 2027: the text stands, only the answer is disputed
                    e.update(only_the_count=True, count_should_be=r.get("count_should_be"))
                out.write(json.dumps(e, ensure_ascii=False) + "\n")
                added += 1
        print(f"{added} verdicts written to the ledger")
        return 0

    status = {"pass": [], "wording": [], "hold": [], "unchecked": []}
    for p in packets:
        e = ledger.get(key(fps[p["record"]["id"]]))
        status[STATE[e["verdict"]] if e else "unchecked"].append(p["record"]["id"])
    print(", ".join(f"{k} {len(v)}" for k, v in status.items()))
    if a.out:
        json.dump(status, open(a.out, "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
