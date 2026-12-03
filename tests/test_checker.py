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
