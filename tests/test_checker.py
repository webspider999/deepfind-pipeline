"""review/checker.py: the hard cap Web asked for (3 Dec 2026, "we definitely need a hard cap"), and its parsing."""
import io
import json
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "review"))
import checker  # noqa: E402


def fake_api(monkeypatch, text, tokens_in=1000, tokens_out=200):
    def urlopen(req, timeout=0):
        return io.BytesIO(json.dumps({"content": [{"type": "text", "text": text}],
                                      "usage": {"input_tokens": tokens_in, "output_tokens": tokens_out}}).encode())
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")


def test_the_cap_refuses_a_request_that_could_pass_it(tmp_path, monkeypatch):
    fake_api(monkeypatch, '{"reading1": "x"}')
    spend = checker.Spend(str(tmp_path / "spend.json"), cap=0.0005)
    log = io.StringIO()
    with pytest.raises(checker.CapReached):
        checker.call("claude-sonnet-5-5", "s" * 3000, "u", 2500, spend, log, threading.Lock())
    assert spend.total == 0 and log.getvalue() == ""      # nothing was sent


def test_spend_is_counted_from_the_apis_own_figures_and_kept_on_disk(tmp_path, monkeypatch):
    fake_api(monkeypatch, '{"reading1": "x"}', tokens_in=1_000_000, tokens_out=0)
    path = tmp_path / "spend.json"
    spend = checker.Spend(str(path), cap=5)
    checker.call("claude-haiku-5-5", "s", "u", 10, spend, io.StringIO(), threading.Lock())
    assert spend.total == pytest.approx(0.10)
    assert json.load(open(path))["usd"] == pytest.approx(0.10)
    # a second model in the same run starts from what the first spent
    assert checker.Spend(str(path), cap=5).total == pytest.approx(0.10)


def test_a_reply_that_is_not_a_verdict_is_marked_unparsed(tmp_path, monkeypatch):
    fake_api(monkeypatch, "I cannot tell.")
    packet = {"record": {"id": "DF900000000150", "summary": "A trial ...", "source": {"record_id": "NCT00000001"}},
              "source": {}}
    res = checker.check(packet, "claude-haiku-5-5", "brief", checker.Spend(str(tmp_path / "s.json"), 5),
                        io.StringIO(), threading.Lock())
    assert res["verdict"] == "unparsed" and res["id"] == "DF900000000150"


def test_a_verdict_is_read_from_the_json_in_the_reply(tmp_path, monkeypatch):
    fake_api(monkeypatch, 'Here: {"verdict": "Misleading", "problems": ["population dropped"], "classes": ["population"]}')
    packet = {"record": {"id": "DF900000000150", "summary": "A trial ...", "source": {"record_id": "NCT00000001"}},
              "source": {}}
    res = checker.check(packet, "claude-haiku-5-5", "brief", checker.Spend(str(tmp_path / "s.json"), 5),
                        io.StringIO(), threading.Lock())
    assert res["verdict"] == "misleading" and res["problems"] == ["population dropped"]


# ---- the gate: Message Batches API (round 4, Web 3 Dec: Opus 5.5, workspace limit $100) ----

def packet(i, summary="A trial was terminated.", size=0):
    return {"record": {"id": f"DF9{i:011d}", "summary": summary, "source": {"record_id": f"NCT{i:08d}"}, "pad": "p" * size},
            "source": {"nctId": f"NCT{i:08d}"}}


