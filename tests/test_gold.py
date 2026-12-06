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


def test_an_expectation_gold_py_does_not_check_fails_the_run(tmp_path):
    # L-audit-13 class: a gold item whose expectation no code reads guards nothing and used to pass silently
    items = [{"nct": "NCT1", "lesson": "L", "expect": {"counts_againt": "unclear"}}]
    out = run(tmp_path, items, {"NCT1": rec()})
    assert out.returncode != 0 and "NCT1: counts_againt" in out.stderr


def test_the_gold_set_and_the_gate_brief_keep_the_formats_outside_evidence_rule():
    """L-audit-13 (5 Dec 2026): lesson L-ctgov-44 said a parent, sibling or same-programme study 'carries the
    drug's own result', and gate brief v5 taught it, against the frozen format. The format's sentence is read from
    SPEC.md itself, so the brief cannot drift from it, and fixed gold items hold the mapper to it on real trials
    (NCT05439941 parent EDP1815 trial, NCT03909295 PARAGON-HF, NCT01251354, NCT06029439)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from ctgov.nrr_import import nrr
    spec = (Path(nrr.__file__).parent / "SPEC.md").read_text()
    rule = "Evidence from outside an attempt never counts against its claim."
    assert rule in spec
    following = spec[spec.index(rule) + len(rule):].split("\n")[0].lstrip("* ").strip()  # past the bold marks
    brief = (Path(__file__).resolve().parents[1] / "review" / "checker-brief.md").read_text()
    assert rule in brief and following in brief
    assert "carries the treatment's own result" not in brief
    gold = json.load(open(Path(__file__).resolve().parents[1] / "review" / "gold-ctgov.json"))["items"]
    held = [g for g in gold if "outside an attempt" in g.get("spec", "") and g["expect"] == {"counts": "unclear"}]
    assert len([g for g in held if g.get("status") != "open"]) >= 4


def test_the_gate_brief_reads_whose_evidence_from_what_the_stop_names():
    # Web, 6 Dec 2026 ("Trial's own unless it says otherwise"): brief v5.1 still taught the same-stop-on-other-trials sign
    # that blind read A-93 disproved, and the gate held 44 live records on it (L-ctgov-71)
    brief = (Path(__file__).resolve().parents[1] / "review" / "checker-brief.md").read_text()
    rule = brief.split("**A stop that rests on another study.**")[1].split("\n- **")[0]
    assert "unless it names evidence or a decision beyond this trial" in rule
    assert "Signs of a programme's stop: the same stop reason" not in rule and "is not by itself a sign" in rule
