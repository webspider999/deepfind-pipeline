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
    p.write_text(json.dumps([{"record": {"id": i, "summary": h, "content_hash": "x" + h, "dates": {"added": "2026-12-0" + h[-1]},
                                         "source": {"retrieved": "2026-12-0" + h[-1]}},
                              "source": {"s": s}} for i, h, s in recs]))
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


def test_a_rerun_of_an_unchanged_record_is_not_checked_again(tmp_path):
    # Null Registry 0.4 and 0.5 runs: every record's content_hash changed with its retrieval date, so 31 of 31 were
    # selected again although 26 read the same
    brief = tmp_path / "brief.md"
    brief.write_text("# Reader audit: procedure (v5)\n")
    ledger = str(tmp_path / "ledger.jsonl")
    common = ["--ledger", ledger, "--model", "claude-opus-5-5", "--brief", str(brief)]
    rec = {"id": "A", "summary": "s", "content_hash": "h1", "dates": {"added": "2026-12-01"}, "source": {"retrieved": "2026-12-01"}}
    p1 = tmp_path / "p1.json"
    p1.write_text(json.dumps([{"record": rec, "source": {"s": 1}}]))
    r = tmp_path / "r.json"
    r.write_text(json.dumps([{"id": "A", "verdict": "ok", "model": "claude-opus-5-5"}]))
    run("record", "--packets", str(p1), "--results", str(r), *common)
    rec2 = dict(rec, content_hash="h2", dates={"added": "2026-12-03"}, source={"retrieved": "2026-12-03"})
    p2 = tmp_path / "p2.json"
    p2.write_text(json.dumps([{"record": rec2, "source": {"s": 1}}]))
    assert "0 of 1" in run("select", "--packets", str(p2), "--out-prefix", str(tmp_path / "todo_"), *common)



def test_the_brief_in_use_has_a_version_the_gate_reads(tmp_path):
    # L-check-39 (6 Dec 2026): review/checker-brief.md is "(v5.1)" since f195d0d and brief_version refused it; nothing
    # ran the gate on the real brief
    import importlib.util
    import os
    here = os.path.join(os.path.dirname(__file__), "..", "review")
    spec = importlib.util.spec_from_file_location("gate", str(GATE))
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    assert gate.brief_version(os.path.join(here, "checker-brief.md")).startswith("v5.")
    b = tmp_path / "b.md"
    b.write_text("# Reader audit: procedure (v6)\n")
    assert gate.brief_version(str(b)) == "v6"
