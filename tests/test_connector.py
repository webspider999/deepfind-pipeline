"""connector/deepfind_mcp.py: the DeepFind connector's search and deposit (Day 19, 19 Dec 2026). Made-up records only."""
import importlib.util
import json
import os
from pathlib import Path

import pytest

from ctgov.nrr_import import nrr

ROOT = Path(__file__).resolve().parents[1]
FORMAT = Path(nrr.__file__).resolve().parent

pytest.importorskip("mcp.server.mcpserver")


def load(tmp_path, monkeypatch):
    store, build, deps = tmp_path / "store", tmp_path / "build", tmp_path / "deps"
    (store / "records").mkdir(parents=True)
    build.mkdir()
    r = json.loads((FORMAT / "examples" / "stopped-trial.json").read_text())
    (store / "records" / (r["id"] + ".json")).write_text(json.dumps(r))
    for k, v in (("DEEPFIND_STORE", store), ("DEEPFIND_FORMAT", FORMAT), ("DEEPFIND_BUILD", build), ("DEEPFIND_DEPOSITS", deps)):
        monkeypatch.setenv(k, str(v))
    spec = importlib.util.spec_from_file_location("deepfind_mcp", ROOT / "connector" / "deepfind_mcp.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m, r, deps


GOOD = dict(summary="Caching the index at start-up made the made-up service slower, not faster.",
            claim="Caching the made-up index at start-up makes the service answer faster.",
            tested_on="A made-up service, version 1, on one machine.", method="Timed 100 queries with and without the cache.",
            outcome="Median 41 ms with the cache, 38 ms without.", failure_type="null_result", counts_against_claim="yes",
            field="Computer Science", depositor_id="test-agent")


def test_a_deposit_is_held_as_a_valid_draft_and_found_by_the_next_search(tmp_path, monkeypatch):
    m, _, deps = load(tmp_path, monkeypatch)
    out = m.deepfind_deposit(**GOOD)
    assert out["held"] and nrr.is_draft_id(out["draft_id"]) and out["draft_id"][2:5] == "945"
    rec = json.loads((deps / "queue.jsonl").read_text().splitlines()[0])["record"]
    assert nrr.validate(rec)[0] == [] and rec["origin"] == "agent_log" and rec["confidence_tier"] == "deposited"
    assert out["warnings"] == []          # 19 Dec 2026: its own draft ID in source.record_id warned on every deposit
    hits = m.deepfind_search("does caching the index at start-up make it faster", scope="build")["hits"]
    assert hits and hits[0]["id"] == out["draft_id"] and "held for review" in hits[0]["kind"]


def test_a_deposit_with_a_key_or_a_bad_value_is_refused_and_nothing_is_stored(tmp_path, monkeypatch):
    m, _, deps = load(tmp_path, monkeypatch)
    assert not m.deepfind_deposit(**{**GOOD, "outcome": GOOD["outcome"] + " ghp_" + "a" * 30})["held"]
    assert not m.deepfind_deposit(**{**GOOD, "failure_type": "it broke"})["held"]
    assert not (deps / "queue.jsonl").exists()


def test_search_says_no_record_is_not_never_tried(tmp_path, monkeypatch):
    m, r, _ = load(tmp_path, monkeypatch)
    none = m.deepfind_search("zzqx unheard-of word", scope="records")
    assert none["hits"] == [] and "does not mean it was never tried" in none["note"]
    got = m.deepfind_get_record(r["id"])
    assert got["record"]["id"] == r["id"] and got["kind"] == "issued record"


def test_a_draft_number_is_never_given_twice(tmp_path, monkeypatch):
    """29 Dec 2026, L-store-2: the queue of 19 to 26 Dec was lost with its workspace, and an empty queue started again at
    DF945000000172, a number another finding already had. A queue with a gap also gave a number twice."""
    m, _, deps = load(tmp_path, monkeypatch)
    ids = [m.deepfind_deposit(**{**GOOD, "summary": GOOD["summary"] + f" Round {i}."})["draft_id"] for i in range(3)]
    assert all(int(i[2:12]) > m.DEPOSIT_FROM + 99 for i in ids) and len(set(ids)) == 3
    q = (deps / "queue.jsonl").read_text().splitlines()
    (deps / "queue.jsonl").write_text(q[0] + "\n" + q[2] + "\n")
    assert m.deepfind_deposit(**GOOD)["draft_id"] not in ids
