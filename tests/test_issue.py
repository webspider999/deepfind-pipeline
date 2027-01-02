"""review/issue.py: the only step that issues permanent IDs (Day 8, 3 Dec 2026). Drafts are made from the format's own
worked example, with made-up registry numbers; the reserved numbers are the format's two examples."""
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from ctgov.nrr_import import nrr

# the brief issue.py reads by default: the one the checker uses (L-check-39)
BRIEF = "v" + re.search(r"\(v([\d.]+)\)", open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "review", "checker-brief.md")).readline()).group(1)

ROOT = Path(__file__).resolve().parents[1]
FORMAT = Path(nrr.__file__).resolve().parent


def mod(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "review" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


issue_mod, gate = mod("issue"), mod("gate")
RESERVED = [
    {"number": 1, "id": "DF000000000195", "source": {"name": "ClinicalTrials.gov", "record_id": "NCT01739348"}},
    {"number": 2, "id": "DF000000000292", "source": {"name": "Null Registry", "record_id": "nr:sha256:9852c7"}},
]


def draft(n, nct):
    r = json.loads((FORMAT / "examples" / "stopped-trial.json").read_text())
    r["id"] = nrr.id_make(9_000_000_000 + n)
    r["url"] = "https://deepfind.com/r/" + r["id"]
    r["source"]["record_id"] = nct
    r["source"]["changes"] = "Mapped by DeepFind ClinicalTrials.gov mapper 0.12."   # one run of one mapper
    r["content_hash"] = nrr.content_hash(r)
    return r


def run(drafts, ledger=(), issuable=None, reads=None, gate_ok=None, blocked=None):
    issuable = set(issuable if issuable is not None else [d["id"] for d in drafts])
    gate_ok = gate_ok if gate_ok is not None else {d["id"]: gate.reading_hash(d) for d in drafts}
    reads = reads if reads is not None else {d["id"]: {"verdict": "ok", "agent": "A-71"} for d in drafts}
    return issue_mod.issue(drafts, issuable, gate_ok, reads, list(ledger), RESERVED, nrr, gate, "2026-12-04", "1",
                           "6b85ce0", blocked=blocked if blocked is not None else {}, n_scans=40)


def test_a_cleared_draft_takes_the_next_number_after_the_reserved_ones():
    d = draft(1, "NCT90000001")
    out, lines, refused = run([d])
    assert not refused and len(out) == 1
    r = out[0]
    assert r["id"] == nrr.id_make(3) and nrr.id_valid(r["id"]) and not nrr.is_draft_id(r["id"])
    assert r["url"] == "https://deepfind.com/r/" + r["id"] and r["version"] == 1 and r["status"] == "active"
    assert r["dates"]["added"] == "2026-12-04"
    assert r["content_hash"] == d["content_hash"] and nrr.validate(r)[0] == []
    assert "DF9" not in json.dumps(r)
    assert lines[0]["draft_id"] == d["id"] and lines[0]["number"] == 3 and lines[0]["checks"]["blind_read"]["verdict"] == "ok"


def test_the_examples_ids_are_never_issued_even_to_their_own_studies():
    # Web, 5 Dec 2026: DF000000000195 (NCT01739348) and DF000000000292 are the worked examples' IDs, never issued
    out, lines, _ = run([draft(1, "NCT01739348"), draft(2, "NCT90000002")])
    by_src = {r["source"]["record_id"]: r["id"] for r in out}
    assert by_src["NCT01739348"] == nrr.id_make(3) and by_src["NCT90000002"] == nrr.id_make(4)
    assert not {"DF000000000195", "DF000000000292"} & set(by_src.values())


def test_numbers_follow_source_order_and_continue_from_the_ledger():
    ledger = [{"id": nrr.id_make(7), "number": 7, "source": {"name": "ClinicalTrials.gov", "record_id": "NCT10000000"}}]
    out, _, _ = run([draft(2, "NCT90000009"), draft(1, "NCT90000003")], ledger=ledger)
    assert [r["source"]["record_id"] for r in out] == ["NCT90000003", "NCT90000009"]
    assert [r["id"] for r in out] == [nrr.id_make(8), nrr.id_make(9)]


def test_every_check_is_made_again_and_refuses_on_its_own():
    a, b, c, e = draft(1, "NCT90000001"), draft(2, "NCT90000002"), draft(3, "NCT90000003"), draft(4, "NCT90000004")
    changed = json.loads(json.dumps(b))
    changed["summary"] += " Changed after the gate."
    ledger = [{"id": nrr.id_make(3), "number": 3, "source": {"name": "ClinicalTrials.gov", "record_id": "NCT90000004"}}]
    out, _, refused = run([a, changed, c, e], ledger=ledger, issuable={a["id"], changed["id"], e["id"]},
                          gate_ok={x["id"]: gate.reading_hash(x) for x in (a, b, c, e)},
                          reads={a["id"]: {"verdict": "unclear"}, changed["id"]: {"verdict": "ok"},
                                 c["id"]: {"verdict": "ok"}, e["id"]: {"verdict": "ok"}})
    assert out == []
    assert refused[a["id"]] == "not read blind as `ok`"
    assert refused[changed["id"]].startswith("no gate `ok`")
    assert refused[c["id"]] == "not cleared by issuable.py"
    assert refused[e["id"]].startswith("its source record already has an ID")


def test_the_scans_and_open_gold_items_run_again_at_issue_and_refuse_on_their_own():
    # lesson audit, 5 Dec 2026: issue.py trusted issuable.py's output, run by hand, and ran no scan itself
    a, b = draft(1, "NCT90000001"), draft(2, "NCT90000002")
    out, lines, refused = run([a, b], blocked={b["id"]: ["quote_cut", "open_gold_item"]})
    assert [r["source"]["record_id"] for r in out] == ["NCT90000001"]
    assert refused[b["id"]] == "found now by quote_cut, open_gold_item"
    assert "run again at issue" in lines[0]["checks"]["scans"]
    out, _, refused = issue_mod.issue([a], {a["id"]}, {a["id"]: gate.reading_hash(a)}, {a["id"]: {"verdict": "ok"}}, [],
                                      RESERVED, nrr, gate, "2026-12-04", "1", "6b85ce0")
    assert out == [] and refused[a["id"]] == "the scans and gold items were not run again at issue"


def study(nct):
    return {"protocolSection": {"identificationModule": {"nctId": nct, "briefTitle": "A made-up trial"}}}


def test_main_runs_the_scans_with_the_registry_entries_and_refuses_a_draft_a_scan_finds(tmp_path):
    store = tmp_path / "store"
    (store / "ledger").mkdir(parents=True)
    (store / "ledger" / "reserved.json").write_text(json.dumps({"reserved": RESERVED}))
    d = draft(1, "NCT90000001")
    d["summary"] = d["summary"].replace("for futility", "for `futility`")       # a scan finds it at issue
    d["content_hash"] = nrr.content_hash(d)
    (tmp_path / "recs.jsonl").write_text(json.dumps(d) + "\n")
    (tmp_path / "iss.json").write_text(json.dumps({"issuable": [d["id"]]}))
    (tmp_path / "gate.jsonl").write_text(json.dumps({"id": d["id"], "content_hash": gate.reading_hash(d),
                                                     "model": "claude-opus-5-5", "brief": BRIEF, "verdict": "ok"}) + "\n")
    (tmp_path / "reads.json").write_text(json.dumps({d["id"]: {"verdict": "ok", "agent": "A-71"}}))
    (tmp_path / "studies.jsonl").write_text(json.dumps(study("NCT90000001")) + "\n")
    cmd = [sys.executable, "-I", str(ROOT / "review" / "issue.py"), "--format", str(FORMAT), "--store", str(store),
           "--records", str(tmp_path / "recs.jsonl"), "--issuable", str(tmp_path / "iss.json"),
           "--gate-ledger", str(tmp_path / "gate.jsonl"), "--reads", str(tmp_path / "reads.json"), "--run", "1",
           "--checks-commit", "6b85ce0", "--date", "2026-12-04"]
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode != 0 and "need --studies" in (p.stderr + p.stdout)
    p = subprocess.run(cmd + ["--studies", str(tmp_path / "studies.jsonl")], capture_output=True, text=True)
    assert p.returncode == 1 and "found now by" in p.stdout and "backticks" in p.stdout, p.stdout + p.stderr
    assert not (store / "ledger" / "issued.jsonl").exists() or not (store / "ledger" / "issued.jsonl").read_text()


def test_main_writes_sharded_files_and_the_ledger_and_never_writes_an_id_twice(tmp_path):
    store = tmp_path / "store"
    (store / "ledger").mkdir(parents=True)
    (store / "ledger" / "reserved.json").write_text(json.dumps({"reserved": RESERVED}))
    d = draft(1, "NCT90000001")
    (tmp_path / "recs.jsonl").write_text(json.dumps(d) + "\n")
    (tmp_path / "iss.json").write_text(json.dumps({"issuable": [d["id"]]}))
    (tmp_path / "gate.jsonl").write_text(json.dumps({"id": d["id"], "content_hash": gate.reading_hash(d),
                                                     "model": "claude-opus-5-5", "brief": BRIEF, "verdict": "ok"}) + "\n")
    (tmp_path / "reads.json").write_text(json.dumps({d["id"]: {"verdict": "ok", "agent": "A-71"}}))
    cmd = [sys.executable, "-I", str(ROOT / "review" / "issue.py"), "--format", str(FORMAT), "--store", str(store),
           "--records", str(tmp_path / "recs.jsonl"), "--issuable", str(tmp_path / "iss.json"),
           "--gate-ledger", str(tmp_path / "gate.jsonl"), "--reads", str(tmp_path / "reads.json"), "--run", "1",
           "--checks-commit", "6b85ce0", "--date", "2026-12-04", "--studies", str(tmp_path / "studies.jsonl")]
    (tmp_path / "studies.jsonl").write_text(json.dumps(study("NCT90000001")) + "\n")
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout
    f = store / "records" / "0000000" / (nrr.id_make(3) + ".json")
    assert f.exists() and json.loads(f.read_text())["id"] == nrr.id_make(3)
    assert len((store / "ledger" / "issued.jsonl").read_text().splitlines()) == 1
    # the run's figures, written from its files (lesson audit, 5 Dec 2026: runs.json figures were typed by hand)
    assert json.loads((store / "ledger" / "runs.json").read_text())["runs"] == [{
        "run": "1", "mapper": "DeepFind ClinicalTrials.gov mapper 0.12", "source": "ClinicalTrials.gov", "trials_read": 1,
        "records": 1, "counts_against_claim": {"yes": 1, "unclear": 0, "no": 0}}]
    p = subprocess.run(cmd, capture_output=True, text=True)       # the same draft again: its source already has an ID
    assert p.returncode == 1 and "already has an ID" in p.stdout
    assert len((store / "ledger" / "issued.jsonl").read_text().splitlines()) == 1


def test_figures_for_a_run_that_differ_from_its_files_are_refused_before_anything_is_written(tmp_path):
    store = tmp_path / "store"
    (store / "ledger").mkdir(parents=True)
    (store / "ledger" / "reserved.json").write_text(json.dumps({"reserved": RESERVED}))
    (store / "ledger" / "runs.json").write_text(json.dumps({"runs": [{
        "run": "1", "mapper": "DeepFind ClinicalTrials.gov mapper 0.12", "source": "ClinicalTrials.gov", "trials_read": 61970,
        "records": 1, "counts_against_claim": {"yes": 1, "unclear": 0, "no": 0}}]}))
    d = draft(1, "NCT90000001")
    (tmp_path / "recs.jsonl").write_text(json.dumps(d) + "\n")
    (tmp_path / "iss.json").write_text(json.dumps({"issuable": [d["id"]]}))
    (tmp_path / "gate.jsonl").write_text(json.dumps({"id": d["id"], "content_hash": gate.reading_hash(d),
                                                     "model": "claude-opus-5-5", "brief": BRIEF, "verdict": "ok"}) + "\n")
    (tmp_path / "reads.json").write_text(json.dumps({d["id"]: {"verdict": "ok", "agent": "A-71"}}))
    (tmp_path / "studies.jsonl").write_text(json.dumps(study("NCT90000001")) + "\n")
    p = subprocess.run([sys.executable, "-I", str(ROOT / "review" / "issue.py"), "--format", str(FORMAT), "--store",
                        str(store), "--records", str(tmp_path / "recs.jsonl"), "--issuable", str(tmp_path / "iss.json"),
                        "--gate-ledger", str(tmp_path / "gate.jsonl"), "--reads", str(tmp_path / "reads.json"), "--run", "1",
                        "--checks-commit", "6b85ce0", "--date", "2026-12-04", "--studies", str(tmp_path / "studies.jsonl")],
                       capture_output=True, text=True)
    assert p.returncode != 0 and "other figures than its files: trials_read" in p.stderr
    assert not (store / "records").exists() and not (store / "ledger" / "issued.jsonl").exists()


def test_a_correction_issues_the_next_version_keeps_the_first_and_says_what_changed(tmp_path):
    # round 5 (6 Dec 2026): version 2 of the listed records; the replaced version is kept byte for byte
    store = tmp_path / "store"
    (store / "ledger").mkdir(parents=True)
    (store / "ledger" / "reserved.json").write_text(json.dumps({"reserved": RESERVED}))
    v1 = draft(1, "NCT90000001")
    recs, lines, refused = run([v1])
    assert not refused
    r1 = recs[0]
    f = store / "records" / "0000000" / (r1["id"] + ".json")
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps(r1, ensure_ascii=False, indent=2) + "\n")
    (store / "ledger" / "issued.jsonl").write_text(json.dumps(lines[0]) + "\n")
    v2 = draft(2, "NCT90000001")
    v2["summary"] = v2["summary"].replace("trial", "test trial", 1)
    v2["content_hash"] = nrr.content_hash(v2)
    (tmp_path / "recs.jsonl").write_text(json.dumps(v2) + "\n")
    (tmp_path / "iss.json").write_text(json.dumps({"issuable": [v2["id"]]}))
    (tmp_path / "gate.jsonl").write_text(json.dumps({"id": v2["id"], "content_hash": gate.reading_hash(v2),
                                                     "model": "claude-opus-5-5", "brief": BRIEF, "verdict": "ok"}) + "\n")
    (tmp_path / "reads.json").write_text(json.dumps({v2["id"]: {"verdict": "ok", "agent": "A-93"}}))
    (tmp_path / "why.json").write_text(json.dumps({r1["id"]: "its first line named no phase (test)"}))
    (tmp_path / "studies.jsonl").write_text(json.dumps(study("NCT90000001")) + "\n")
    first = f.read_bytes()
    cmd = [sys.executable, "-I", str(ROOT / "review" / "issue.py"), "--format", str(FORMAT), "--store", str(store),
           "--records", str(tmp_path / "recs.jsonl"), "--issuable", str(tmp_path / "iss.json"),
           "--gate-ledger", str(tmp_path / "gate.jsonl"), "--reads", str(tmp_path / "reads.json"), "--run", "2",
           "--checks-commit", "6b85ce0", "--date", "2026-12-06", "--studies", str(tmp_path / "studies.jsonl"),
           "--correct", str(tmp_path / "why.json")]
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout
    now = json.loads(f.read_text())
    assert now["id"] == r1["id"] and now["version"] == 2 and now["dates"]["updated"] == "2026-12-06"
    assert now["dates"]["added"] == r1["dates"]["added"]
    kept = store / "versions" / "0000000" / r1["id"] / "v1.json"
    assert kept.read_bytes() == first
    line = json.loads((store / "ledger" / "issued.jsonl").read_text().splitlines()[-1])
    assert line["event"] == "corrected" and line["version"] == 2 and line["changed"] == ["summary"]
    assert line["material"] is False and line["why"] == "its first line named no phase (test)"
    # the same correction again: the kept version is never written twice
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode != 0


