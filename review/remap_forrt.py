"""Re-map FReD and FLoRA with a given checkout of this repo, for the gold set (FORRT mapper 0.8, Day 15).

  python -I review/remap_forrt.py --repo <checkout> --source <dir with fred/, flora/, openalex.json, fetch.json> --out remap.json

Output, as review/remap.py gives for ClinicalTrials.gov: {source ID: [record or null, reason left out or null]}, one key per
FReD effect ID and per FLoRA ID, so review/gold.py reads it unchanged. A reason "held for a person: ..." is given as
"held for review: ..." (gold.py's `held`).
"""
import argparse
import gzip
import json
import os
import subprocess
import sys
import tempfile


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--source", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-m", "forrt.run", "--source", os.path.abspath(a.source), "--out", tmp],
                       cwd=os.path.abspath(a.repo), check=True, stdout=subprocess.DEVNULL)
        out = {}
        for line in gzip.open(os.path.join(tmp, "records.jsonl.gz"), "rt"):
            r = json.loads(line)
            for sid in r["source"]["record_id"].split(", "):
                out[sid] = [r, None]
        for line in open(os.path.join(tmp, "review", "left-out.jsonl")):
            x = json.loads(line)
            sid = x.get("effect_uid") or x.get("flora_id")
            why = x["reason"].replace("held for a person: ", "held for review: ", 1)
            if sid and sid not in out:
                out[sid] = [None, why]
    json.dump(out, open(a.out, "w"))
    print(f"{len(out)} source IDs")


if __name__ == "__main__":
    main()
