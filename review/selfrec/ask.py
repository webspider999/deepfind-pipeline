"""Ask DeepFind's own negative knowledge before a change (Wang's loop: read what bears on it, adopt or reject each).

  python3 -I ask.py "a cut quote that drops the point" [--n 10] [--kind lesson|finding]

A plain BM25 ranking over each record's summary, outcome, method, tags and source note. This is a stand-in: the live
search refuses every one of these records (its build reads only ClinicalTrials.gov claims), which is itself a finding.
"""
import argparse
import collections
import glob
import json
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
STOP = set("a an the of in on to for and or is are was were be by with as at it its this that from not no".split())


def words(t):
    return [w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if w not in STOP and len(w) > 1]


def text(r):
    return " ".join([r["summary"], r["outcome"]["description"], r.get("method", {}).get("description", ""),
                     " ".join(t.replace("-", " ") for t in r.get("tags", [])), r["source"].get("changes", "")])


def load(out=os.path.join(HERE, "out")):
    rs = []
    for f in sorted(glob.glob(os.path.join(out, "*.jsonl"))):
        rs += [json.loads(l) for l in open(f)]
    return rs


class Index:
    def __init__(self, rs):
        self.rs = rs
        self.docs = [collections.Counter(words(text(r))) for r in rs]
        self.len = [sum(d.values()) for d in self.docs]
        self.avg = sum(self.len) / len(self.len)
        self.df = collections.Counter(w for d in self.docs for w in d)

    def ask(self, q, n=10, kind=None):
        qs = words(q)
        N, k1, b = len(self.docs), 1.4, 0.75
        out = []
        for i, d in enumerate(self.docs):
            r = self.rs[i]
            if kind and kind not in r["tags"]:
                continue
            s = 0.0
            for w in qs:
                if w in d:
                    idf = math.log(1 + (N - self.df[w] + .5) / (self.df[w] + .5))
                    s += idf * d[w] * (k1 + 1) / (d[w] + k1 * (1 - b + b * self.len[i] / self.avg))
            if s:
                out.append((s, r))
        out.sort(key=lambda x: -x[0])
        return out[:n]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--kind")
    a = ap.parse_args()
    for s, r in Index(load()).ask(a.question, a.n, a.kind):
        print(f"{s:6.1f}  {r['id']}  {r['source']['record_id'][:40]:40}  {r['summary'][:110]}")