def test_no_record_of_a_run_whose_gate_failed_is_issued(tmp_path):
    # L-check-38 (6 Dec 2026): a run whose gate fails is now encrypted and kept to be read, with gate.json saying so
    from review.issue import gate_failed
    run = tmp_path / "ctgov"
    run.mkdir()
    (run / "records.jsonl.gz").write_bytes(b"")
    assert gate_failed([str(run / "records.jsonl.gz")]) == []          # before 6 Dec: no gate.json, kept only if passed
    (run / "gate.json").write_text('{"passed": true}\n')
    assert gate_failed([str(run / "records.jsonl.gz")]) == []
    (run / "gate.json").write_text('{"passed": false}\n')
    assert gate_failed([str(run / "records.jsonl.gz")]) == [str(run / "gate.json")]


def test_the_ledger_names_allowed_scans_that_find_a_record_never_none_find_it():
    # L-day13-22, 19 Dec 2026: with 8 scans allowed as known limits, the dry run wrote "none of 44 find it" for all 183
    # records, each found by an allowed scan (e.g. the issue of NCT05689021's draft); the ledger is never edited
    a, b = draft(1, "NCT90000001"), draft(2, "NCT90000002")
    out = issue_mod.issue([a, b], {a["id"], b["id"]}, {d["id"]: gate.reading_hash(d) for d in (a, b)},
                          {d["id"]: {"verdict": "ok", "agent": "A-71"} for d in (a, b)}, [], RESERVED, nrr, gate,
                          "2026-12-19", "1", "e4a693d", blocked={}, n_scans=44,
                          allowed_found={a["id"]: [("quote_cut", "2026-12-19"), ("title_cut", "2026-12-19")]})
    lines = {l["draft_id"]: l["checks"]["scans"] for l in out[1]}
    assert "none of 44 find it" not in lines[a["id"]]
    assert "none of 44 block it" in lines[a["id"]] and "quote_cut (allowed 2026-12-19)" in lines[a["id"]]
    assert "title_cut" in lines[a["id"]] and "review/issue-allow.json" in lines[a["id"]]
    assert lines[b["id"]].startswith("none of 44 find it")


