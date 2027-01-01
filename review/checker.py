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

The gate (round 4, Web 3 Dec: Opus 5.5, workspace limit $100) runs with --batch: the Message Batches API at half price.
Reading 1 for every record goes in one batch; when it has ended, the whole packets with their readings 1 go in a second.
A batch cannot be stopped part-way at a cap, so before the first batch the checker adds up the most both batches can
cost for every record, at batch price with every prompt token priced as a cache write, and sends only the records that
fit under --cap-usd; the rest are "not checked". The brief is marked for caching (`cache_control`); cache reads and
writes are priced as the API bills them.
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
BATCHES = API + "/batches"
CAP_CEILING = 100.0  # the Console workspace's monthly limit (Web, 3 Dec); a run may not ask for more
CACHE_WRITE, CACHE_READ, BATCH = 1.25, 0.10, 0.50  # multipliers on the input price; batch halves every price
# USD per million tokens, list price for prompts up to 100,000 tokens (claude.com/pricing, 3 Dec 2026). Batch would be
# half; the cap counts list price so it can only overestimate.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00), "claude-opus-5-5": (4.00, 20.00)}
VERDICTS = {"ok", "misleading", "wrong", "unclear"}
R1_TOKENS, R2_TOKENS = 400, 4000  # round 4: 2 of 60 Opus write-ups hit 2,500 and came back cut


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


def cost(model: str, tokens_in: int, tokens_out: int, write: int = 0, read: int = 0, batch: bool = False) -> float:
    """tokens_in: uncached prompt tokens; write and read: prompt tokens written to or read from the cache."""
    pin, pout = PRICES[model]
    usd = (tokens_in + write * CACHE_WRITE + read * CACHE_READ) / 1e6 * pin + tokens_out / 1e6 * pout
    return usd * BATCH if batch else usd


def usage_cost(model: str, u: dict, batch: bool = False) -> tuple:
    w, r = u.get("cache_creation_input_tokens", 0) or 0, u.get("cache_read_input_tokens", 0) or 0
    tin, tout = u.get("input_tokens", 0) or 0, u.get("output_tokens", 0) or 0
    return tin + w + r, tout, cost(model, tin, tout, w, r, batch)


def worst_case(model: str, chars: int, max_tokens: int, batch: bool) -> float:
    """The most a request can cost: its prompt at one token per three characters, all priced as a cache write."""
    return cost(model, 0, max_tokens, write=chars // 3 + 50, batch=batch)


def call(model: str, system: str, user: str, max_tokens: int, spend: Spend, log, log_lock) -> str:
    worst = worst_case(model, len(system) + len(user), max_tokens, False)
    spend.reserve(worst)
    body = json.dumps(params(model, system, user, max_tokens)).encode()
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
        tin, tout, actual = usage_cost(model, out.get("usage", {}))
        with log_lock:
            log.write(json.dumps({"model": model, "in": tin, "out": tout, "usd": round(actual, 6)}) + "\n")
            log.flush()
    finally:
        spend.settle(worst, actual)
    return text_of(out)


def params(model: str, system: str, user: str, max_tokens: int) -> dict:
    return {"model": model, "max_tokens": max_tokens,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user}]}


def stopped(message: dict) -> str:
    """"refusal" when the API's own safety check ended the answer. 1 Jan 2027: 13 of 600 papers came back empty or cut, were
    taken for answers that ran out of room, and were sent again by mistake. Such a record is never sent again: it is listed."""
    return message.get("stop_reason") if message.get("stop_reason") == "refusal" else ""


def text_of(message: dict) -> str:
    return "".join(b.get("text", "") for b in message.get("content", []) if b.get("type") == "text")


def as_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else {}


SYSTEM_TAIL = """

You are checking one record at a time, in two steps, through an API. Step 1 gives you only the record's first line, for
reading 1. Step 2 gives you the whole packet and your reading 1. Reply in each step with one JSON object and nothing else.
"""

