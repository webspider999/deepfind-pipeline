"""review/gold.py: fixed findings fail a run when they break; open findings are reported and never forgotten (Web, 3 Dec 2026)."""
import json
import subprocess
import sys
from pathlib import Path

GOLD = Path(__file__).resolve().parents[1] / "review" / "gold.py"


def run(tmp, items, remap):
    g, r = tmp / "gold.json", tmp / "remap.json"
    g.write_text(json.dumps({"items": items}))
    r.write_text(json.dumps(remap))
    return subprocess.run([sys.executable, "-I", str(GOLD), "--gold", str(g), "--remap", str(r), "--quiet"],
                          capture_output=True, text=True)


def rec(summary="A trial, measuring only safety, was terminated.", claim="X can be used safely as tested.", counts="yes"):
    return [{"summary": summary, "claim": claim, "counts_against_claim": counts, "outcome": {"description": ""}}, None]


def test_an_open_finding_is_reported_but_does_not_fail_the_run(tmp_path):
    items = [{"nct": "NCT1", "lesson": "L", "expect": {"counts": "yes"}},
             {"nct": "NCT2", "lesson": "L", "status": "open", "expect": {"summary_lacks": "measuring only safety"}}]
    out = run(tmp_path, items, {"NCT1": rec(), "NCT2": rec()})
    assert out.returncode == 0 and "1 of 1 gold expectations hold" in out.stdout and "1 still to fix" in out.stdout


def test_an_open_finding_that_holds_is_named_for_marking_fixed_and_a_fixed_break_fails(tmp_path):
    items = [{"nct": "NCT1", "lesson": "L", "expect": {"counts": "no"}},
             {"nct": "NCT2", "lesson": "L", "status": "open", "expect": {"summary_lacks": "measuring only safety"}}]
    out = run(tmp_path, items, {"NCT1": rec(), "NCT2": rec(summary="A trial, measuring X, was terminated.")})
    assert out.returncode == 1 and "BROKEN NCT1" in out.stdout and "mark them fixed: NCT2" in out.stdout
    assert "can be used" not in out.stdout          # --quiet: no record text in a public log