def test_a_draft_in_a_known_problem_class_is_blocked_unless_an_allowed_scan_covers_it():
    # L-day13-23, 19 Dec 2026: DF900285836258 (NCT02858362) was in stop_of_one_cohort_read_as_the_trial, a class still to
    # be read, and issue.py let it through; made-up registry entry, the check itself is the known-problems class
    kp = mod("known_problems")
    d = draft(1, "NCT90000001")
    hit = {"stop_of_one_cohort_read_as_the_trial", "title_cut"}
    real = {k: c["check"] for k, c in kp.CLASSES.items()}
    try:
        for k in kp.CLASSES:
            kp.CLASSES[k]["check"] = (lambda key: (lambda r, ctx: key in hit))(k)
        import types
        saved = issue_mod.load_module
        issue_mod.load_module = lambda name, path: kp if name == "known_problems" else saved(name, path)
        got = issue_mod.known_problem_blocks([d], {"NCT90000001": {}}, [], {"title_cut": {"date": "2026-12-19"}})
    finally:
        for k, f in real.items():
            kp.CLASSES[k]["check"] = f
        issue_mod.load_module = saved
    assert got == {d["id"]: ["known problem stop_of_one_cohort_read_as_the_trial"]}


def test_a_run_of_another_source_says_how_many_entries_it_read_never_zero(tmp_path):
    # 20 Dec 2026, step 3: a Null Registry run has no --studies, so runs.json would have said the run read 0 entries
    # (the site writes "which read 0 entries"); run 50633755262 read 31 signed record files
    store = tmp_path / "store"
    (store / "ledger").mkdir(parents=True)
    (store / "ledger" / "reserved.json").write_text(json.dumps({"reserved": RESERVED}))
    d = json.loads((FORMAT / "examples" / "software-dead-end.json").read_text())
    d["id"] = nrr.id_make(9_300_000_001)
    d["url"] = "https://deepfind.com/r/" + d["id"]
    d["source"]["record_id"] = "nr:sha256:" + "a" * 64                    # made up: not the reserved example's source
    d["source"]["changes"] = "Rewritten into this format by the DeepFind Null Registry mapper 0.6 from the test file."
    d["content_hash"] = nrr.content_hash(d)
    (tmp_path / "recs.jsonl").write_text(json.dumps(d) + "\n")
    (tmp_path / "iss.json").write_text(json.dumps({"issuable": [d["id"]]}))
    (tmp_path / "gate.jsonl").write_text(json.dumps({"id": d["id"], "content_hash": gate.reading_hash(d),
                                                     "model": "claude-opus-5-5", "brief": BRIEF, "verdict": "ok"}) + "\n")
    (tmp_path / "reads.json").write_text(json.dumps({d["id"]: {"verdict": "ok", "agent": "A-71"}}))
    cmd = [sys.executable, "-I", str(ROOT / "review" / "issue.py"), "--format", str(FORMAT), "--store", str(store),
           "--records", str(tmp_path / "recs.jsonl"), "--issuable", str(tmp_path / "iss.json"),
           "--gate-ledger", str(tmp_path / "gate.jsonl"), "--reads", str(tmp_path / "reads.json"), "--run", "nr-1",
           "--checks-commit", "6b85ce0", "--date", "2026-12-20", "--dry-run"]
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode != 0 and "--entries-read" in (p.stderr + p.stdout)
    p = subprocess.run(cmd + ["--entries-read", "31"], capture_output=True, text=True)
    assert "31 read" in p.stdout and "0 read" not in p.stdout, p.stdout + p.stderr