def fake_batches(monkeypatch, reply, usage=None, errored=()):
    """A fake Message Batches API: each batch ends at once; step-1 requests get reading 1, step-2 requests get `reply`."""
    usage = usage or {"input_tokens": 1000, "output_tokens": 200}
    sent, store = [], {}

    def http(url, body=None, method="GET"):
        if method == "POST" and url == checker.BATCHES:
            bid = f"b{len(store)}"
            store[bid] = body["requests"]
            sent.append(body["requests"])
            return json.dumps({"id": bid, "processing_status": "in_progress"}).encode()
        if url.endswith("/results"):
            lines = []
            for r in store[url.split("/")[-2]]:
                if r["custom_id"] in errored:
                    lines.append({"custom_id": r["custom_id"], "result": {"type": "errored", "error": {"type": "overloaded"}}})
                    continue
                text = '{"reading1": "read"}' if r["custom_id"].startswith("r1-") else reply
                lines.append({"custom_id": r["custom_id"], "result": {"type": "succeeded", "message": {
                    "content": [{"type": "text", "text": text}], "usage": usage}}})
            return "\n".join(json.dumps(x) for x in lines).encode()
        bid = url.rstrip("/").split("/")[-1]
        return json.dumps({"id": bid, "processing_status": "ended", "request_counts": {},
                           "results_url": f"{checker.BATCHES}/{bid}/results"}).encode()
    monkeypatch.setattr(checker, "http", http)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    return sent


def test_the_gate_sends_only_the_records_whose_worst_case_fits_under_the_cap(tmp_path, monkeypatch):
    sent = fake_batches(monkeypatch, '{"verdict": "ok"}')
    model, system = "claude-opus-5-5", "brief " * 500
    one = (checker.worst_case(model, len(system) + len(checker.step1(packet(0)["record"])), checker.R1_TOKENS, True) +
           checker.worst_case(model, len(system) + len(checker.step2(packet(0), "x" * checker.R1_TOKENS * 4)),
                              checker.R2_TOKENS, True))
    spend = checker.Spend(str(tmp_path / "spend.json"), cap=one * 2.5)
    out = checker.batch_check([packet(i) for i in range(5)], model, system, spend, io.StringIO(), poll=0, say=lambda m: None)
    assert [r["verdict"] for r in out] == ["ok", "ok", "not checked", "not checked", "not checked"]
    assert [len(b) for b in sent] == [2, 2]                 # nothing beyond the cap was ever sent
    assert spend.total <= spend.cap and spend.reserved == pytest.approx(0)


def test_the_gate_pays_batch_price_with_cache_reads_and_writes_as_billed(tmp_path, monkeypatch):
    usage = {"input_tokens": 1_000_000, "cache_creation_input_tokens": 1_000_000, "cache_read_input_tokens": 1_000_000,
             "output_tokens": 1_000_000}
    fake_batches(monkeypatch, '{"verdict": "ok"}', usage=usage)
    spend = checker.Spend(str(tmp_path / "spend.json"), cap=100)
    log = io.StringIO()
    checker.batch_check([packet(1)], "claude-opus-5-5", "s", spend, log, poll=0, say=lambda m: None)
    one = (4.00 * (1 + 1.25 + 0.10) + 20.00) * 0.5       # Opus: input, cache write, cache read, output, at half price
    assert spend.total == pytest.approx(2 * one)          # two requests: reading 1 and the packet
    assert json.load(open(tmp_path / "spend.json"))["usd"] == pytest.approx(2 * one)
    assert len(log.getvalue().splitlines()) == 2


def test_a_failed_request_in_a_batch_is_an_error_never_a_pass(tmp_path, monkeypatch):
    fake_batches(monkeypatch, '{"verdict": "misleading", "problems": ["p"]}', errored={"r2-1"})
    spend = checker.Spend(str(tmp_path / "spend.json"), cap=100)
    out = checker.batch_check([packet(0), packet(1)], "claude-opus-5-5", "s", spend, io.StringIO(), poll=0,
                              say=lambda m: None)
    assert out[0]["verdict"] == "misleading" and out[0]["reading1"] == "read" and out[0]["source_id"] == "NCT00000000"
    assert out[1]["verdict"] == "error"


def test_a_run_may_not_ask_for_more_than_the_workspace_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["checker.py", "--brief", "b", "--packets", "p", "--model", "claude-opus-5-5",
                                      "--cap-usd", "101", "--spend-file", "s", "--out", "o", "--log", "l"])
    with pytest.raises(SystemExit) as e:
        checker.main()
    assert "at most 100" in str(e.value)