# records from papers and our own runs (brief papers v1.1): what the count should be, so a count alone is put right by code
EXTRA = ' Add "count_should_be": "yes|no|unclear" and "only_the_count": true|false, as the procedure says.'


def step1(rec: dict) -> str:
    return ("Step 1. Reading 1 only. The record's first line:\n\n" + rec["summary"] +
            '\n\nIn one sentence, what does it say was tried, on what (who), and what happened? Reply as {"reading1": "..."}')


def step2(packet: dict, r1: str) -> str:
    return ("Step 2. The packet:\n\n" + json.dumps(packet, ensure_ascii=False) +
            "\n\nYour reading 1, written from the first line alone: " + json.dumps(r1) +
            "\n\nNow do readings 2 and 3 as the procedure says and give the verdict. Reply as one JSON object: "
            '{"id": "...", "source_id": "...", "reading2": "...", "source_says": "...", "verdict": "ok|misleading|wrong|unclear", '
            '"problems": ["..."], "classes": ["..."]}' + (EXTRA if (packet.get("source") or {}).get("kind") in ("paper", "own_run") else ""))


def reading1(text: str) -> str:
    try:
        return str(as_json(text).get("reading1", ""))
    except json.JSONDecodeError:
        return ""


def verdict(rec: dict, r1: str, text: str, model: str) -> dict:
    try:
        res = as_json(text)
    except json.JSONDecodeError:
        res = {}
    if not isinstance(res, dict):
        res = {}
    v = str(res.get("verdict", "")).strip().lower()
    res.update(id=rec["id"], source_id=rec["source"].get("record_id"), reading1=r1,
               verdict=v if v in VERDICTS else "unparsed", model=model)
    if v not in VERDICTS:
        res["raw"] = text[:2000]
    return res


def check(packet: dict, model: str, system: str, spend: Spend, log, log_lock) -> dict:
    rec = packet["record"]
    r1 = reading1(call(model, system, step1(rec), R1_TOKENS, spend, log, log_lock))
    return verdict(rec, r1, call(model, system, step2(packet, r1), R2_TOKENS, spend, log, log_lock), model)


# ---- the gate: Message Batches API ----

def http(url: str, body=None, method: str = "GET") -> bytes:
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method=method, headers={
        "x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01", "content-type": "application/json"})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 529) and attempt < 5:
                time.sleep(5 * 2 ** attempt)
                continue
            raise


def run_batch(requests: list, poll: int, deadline: float, say=print) -> dict:
    """Send one batch, wait for it to end (cancel it at the deadline), return {custom_id: result}."""
    b = json.loads(http(BATCHES, {"requests": requests}, "POST"))
    say(f"batch {b['id']}: {len(requests)} requests sent")
    cancelled = False
    while b.get("processing_status") != "ended":
        if time.time() > deadline and not cancelled:
            say(f"batch {b['id']}: deadline reached, cancelling")
            http(f"{BATCHES}/{b['id']}/cancel", {}, "POST")
            cancelled = True
        time.sleep(poll)
        b = json.loads(http(f"{BATCHES}/{b['id']}"))
    say(f"batch {b['id']}: ended {json.dumps(b.get('request_counts', {}))}")
    lines = http(b["results_url"]).decode().splitlines() if b.get("results_url") else []
    return {x["custom_id"]: x.get("result", {}) for x in (json.loads(l) for l in lines if l.strip())}


def plan_batch(packets: list, model: str, system: str, spend: Spend) -> tuple:
    """Which packets fit under the cap, worst case for both batches at batch price; reserves that amount."""
    take, reserved = [], 0.0
    for p in packets:
        worst = (worst_case(model, len(system) + len(step1(p["record"])), R1_TOKENS, True) +
                 worst_case(model, len(system) + len(step2(p, "x" * R1_TOKENS * 4)), R2_TOKENS, True))
        if spend.total + spend.reserved + reserved + worst > spend.cap:
            break
        take.append(p)
        reserved += worst
    spend.reserve(reserved)
    return take, reserved