def paper(n, model="claude-opus-5-6"):
    """a made-up record written from a paper, as the gate read it: with no field"""
    r = draft(n, f"PMC{n}")
    for k in ("stop_reasons", "stop_reasons_by", "field"):
        r.pop(k, None)
    r["failure_type"], r["source"]["name"], r["source"]["changes"] = "null_result", "PubMed Central", "Written by an AI model."
    r["extraction"] = {"model": model, "prompt_version": "paper guide", "evidence_location": "Results", "evidence_quote": "No change."}
    r["content_hash"] = nrr.content_hash(r)
    return r


def test_code_may_fill_the_field_after_the_gate_and_nothing_else():
    d = paper(1)
    seen = {d["id"]: gate.reading_hash(d)}
    d["field"] = "Medicine"
    d["content_hash"] = nrr.content_hash(d)
    out, _, refused = run([d], gate_ok=seen)
    assert not refused and out[0]["field"] == "Medicine"
    for k, v in (("field", "Physics"), ("claim", "Another claim."), ("counts_against_claim", "no")):
        x = dict(d, **{k: v})
        x["content_hash"] = nrr.content_hash(x)
        assert "no gate" in run([x], gate_ok=seen)[2][d["id"]], k
    t = draft(2, "NCT90000002")                                  # a trial's own field is what the gate read
    seen = {t["id"]: gate.reading_hash({k: v for k, v in t.items() if k != "field"})}
    assert "no gate" in run([t], gate_ok=seen)[2][t["id"]]


