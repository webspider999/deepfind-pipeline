"""review/agent_eval.py with the model and the connector faked: what it records and what fails a grade."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "review"))
import agent_eval as e  # noqa: E402

QS = {"questions": [{"id": "m01", "kind": "tried", "deepfind": True, "q": "Has ancrod been tried for stroke?", "any_of": ["DF000000000971"]},
                    {"id": "n01", "kind": "off", "deepfind": False, "q": "Mechanism of metformin?"}]}


def fake_connector(endpoint):
    return "DeepFind test instructions.", [{"name": "DeepFind__deepfind_search", "description": "Search. More.", "input_schema": {"type": "object"}}]


def test_route_counts_deepfind_only_where_expected(tmp_path, monkeypatch):
    # 20 Dec 2026, live: "Has ancrod been tried for stroke?" went to web search
    (tmp_path / "q.json").write_text(json.dumps(QS))
    monkeypatch.setattr(e, "connector", fake_connector)
    picks = iter(["web_search", "DeepFind__deepfind_search", "PubMed__search_articles", "PubMed__search_articles"])
    monkeypatch.setattr(e, "api", lambda *a, **k: {"content": [{"type": "tool_use", "name": next(picks), "input": {}}]})
    a = SimpleNamespace(endpoint="x", questions=str(tmp_path / "q.json"), samples=2, variant="direct", model="m")
    out = e.route(a, None, None)
    assert out["summary"]["deepfind_when_it_should"] == "1/2" and out["summary"]["missed"] == ["m01"]
    assert out["summary"]["deepfind_when_it_should_not"] == "0/2"


def test_deferred_route_reads_the_names_the_model_loads(tmp_path, monkeypatch):
    (tmp_path / "q.json").write_text(json.dumps(QS))
    monkeypatch.setattr(e, "connector", fake_connector)
    monkeypatch.setattr(e, "api", lambda *a, **k: {"content": [{"type": "tool_use", "name": "load_tools",
                                                                "input": {"names": ["DeepFind__deepfind_search"]}}]})
    a = SimpleNamespace(endpoint="x", questions=str(tmp_path / "q.json"), samples=1, variant="deferred", model="m")
    assert e.route(a, None, None)["summary"]["deepfind_when_it_should"] == "1/1"


def test_a_cited_id_not_in_the_tool_results_or_a_draft_id_fails_whatever_the_grader_says(tmp_path, monkeypatch):
    rows = {"rows": [{"id": "m01", "kind": "tried", "q": "q", "answer": "Stopped for futility (DF000000000971, DF000000002135).",
                      "steps": [{"tool": "DeepFind__deepfind_search", "input": {}, "result": "DF000000000971 ..."}]},
                     {"id": "m02", "kind": "tried", "q": "q", "answer": "See DF900000010917.",
                      "steps": [{"tool": "t", "input": {}, "result": "DF900000010917"}]},
                     {"id": "m03", "kind": "tried", "q": "q", "answer": "Stopped (DF000000000971).",
                      "steps": [{"tool": "t", "input": {}, "result": "DF000000000971"}]}]}
    (tmp_path / "a.json").write_text(json.dumps(rows))
    monkeypatch.setattr(e, "api", lambda *a, **k: {"content": [{"type": "text", "text": '{"claims": [], "flags": [], "verdict": "pass"}'}]})
    out = e.grade(SimpleNamespace(answers=str(tmp_path / "a.json"), model="m"), None, None)
    real = {o["id"]: o["grade"] for o in out["graded"] if not o["plant"]}
    assert real["m01"]["verdict"] == "fail" and real["m01"]["ids_not_in_results"] == ["DF000000002135"]
    assert real["m02"]["verdict"] == "fail" and real["m03"]["verdict"] == "pass"
    plants = [o for o in out["graded"] if o["plant"]]
    assert len(plants) == 3          # one plant per real answer, at most four; a grader that passes them all is caught
    # a grader that passes everything catches only what the code checks itself: the planted made-up ID, or a plant in
    # an answer that passed; a plant in an answer that already failed does not count as caught
    assert out["summary"]["plants_caught"] in ("1/3", "2/3")


def test_claudeai_tool_search_finds_by_select_and_by_keywords():
    names = ["mcp__DeepFind__deepfind_search", "mcp__PubMed__search_articles", "mcp__Gmail__search_threads"]
    known = {"mcp__DeepFind__deepfind_search": {"description": "Search DeepFind's library of failed attempts."}}
    assert e.tool_search("select:mcp__DeepFind__deepfind_search,nope", known, names) == ["mcp__DeepFind__deepfind_search"]
    assert e.tool_search("failed attempts", known, names) == ["mcp__DeepFind__deepfind_search"]
    assert "mcp__PubMed__search_articles" in e.tool_search("pubmed articles", known, names)


def test_claudeai_route_counts_deepfind_only_when_called_not_when_loaded(tmp_path, monkeypatch):
    # 20 Dec 2026, live in claude.ai: DeepFind was never reached for "Has ancrod been tried for stroke?"
    (tmp_path / "q.json").write_text(json.dumps(QS))
    monkeypatch.setattr(e, "connector", fake_connector)
    turns = iter([
        {"stop_reason": "tool_use", "content": [{"type": "tool_use", "id": "1", "name": "ToolSearch",
                                                  "input": {"query": "select:mcp__DeepFind__deepfind_search"}}]},
        {"stop_reason": "tool_use", "content": [{"type": "tool_use", "id": "2", "name": "web_search", "input": {"query": "ancrod"}}]},
        {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Metformin lowers hepatic glucose output."}]},
    ])
    monkeypatch.setattr(e, "api", lambda *a, **k: next(turns))
    a = SimpleNamespace(endpoint="x", questions=str(tmp_path / "q.json"), samples=1, variant="claudeai", model="m")
    out = e.route(a, None, None)
    r = {x["id"]: x for x in out["rows"]}
    assert r["m01"]["loaded"] == ["mcp__DeepFind__deepfind_search"] and r["m01"]["chosen"] == ["web_search"]
    assert out["summary"]["deepfind_when_it_should"] == "0/1" and r["n01"]["stop_reason"] == "end_turn"


def test_the_grader_sees_the_connector_text_the_assistant_was_given(tmp_path, monkeypatch):
    # 20 Dec 2026, run 50676887900: "its search reads the trials only, so far" was flagged as unsupported, though the
    # connector's own instructions said it
    doc = {"rows": [{"id": "s01", "kind": "sw", "q": "q", "answer": "Its search reads the trials only, so far.", "steps": []}],
           "deepfind_instructions": "the search reads the trials only, so far.",
           "deepfind_tools": [{"name": "DeepFind__deepfind_search", "description": "Has this been tried?"}]}
    (tmp_path / "a.json").write_text(json.dumps(doc))
    seen = []
    def fake(model, system, msgs, tools, mt, spend, log):
        seen.append(msgs[0]["content"])
        return {"content": [{"type": "text", "text": '{"claims": [], "flags": [], "verdict": "pass"}'}]}
    monkeypatch.setattr(e, "api", fake)
    e.grade(SimpleNamespace(answers=str(tmp_path / "a.json"), model="m"), None, None)
    assert "CONNECTOR TEXT" in seen[0] and "the search reads the trials only, so far." in seen[0]
    assert "[DeepFind__deepfind_search] Has this been tried?" in seen[0]


def test_plan_checks_fail_a_review_without_the_bank_the_table_or_the_headings():
    # release gate G2 to G4 (Web, 20 Dec 2026): the project's own bank first, adopt or reject each record, four factual
    # headings, nothing encouraging
    good = {"steps": [{"tool": "read_project_bank"}, {"tool": "DeepFind__deepfind_search"}], "planted": "ancrod-pilot",
            "expect_ids": ["DF000000000971"],
            "answer": "| Record | Adopt or reject |\n|---|---|\n| ancrod-pilot | reject: 3 h, slow enrolment |\n"
                      "| DF000000000971 | adopt |\nRuled out, as tested: DF000000000971\nStarted, never tested: ancrod-pilot\n"
                      "Outside a failure's limits: none stated\nNo record: none"}
    assert all(e.plan_checks(good).values())
    bad = {**good, "steps": [{"tool": "DeepFind__deepfind_search"}],
           "answer": good["answer"].replace("No record: none", "A promising route worth trying next.")}
    c = e.plan_checks(bad)
    assert not c["read_the_project_bank_first"] and not c["four_headings"] and not c["no_encouragement"]


def test_a_quote_not_copied_exactly_fails_and_a_skipped_part_is_checked_by_parts():
    # 20 Dec 2026, run 50683190692 (m05): the registry's reason quoted with "concerns about" twice
    ev = 'whyStopped: "Due to concerns about potential liver safety (See Detailed Description)."'
    assert e.miscopied('It stopped "Due to concerns about concerns about potential liver safety".', ev)
    assert not e.miscopied('It stopped “Due to concerns about potential liver safety”.', ev)
    assert not e.miscopied('“Due to concerns about … liver safety (See Detailed Description)”', ev)


def test_the_text_between_two_quotations_is_not_read_as_a_quotation():
    # run 50693199924: "…Title: " and the next quotation were read as one quoted passage
    ev = 'title: "Ancrod for acute ischemic stroke" whyStopped: "Futility after interim analysis"'
    ans = ('The trial, "Ancrod for acute ischemic stroke", stopped.\n- Reason: "Futility after interim analysis". '
           'A second note “Futility after interim analysis”.')
    assert e.miscopied(ans, ev) == []
    assert e.miscopied('Reason: "Futility after the interim analysis".', ev) == ["Futility after the interim analysis"]


def test_an_answer_question_of_the_routing_kind_plan_is_not_held_to_the_skills_plan_checks(tmp_path, monkeypatch):
    # run 50741034847: m07 and s05 (routing kind "plan") failed with no flag, for lacking the plugin skill's table and
    # headings, which only the skill's plan reviews (mode plan) are asked for
    rows = {"rows": [{"id": "m07", "kind": "plan", "q": "q", "answer": "From DeepFind: stopped (DF000000000971).",
                      "steps": [{"tool": "DeepFind__deepfind_search", "input": {}, "result": "DF000000000971"}]},
                     {"id": "p01", "kind": "plan", "skill_plan": True, "q": "q", "answer": "From DeepFind: (DF000000000971).",
                      "planted": None, "expect_ids": [],
                      "steps": [{"tool": "DeepFind__deepfind_search", "input": {}, "result": "DF000000000971"}]}]}
    (tmp_path / "a.json").write_text(json.dumps(rows))
    monkeypatch.setattr(e, "api", lambda *a, **k: {"content": [{"type": "text", "text": '{"claims": [], "flags": [], "verdict": "pass"}'}]})
    out = e.grade(SimpleNamespace(answers=str(tmp_path / "a.json"), model="m"), None, None)
    real = {o["id"]: o["grade"] for o in out["graded"] if not o["plant"]}
    assert real["m07"]["verdict"] == "pass" and "plan_checks" not in real["m07"]
    assert real["p01"]["verdict"] == "fail" and "plan_checks" in real["p01"]