def batch_check(packets: list, model: str, system: str, spend: Spend, log, poll: int = 60,
                max_wait: float = 5 * 3600, say=print) -> list:
    take, reserved = plan_batch(packets, model, system, spend)
    say(f"{model}: {len(take)} of {len(packets)} records fit under the cap (worst case ${reserved:.2f})")
    deadline, spent = time.time() + max_wait, 0.0
    results = {}
    try:
        if take:
            r1s = run_batch([{"custom_id": f"r1-{i}", "params": params(model, system, step1(p["record"]), R1_TOKENS)}
                             for i, p in enumerate(take)], poll, deadline, say)
            first = {}
            for i, p in enumerate(take):
                r = r1s.get(f"r1-{i}", {})
                if r.get("type") == "succeeded":
                    tin, tout, usd = usage_cost(model, r["message"].get("usage", {}), batch=True)
                    spent += usd
                    log.write(json.dumps({"model": model, "step": 1, "in": tin, "out": tout, "usd": round(usd, 6)}) + "\n")
                    first[i] = reading1(text_of(r["message"]))
                else:
                    results[i] = {"id": p["record"]["id"], "verdict": "error", "model": model,
                                  "why": f"reading 1: {r.get('type', 'missing')} {json.dumps(r.get('error', ''))[:200]}"}
            r2s = run_batch([{"custom_id": f"r2-{i}", "params": params(model, system, step2(take[i], r1), R2_TOKENS)}
                             for i, r1 in first.items()], poll, deadline, say) if first else {}
            for i, r1 in first.items():
                rec, r = take[i]["record"], r2s.get(f"r2-{i}", {})
                if r.get("type") == "succeeded":
                    tin, tout, usd = usage_cost(model, r["message"].get("usage", {}), batch=True)
                    spent += usd
                    log.write(json.dumps({"model": model, "step": 2, "in": tin, "out": tout, "usd": round(usd, 6)}) + "\n")
                    results[i] = verdict(rec, r1, text_of(r["message"]), model)
                    results[i]["stop_reason"] = r["message"].get("stop_reason")
                    if stopped(r["message"]):
                        results[i]["verdict"] = "stopped"
                else:
                    results[i] = {"id": rec["id"], "verdict": "error", "model": model,
                                  "why": f"step 2: {r.get('type', 'missing')} {json.dumps(r.get('error', ''))[:200]}"}
    finally:
        spend.settle(reserved, spent)
    out = [results[i] for i in range(len(take))]
    out += [{"id": p["record"]["id"], "verdict": "not checked", "why": "cap reached", "model": model}
            for p in packets[len(take):]]
    return out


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
    ap.add_argument("--batch", action="store_true", help="the gate: Message Batches API, half price")
    ap.add_argument("--poll", type=int, default=60, help="seconds between batch status checks")
    ap.add_argument("--max-wait", type=float, default=5 * 3600, help="seconds before a batch is cancelled")
    a = ap.parse_args()
    if a.cap_usd <= 0 or a.cap_usd > CAP_CEILING:
        sys.exit(f"refused: --cap-usd must be above 0 and at most {CAP_CEILING:g}")
    system = open(a.brief).read() + SYSTEM_TAIL
    packets = [p for f in a.packets for p in json.load(open(f))]
    spend, log_lock = Spend(a.spend_file, a.cap_usd), threading.Lock()
    if a.batch:
        with open(a.log, "a") as log:
            results = batch_check(packets, a.model, system, spend, log, a.poll, a.max_wait,
                                  say=lambda m: print(m, flush=True))
        json.dump(results, open(a.out, "w"), indent=1, ensure_ascii=False)
        done = sum(r["verdict"] in VERDICTS for r in results)
        print(f"{a.model} (batch): {done} of {len(packets)} checked; run spend so far ${spend.total:.4f} of cap ${a.cap_usd}")
        return 0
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