def test_a_run_several_models_wrote_to_one_guide_is_one_run():
    a, b, c = paper(1), paper(2, "claude-opus-5"), paper(3, "claude-opus-5-6 and claude-opus-5")
    fig = issue_mod.run_figures({x["id"]: x for x in (a, b, c)}, "p", 3)
    assert fig["mapper"] == "written by claude-opus-5-6 and claude-opus-5 for DeepFind, instructions paper guide"
    b["extraction"]["prompt_version"] = "another guide"
    with pytest.raises(SystemExit):
        issue_mod.run_figures({x["id"]: x for x in (a, b)}, "p", 2)


def test_a_record_outside_the_sample_is_issued_only_when_the_batch_was_allowed_to_be_sampled_and_says_so():
    d = draft(1, "NCT90000001")
    reads = {d["id"]: {"verdict": "sampled", "sample": "60 of 561"}}
    args = ([d], {d["id"]}, {d["id"]: gate.reading_hash(d)}, reads, [], RESERVED, nrr, gate, "2027-01-01", "1", "x")
    assert "not read blind" in issue_mod.issue(*args, blocked={}, n_scans=1)[2][d["id"]]
    out, lines, refused = issue_mod.issue(*args, blocked={}, n_scans=1, sampled="Web, 1 Jan 2027")
    assert not refused and lines[0]["checks"]["blind_read"]["verdict"] == "sampled"


