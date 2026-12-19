"""review/scans.py classes from the blind audit of the gate's passes, and review/issuable.py (Web, 3 Dec 2026: no issue any
check has caught may ship; every scan blocks first IDs unless Web agrees it is a known limit). Records are made up; the
comments name the real cases."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

REVIEW = Path(__file__).resolve().parents[1] / "review"


def mod(name):
    spec = importlib.util.spec_from_file_location(name, REVIEW / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


scans = mod("scans")


def rec(rid="DF1", summary=None, claim=None, counts="yes", outcome="", conditions=("Heart Disease",), enrolled=100, nct="NCT1"):
    t = f"Drug X for Heart Disease ({rid})"           # one title per record: two records never share a sentence
    return {"id": rid, "summary": summary or f'A trial, "{t}", measuring Death, was terminated; '
                                              'reason given: "futility", read by a classifier as lack of efficacy.',
            "claim": claim or f'In the trial "{t}", Drug X meets this trial\'s primary outcome: Death.',
            "counts_against_claim": counts, "outcome": {"description": outcome},
            "entities": [{"type": "condition", "name": c} for c in conditions],
            "tested_on": {"sample_size": enrolled}, "source": {"name": "ClinicalTrials.gov", "record_id": nct}}


def hits(r):
    return {k for k, v in scans.scan([r]).items() if r["id"] in v}


def test_a_clean_record_hits_no_new_scan():
    assert not hits(rec()) & {"measure_cut_silent", "title_altered", "procedure_as_base", "reason_dangling", "no_condition",
                              "groups_hidden", "groups_overlap"}


def test_measure_cut_without_an_ellipsis_is_found():
    # NCT00120289 AIM-HIGH: "measuring Composite End Point of CHD Death," for a five-part composite
    r = rec(summary='A trial, "Drug X for Heart Disease", measuring Composite of Death, was terminated.',
            claim="In the trial \"Drug X for Heart Disease\", Drug X meets this trial's primary outcome: Composite of Death, "
                  "Stroke or MI.")
    assert "measure_cut_silent" in hits(r)
    r["summary"] = r["summary"].replace("Composite of Death,", "Composite of Death, Stroke or MI,")
    assert "measure_cut_silent" not in hits(r)


def test_a_measure_cut_at_a_qualifier_without_an_ellipsis_is_a_silent_cut_too():
    # full read of the issuable records: NCT00890097, NCT00900549, "Determine the efficacy of SU011248 alone" (cut at "by")
    t = "Drug X for Heart Disease (DF1)"
    r = rec(claim=f"In the trial \"{t}\", Drug X meets this trial's primary outcome: Death at 12 Months.")
    assert "measure_cut_silent" in hits(r)
    r["summary"] = r["summary"].replace("measuring Death,", "measuring Death\u2026,")
    assert "measure_cut_silent" not in hits(r)


def test_a_quoted_title_that_is_not_the_registry_words_is_found():
    # NCT00300885: "Sorafenib (BAY)…" quoted for "Sorafenib (BAY 43-9006)"
    r = rec(summary='A trial, "Drug X (BAY)…", measuring Death, was terminated.',
            claim="In the trial \"Drug X (BAY 43-9006) for Heart Disease\", Drug X meets this trial's primary outcome: Death.")
    assert "title_altered" in hits(r)


def test_a_measurement_procedure_named_as_background_is_found():
    # NCT02510911: "Caffeine added to Radiopaque marker"
    r = rec(claim="In the trial \"Drug X for Heart Disease\", Drug X added to Radiopaque marker meets this trial's primary "
                  "outcome: Death.")
    assert "procedure_as_base" in hits(r)


def test_a_reason_cut_after_a_word_that_invites_a_completion_is_found():
    # NCT00905398: "excessive toxicity and low…" for "low compliance to the protocol scheme"
    r = rec(summary='A trial, "Drug X for Heart Disease", measuring Death, was terminated; reason given: "toxicity and low…", '
                    'read by a classifier as safety.')
    assert "reason_dangling" in hits(r)


def test_a_first_line_naming_no_condition_is_found():
    # NCT01416181 natalizumab "…With Secondary…"; NCT01601873 "Propaten…": no condition in the first line
    r = rec(summary='A trial, "Propaten Randomized Investigation", measuring Patency, was terminated.')
    assert "no_condition" in hits(r)
    assert "no_condition" not in hits(rec(conditions=("Healthy",), summary='A trial, "Drug X PK", was terminated.'))


def test_hidden_groups_and_groups_that_add_up_past_enrolment_are_found():
    # NCT01640249 LY3006072: "(and 2 more groups)" hid 6 of 6 with side effects on 40 mg
    assert "groups_hidden" in hits(rec(outcome="Posted: A (n=5) 1; B (n=5) 2 (and 2 more groups)."))
    # A-92: the scan without "rows" passed every test; registries post rows and categories as well as groups
    assert "groups_hidden" in hits(rec(outcome="Posted: A 1; B 2 (and 3 more rows)."))
    assert "groups_hidden" in hits(rec(outcome="Posted: A 1; B 2 (and 4 more categories)."))
    # NCT02310763 domagrozumab: 80 + 78 + 76 shown for 121 enrolled (dose periods, not arms)
    assert "groups_overlap" in hits(rec(enrolled=121, outcome="Posted: 5 mg (n=80) 66; 20 mg (n=78) 57; 40 mg (n=76) 59."))
    assert "groups_overlap" not in hits(rec(enrolled=121, outcome="Posted: A (n=60) 6; B (n=61) 5."))


def test_result_cut_covers_did_not_meet_the_study_criteria():
    # NCT01601873 PRICE: "…at planned interim…" cut before "did not meet the study criteria for continuation"
    r = rec(summary='A trial, "Drug X for Heart Disease", measuring Death, was terminated; reason given: "Results from futility '
                    'analysis at planned interim…", read by a classifier as lack of efficacy.',
            outcome='Reason given in the registry: "Results from futility analysis at planned interim time-point did not meet '
                    'the study criteria for continuation.". ')
    assert "result_cut" in hits(r)


def run(tmp, status, remap, gold=None, allow=None, studies=True):
    s, r, g, a, st = (tmp / n for n in ("s.json", "r.json", "g.json", "a.json", "st.jsonl"))
    s.write_text(json.dumps(status))
    r.write_text(json.dumps(remap))
    g.write_text(json.dumps(gold or {"items": []}))
    a.write_text(json.dumps(allow or {"allowed": {}}))
    st.write_text("".join(json.dumps({"protocolSection": {"identificationModule": {"nctId": n}}}) + "\n" for n in remap))
    o = tmp / "out.json"
    p = subprocess.run([sys.executable, "-I", str(REVIEW / "issuable.py"), "--status", str(s), "--remap", str(r),
                        "--gold", str(g), "--allow", str(a), "--out", str(o)] + (["--studies", str(st)] if studies else []),
                       capture_output=True, text=True)
    return p, (json.loads(o.read_text()) if o.exists() else None)


def test_clinicaltrials_records_are_not_cleared_without_their_registry_entries(tmp_path):
    # lesson audit, 5 Dec 2026: three scans read the registry entry; without it they would pass every record unseen
    x = rec("DF1", nct="NCT1")
    p, out = run(tmp_path, {"pass": ["DF1"]}, {"NCT1": [x, None]}, studies=False)
    assert p.returncode != 0 and "need --studies" in p.stderr and out is None


def test_only_clean_gate_passes_issue(tmp_path):
    clean = rec("DF1", nct="NCT1")
    cut = rec("DF2", nct="NCT2", summary='A trial, "Propaten Randomized Investigation", measuring Death, was terminated.',
              claim="In the trial \"Propaten Randomized Investigation\", Drug X meets this trial's primary outcome: Death.")
    gold = rec("DF3", nct="NCT3")
    held = rec("DF4", nct="NCT4")
    remap = {x["source"]["record_id"]: [x, None] for x in (clean, cut, gold, held)}
    items = {"items": [{"nct": "NCT3", "lesson": "L", "status": "open", "expect": {"counts": "no"}}]}
    p, out = run(tmp_path, {"pass": ["DF1", "DF2", "DF3"], "hold": ["DF4"]}, remap, gold=items)
    assert p.returncode == 0, p.stderr
    assert out["issuable"] == ["DF1"]
    assert out["blocked"] == {"DF2": ["no_condition"], "DF3": ["open_gold_item"]}
    assert "Drug X" not in p.stdout                    # counts and IDs only


def test_a_scan_is_allowed_only_with_who_agreed_when_and_why(tmp_path):
    cut = rec("DF2", nct="NCT2", summary='A trial, "Propaten Randomized Investigation", measuring Death, was terminated.',
              claim="In the trial \"Propaten Randomized Investigation\", Drug X meets this trial's primary outcome: Death.")
    remap = {"NCT2": [cut, None]}
    p, _ = run(tmp_path, {"pass": ["DF2"]}, remap, allow={"allowed": {"no_condition": {"agreed_by": "Web"}}})
    assert p.returncode == 1 and "without agreed_by, date and reason" in p.stderr
    p, out = run(tmp_path, {"pass": ["DF2"]}, remap,
                 allow={"allowed": {"no_condition": {"agreed_by": "Web", "date": "2026-12-04", "reason": "known limit"}}})
    assert p.returncode == 0 and out["issuable"] == ["DF2"]
    p, _ = run(tmp_path, {"pass": ["DF2"]}, remap, allow={"allowed": {"no_such_scan": {"agreed_by": "Web", "date": "d",
                                                                                         "reason": "r"}}})
    assert p.returncode == 1 and "do not exist" in p.stderr


def test_a_reason_cut_on_a_word_that_needs_the_next_is_found():
    # NCT00991887 "unacceptably high adverse event rate in the…" (the treatment group); NCT01032915 "did not show…"
    for q in ("adverse event rate in the\u2026", "an interim analysis did not show\u2026"):
        r = rec(summary=f'A trial, "Drug X for Heart Disease (DF1)", measuring Death, was terminated; reason given: "{q}", '
                        'read by a classifier as safety.')
        assert "reason_dangling" in hits(r)


def test_a_reason_cut_at_its_front_that_drops_its_reason_words_is_found():
    # NCT03030131: "…monitoring of death from the 46th patient onwards", without "Definitive discontinuation according to safety"
    full = "Definitive discontinuation according to safety monitoring of death from the 46th patient onwards"
    r = rec(summary='A trial, "Drug X for Heart Disease (DF1)", measuring Death, was terminated; reason given: "\u2026monitoring '
                    'of death from the 46th patient onwards", read by a classifier as safety.',
            outcome=f'Reason given in the registry: "{full}". ')
    assert "reason_cut_front" in hits(r)
    r["summary"] = r["summary"].replace("\u2026monitoring", "\u2026according to safety monitoring")
    assert "reason_cut_front" not in hits(r)


def test_a_first_line_naming_no_treatment_is_found():
    # NCT00890097 "Geographic Atrophy Treatment Evaluation" for AL-8309B; NCT00102791 "ASSERT" for ICA-17043
    r = rec(summary='A trial, "Geographic Atrophy Treatment Evaluation", measuring Lesion Growth, was terminated.')
    r["entities"].append({"type": "drug", "name": "AL-8309B Ophthalmic Solution"})
    assert "no_treatment" in hits(r)
    r["summary"] = r["summary"].replace("Treatment Evaluation", "Treatment Evaluation of AL-8309B")
    assert "no_treatment" not in hits(r)


def test_harm_in_the_stop_reason_left_out_of_the_reading_is_found():
    # NCT00550498: "No improvement obtained in 3 cases. Retinal detachment observed in 2 cases", read only as lack of efficacy
    r = rec(outcome='Reason given in the registry: "No improvement obtained in 3 cases. Retinal detachment observed in 2 cases". ')
    r["stop_reasons"] = ["Negative"]
    assert "harm_unread" in hits(r)
    r["stop_reasons"] = ["Negative", "Safety_Sideeffects"]
    assert "harm_unread" not in hits(r)
    r["stop_reasons"] = ["Negative"]
    r["outcome"]["description"] = 'Reason given in the registry: "No safety concerns; futility". '
    assert "harm_unread" not in hits(r)


def test_issue_allow_holds_only_the_four_wording_scans_web_cancelled():
    # Web, 19 Dec 2026, "yeah they are unnecessary": measure_missing, no_condition, no_treatment and measure_cut_silent
    # stop blocking first IDs (blind check of 18 Dec: 4 of 30 sampled blocks right, e.g. 'Pancreatic Neoplasms' against
    # 'Pancreas Cancer'). Every other scan still blocks; the four still run and are counted.
    iss = mod("issuable")
    allow = iss.load_allow(str(REVIEW / "issue-allow.json"))
    assert set(allow) == {"measure_missing", "no_condition", "no_treatment", "measure_cut_silent",
                          "quote_cut", "measure_cut", "title_cut", "phase_missing"}   # the last four: Web, 19 Dec, 11:30
    assert all(w["agreed_by"] == "Web" and w["date"] == "2026-12-19" for w in allow.values())
    assert set(allow) <= set(scans.NAMES)
    r = rec("DF2", summary='A trial, "Drug X for Heart Disease (DF2)", was terminated; reason given: "futility".')
    hits = {"measure_missing": ["DF2"], "quote_cut": []}
    ok, blocked = iss.issuable(["DF2"], {"DF2": r}, hits, allow, set())
    assert ok == ["DF2"] and blocked == {}
    ok, blocked = iss.issuable(["DF2"], {"DF2": r}, {"head_to_head": ["DF2"]}, allow, set())
    assert ok == [] and blocked == {"DF2": ["head_to_head"]}
