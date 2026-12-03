"""review/gate.py: a record is checked once, and again only when what the checker saw changes (round 4, 3 Dec 2026)."""
import json
import subprocess
import sys
from pathlib import Path

GATE = Path(__file__).resolve().parents[1] / "review" / "gate.py"


def run(*args):
    return subprocess.run([sys.executable, "-I", str(GATE), *args], capture_output=True, text=True, check=True).stdout


def packets(tmp, recs):
    p = tmp / "packets.json"
    p.write_text(json.dumps([{"record": {"id": i, "content_hash": h}, "source": {"s": s}} for i, h, s in recs]))
    return str(p)


def test_checked_records_are_not_sent_again_until_the_record_source_model_or_brief_changes(tmp_path):
    brief = tmp_path / "brief.md"
    brief.write_text("# Reader audit: procedure (v5)\n")
    ledger = str(tmp_path / "ledger.jsonl")
    common = ["--ledger", ledger, "--model", "claude-opus-5-5", "--brief", str(brief)]
    p = packets(tmp_path, [("A", "h1", 1), ("B", "h2", 1), ("C", "h3", 1)])
    results = tmp_path / "r.json"
    results.write_text(json.dumps([
        {"id": "A", "verdict": "ok", "model": "claude-opus-5-5"},
        {"id": "B", "verdict": "misleading", "model": "claude-opus-5-5", "problems": ["p"]},
        {"id": "C", "verdict": "error", "model": "claude-opus-5-5"}]))       # an error is never recorded
    assert "2 verdicts" in run("record", "--packets", p, "--results", str(results), *common)
    status = tmp_path / "status.json"
    run("status", "--packets", p, "--out", str(status), *common)
    assert json.load(open(status)) == {"pass": ["A"], "wording": [], "hold": ["B"], "unchecked": ["C"]}
    assert "1 of 3" in run("select", "--packets", p, "--out-prefix", str(tmp_path / "todo_"), *common)
    # the registry entry of A changes, B's record changes: both are checked again
    p2 = packets(tmp_path, [("A", "h1", 2), ("B", "h2b", 1), ("C", "h3", 1)])
    assert "3 of 3" in run("select", "--packets", p2, "--out-prefix", str(tmp_path / "todo_"), *common)
    # a new brief version re-checks everything; another model's verdict does not count
    brief.write_text("# Reader audit: procedure (v6)\n")
    assert "3 of 3" in run("select", "--packets", p, "--out-prefix", str(tmp_path / "todo_"), *common)
    brief.write_text("# Reader audit: procedure (v5)\n")
    assert "3 of 3" in run("select", "--packets", p, "--out-prefix", str(tmp_path / "todo_"), "--ledger", ledger,
                           "--model", "claude-sonnet-5-5", "--brief", str(brief))