def test_a_read_that_objected_is_issued_only_with_who_settled_it_and_why_and_the_objection_stays_in_the_ledger():
    # 1 Jan 2027: NCT02992132 and NCT03980730, stopped for business reasons: the reader asked for unclear, format 0.1 says no
    d = draft(1, "NCT90000001")
    read = {"verdict": "settled", "read_as": "misleading", "settled_by": "Web, 1 Jan 2027", "why": "format 0.1 gives no for this stop reason"}
    def go(r):
        return issue_mod.issue([d], {d["id"]}, {d["id"]: gate.reading_hash(d)}, {d["id"]: r}, [], RESERVED, nrr, gate, "2027-01-01",
                               "1", "x", blocked={}, n_scans=1)
    assert "not read blind" in go({"verdict": "misleading"})[2][d["id"]]
    for gone in ("read_as", "settled_by", "why"):
        assert "not read blind" in go({k: v for k, v in read.items() if k != gone})[2][d["id"]]
    _, lines, refused = go(read)
    assert not refused and lines[0]["checks"]["blind_read"] == read


def test_a_disputed_answer_is_issued_only_as_unclear_with_who_decided_and_the_gates_objection_kept():
    # 2 Jan 2027: PMC9957843 and two others: text passed, the gate says yes, the separate reader unclear
    d = paper(1)
    d["counts_against_claim"] = "unclear"
    d["content_hash"] = nrr.content_hash(d)
    e = {"id": d["id"], "content_hash": gate.reading_hash(d), "verdict": "unclear", "only_the_count": True, "count_should_be": "yes"}
    s = {d["id"]: {"settled_by": "Web, 2 Jan 2027", "why": "the range still holds an effect the paper calls meaningful"}}
    line = issue_mod.settle_gate(d, [e], s, gate)
    assert line["verdict"] == "settled" and line["gate_said"] and line["settled_by"] and line["why"]
    for bad in ({"only_the_count": False}, {"count_should_be": "unclear"}, {"content_hash": "another text"}, {"verdict": "ok"}):
        assert issue_mod.settle_gate(d, [{**e, **bad}], s, gate) is None, bad
    for gone in ("settled_by", "why"):
        assert issue_mod.settle_gate(d, [e], {d["id"]: {k: v for k, v in s[d["id"]].items() if k != gone}}, gate) is None
    assert issue_mod.settle_gate({**d, "counts_against_claim": "yes"}, [e], s, gate) is None
    def go(gs):
        return issue_mod.issue([d], {d["id"]}, {}, {d["id"]: {"verdict": "ok"}}, [], RESERVED, nrr, gate, "2027-01-02", "1", "x",
                               blocked={}, n_scans=1, gate_settled=gs)
    assert "no gate" in go({})[2][d["id"]]
    _, lines, refused = go({d["id"]: line})
    assert not refused and lines[0]["checks"]["gate"] == line
