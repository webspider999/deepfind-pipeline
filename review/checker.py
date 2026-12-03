"""The reader audit as a pipeline step: a Claude model reads each record beside its source and gives a verdict.

Loop run 1, round 4 (3 Dec 2026). Three rounds of rules took the misleading or wrong share of a random 30 trial records
counting against their claim from 60% to 23%; what is left is meaning (who exactly was tested, against what, what the
stop text says), which the audit agents catch. Web chose to test a checker through the API against the session's own
agents first, with a hard cap: "we definitely need a hard cap".

  python review/checker.py --brief PROCEDURE.md --packets packets_t1.json [...] --model claude-haiku-5-5 \
      --cap-usd 5 --spend-file spend.json --out results.json --log calls.jsonl

Packets come from `review/packets.py`. Two requests per record, so reading 1 stays blind as the brief asks: the first
sees only the record's first line; the second sees the whole packet and the first reading.

The cap. Before every request the checker adds what it has already spent (kept in --spend-file, shared by every model
of a run) to the most the request can cost (its prompt counted at one token per three characters, which overcounts
English, plus its full output allowance, at list price) and sends nothing that would pass --cap-usd. After each request
it adds the cost the API reports. The Console workspace's monthly spend limit is the outer cap; this is the inner one.
Needs ANTHROPIC_API_KEY in the environment.
"""
import argparse
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

API = "https://api.anthropic.com/v1/messages"
# USD per million tokens, list price for prompts up to 100,000 tokens (claude.com/pricing, 3 Dec 2026). Batch would be
# half; the cap counts list price so it can only overestimate.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00), "claude-opus-5-5": (4.00, 20.00)}
VERDICTS = {"ok", "misleading", "wrong", "unclear"}
R1_TOKENS, R2_TOKENS = 400, 2500


class CapReached(Exception):
    pass


class Spend:
    """What this run has spent, shared by every thread and every model, kept on disk after each request."""

    def __init__(self, path: str, cap: float):
        self.path, self.cap, self.lock = path, cap, threading.Lock()
        self.total = json.load(open(path))["usd"] if path and os.path.exists(path) else 0.0
        self.reserved = 0.0

    def reserve(self, usd: float) -> None:
        with self.lock:
            if self.total + self.reserved + usd > self.cap:
                raise CapReached(f"spent {self.total:.4f} + reserved {self.reserved:.4f} + next {usd:.4f} > cap {self.cap}")
            self.reserved += usd

    def settle(self, reserved: float, actual: float) -> None:
        with self.lock:
            self.reserved -= reserved
            self.total += actual
            if self.path:
                json.dump({"usd": round(self.total, 6), "cap": self.cap}, open(self.path, "w"))


def cost(model: str, tokens_in: int, tokens_out: int) -> float:
    pin, pout = PRICES[model]
    return tokens_in / 1e6 * pin + tokens_out / 1e6 * pout


def call(model: str, system: str, user: str, max_tokens: int, spend: Spend, log, log_lock) -> str:
    worst = cost(model, (len(system) + len(user)) // 3 + 50, max_tokens)
    spend.reserve(worst)
    body = json.dumps({"model": model, "max_tokens": max_tokens, "system": system,
                       "messages": [{"role": "user", "content": user}]}).encode()
    req = urllib.request.Request(API, data=body, method="POST", headers={
        "x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01", "content-type": "application/json"})
    out, actual = None, 0.0
    try:
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    out = json.load(r)
                break
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 529) and attempt < 3:
                    time.sleep(5 * 2 ** attempt)
                    continue
                raise
        u = out.get("usage", {})
        tin = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
        actual = cost(model, tin, u.get("output_tokens", 0))
        with log_lock:
            log.write(json.dumps({"model": model, "in": tin, "out": u.get("output_tokens", 0), "usd": round(actual, 6)}) + "\n")
            log.flush()
    finally:
        spend.settle(worst, actual)
    return "".join(b.get("text", "") for b in out.get("content", []) if b.get("type") == "text")


def as_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else {}


SYSTEM_TAIL = """

You are checking one record at a time, in two steps, through an API. Step 1 gives you only the record's first line, for
reading 1. Step 2 gives you the whole packet and your reading 1. Reply in each step with one JSON object and nothing else.
"""


def check(packet: dict, model: str, system: str, spend: Spend, log, log_lock) -> dict:
    rec = packet["record"]
    r1 = as_json(call(model, system, (
        "Step 1. Reading 1 only. The record's first line:\n\n" + rec["summary"] +
        '\n\nIn one sentence, what does it say was tried, on what (who), and what happened? Reply as {"reading1": "..."}'),
        R1_TOKENS, spend, log, log_lock)).get("reading1", "")
    text = call(model, system, (
        "Step 2. The packet:\n\n" + json.dumps(packet, ensure_ascii=False) +
        "\n\nYour reading 1, written from the first line alone: " + json.dumps(r1) +
        "\n\nNow do readings 2 and 3 as the procedure says and give the verdict. Reply as one JSON object: "
        '{"id": "...", "source_id": "...", "reading2": "...", "source_says": "...", "verdict": "ok|misleading|wrong|unclear", '
        '"problems": ["..."], "classes": ["..."]}'), R2_TOKENS, spend, log, log_lock)
    try:
        res = as_json(text)
    except json.JSONDecodeError:
        res = {}
    v = str(res.get("verdict", "")).strip().lower()
    res.update(id=rec["id"], source_id=rec["source"].get("record_id"), reading1=r1,
               verdict=v if v in VERDICTS else "unparsed", model=model)
    if v not in VERDICTS:
        res["raw"] = text[:2000]
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--brief", required=True)
    ap.add_argument("--packets", nargs="+", required=True)
    ap.add_argument("--model", required=True, choices=sorted(PRICES))
    ap.add_argument("--cap-usd", type=float, required=True)
    ap.add_argument("--spend-file", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--threads", type=int, default=4)
    a = ap.parse_args()
    if a.cap_usd <= 0 or a.cap_usd > 50:
        sys.exit("refused: --cap-usd must be above 0 and at most 50")
    system = open(a.brief).read() + SYSTEM_TAIL
    packets = [p for f in a.packets for p in json.load(open(f))]
    spend, log_lock = Spend(a.spend_file, a.cap_usd), threading.Lock()
    results, stopped = [], None
    with open(a.log, "a") as log, ThreadPoolExecutor(a.threads) as pool:
        futures = [pool.submit(check, p, a.model, system, spend, log, log_lock) for p in packets]
        for p, f in zip(packets, futures):
            try:
                results.append(f.result())
            except CapReached as e:
                stopped = str(e)
                results.append({"id": p["record"]["id"], "verdict": "not checked", "why": "cap reached", "model": a.model})
            except Exception as e:  # one record's failure never stops the rest
                results.append({"id": p["record"]["id"], "verdict": "error", "why": repr(e)[:300], "model": a.model})
    json.dump(results, open(a.out, "w"), indent=1, ensure_ascii=False)
    done = sum(r["verdict"] in VERDICTS for r in results)
    print(f"{a.model}: {done} of {len(packets)} checked; run spend so far ${spend.total:.4f} of cap ${a.cap_usd}"
          + (f"; stopped at the cap ({stopped})" if stopped else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
