"""review/issue.py: the only step that issues permanent IDs (Day 8, 3 Dec 2026). Drafts are made from the format's own
worked example, with made-up registry numbers; the reserved numbers are the format's two examples."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from ctgov.nrr_import import nrr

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
                                                     "model": "claude-opus-5-5", "brief": "v5", "verdict": "ok"}) + "\n")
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
                                                     "model": "claude-opus-5-5", "brief": "v5", "verdict": "ok"}) + "\n")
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
                                                     "model": "claude-opus-5-5", "brief": "v5", "verdict": "ok"}) + "\n")
    (tmp_path / "reads.json").write_text(json.dumps({d["id"]: {"verdict": "ok", "agent": "A-71"}}))
    (tmp_path / "studies.jsonl").write_text(json.dumps(study("NCT90000001")) + "\n")
    p = subprocess.run([sys.executable, "-I", str(ROOT / "review" / "issue.py"), "--format", str(FORMAT), "--store",
                        str(store), "--records", str(tmp_path / "recs.jsonl"), "--issuable", str(tmp_path / "iss.json"),
                        "--gate-ledger", str(tmp_path / "gate.jsonl"), "--reads", str(tmp_path / "reads.json"), "--run", "1",
                        "--checks-commit", "6b85ce0", "--date", "2026-12-04", "--studies", str(tmp_path / "studies.jsonl")],
                       capture_output=True, text=True)
    assert p.returncode != 0 and "other figures than its files: trials_read" in p.stderr
    assert not (store / "records").exists() and not (store / "ledger" / "issued.jsonl").exists()
