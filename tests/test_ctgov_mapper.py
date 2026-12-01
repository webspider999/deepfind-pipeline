"""Tests for mapper 1 (ClinicalTrials.gov). The studies here are TEST DATA shaped like
ClinicalTrials.gov API v2 records; their NCT numbers and names are made up and are not real trials.
The stop-reason texts in the full-run tests are quoted from real registry entries (their NCT numbers
are in the comments), because the mapper 0.3 rules were set against them."""
import copy
import gzip
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ctgov import mapper, run  # noqa: E402
from ctgov.nrr_import import nrr  # noqa: E402

BY = "model:opentargets/clinical_trial_stop_reasons@0123456789ab"


def study(**over):
    s = {
        "protocolSection": {
            "identificationModule": {"nctId": "NCT00000001", "briefTitle": "Testdrug-A in Test Condition (TEST DATA)"},
            "statusModule": {
                "overallStatus": "TERMINATED",
                "whyStopped": "Futility at interim analysis (test text)",
                "studyFirstSubmitDate": "2015-01-10",
                "startDateStruct": {"date": "2015-03-01", "type": "ACTUAL"},
                "completionDateStruct": {"date": "2017-06", "type": "ACTUAL"},
                "lastUpdatePostDateStruct": {"date": "2018-01-05"},
            },
            "conditionsModule": {"conditions": ["Test Condition"]},
            "designModule": {
                "studyType": "INTERVENTIONAL",
                "phases": ["PHASE2", "PHASE3"],
                "designInfo": {"allocation": "RANDOMIZED", "interventionModel": "PARALLEL",
                               "primaryPurpose": "TREATMENT", "maskingInfo": {"masking": "QUADRUPLE"}},
                "enrollmentInfo": {"count": 412, "type": "ACTUAL"},
            },
            "armsInterventionsModule": {"interventions": [
                {"type": "DRUG", "name": "Testdrug-A"}, {"type": "DRUG", "name": "Placebo"}]},
            "outcomesModule": {"primaryOutcomes": [{"measure": "Change in Test Score at Week 52"}]},
            "referencesModule": {"references": []},
        },
        "derivedSection": {"conditionBrowseModule": {"meshes": [{"id": "D000000", "term": "Test Condition Term"}]}},
        "hasResults": False,
    }
    for path, value in over.items():
        d = s
        keys = path.split("__")
        for k in keys[:-1]:
            d = d.setdefault(k, {})
        if value is None:
            d.pop(keys[-1], None)
        else:
            d[keys[-1]] = value
    return s


def m(s, labels=("Negative",), scores=None):
    """Maps a test study; by default the classifier is confident (0.95) in every label it gives."""
    labels = list(labels) if labels is not None else None
    if scores is None and labels:
        scores = {lab: 0.95 for lab in labels}
    return mapper.map_study(s, labels, labelled_by=BY, retrieved="2026-11-29", added="2026-11-29", scores=scores)


def test_futility_trial_maps_to_a_valid_record():
    r, why = m(study())
    assert why is None
    assert nrr.validate(r) == ([], [])
    assert nrr.is_draft_id(r["id"]) and r["url"].endswith(r["id"])
    assert r["stop_reasons"] == ["Negative"] and r["stop_reasons_by"] == BY
    assert r["counts_against_claim"] == "yes"
    assert r["failure_type"] == "stopped_early" and r["confidence_tier"] == "registry"
    assert r["summary"] == ("A phase 2/3 trial of Testdrug-A in Test Condition (412 enrolled) was terminated for "
                            "lack of efficacy or futility (registry entry; stop reason classed by a model).")
    assert r["claim"] == "In Test Condition, Testdrug-A meets this trial's primary outcome: Change in Test Score at Week 52."
    assert r["tested_on"] == {"description": "Conditions listed in the registry: Test Condition", "sample_size": 412,
                              "sample_unit": "participants enrolled"}
    assert r["id"] == nrr.id_make(nrr.DRAFT_FROM + 1)  # fix 7: DF9 + the NCT number
    assert r["method"]["design"] == "randomised trial" and r["method"]["preregistered"] is True
    assert r["dates"] == {"added": "2026-11-29", "result": "2017-06"}


def test_source_words_kept_and_linked():
    r, _ = m(study())
    src = r["source"]
    assert src["record_id"] == "NCT00000001"
    assert src["url"] == "https://clinicaltrials.gov/study/NCT00000001"
    assert src["original_labels"]["whyStopped"] == "Futility at interim analysis (test text)"
    assert '"Futility at interim analysis (test text)"' in r["outcome"]["description"]
    assert src["original_labels"]["overallStatus"] == "TERMINATED"
    assert "classifier" not in json.dumps(src["original_labels"])  # model output is not passed off as source codes
    assert BY in src["changes"]


def test_placebo_is_not_the_treatment_under_test():
    r, _ = m(study())
    assert "Placebo" not in r["claim"] and "Placebo" not in r["summary"]
    assert all(e["name"] != "Placebo" for e in r["entities"])
    assert "Placebo (drug)" in r["method"]["description"]  # still described as part of the design


def test_business_stop_says_it_does_not_bear_on_the_treatment():
    r, _ = m(study(), labels=["Business or Administrative"])
    assert r["counts_against_claim"] == "no"
    assert "terminated for business or administrative reasons, which does not bear on whether it works" in r["summary"]


def test_several_reasons():
    r, _ = m(study(), labels=["Insufficient Enrolment", "Negative"])
    assert r["stop_reasons"] == ["Insufficient Enrolment", "Negative"] and r["counts_against_claim"] == "yes"
    r, _ = m(study(), labels=["Insufficient Enrolment", "Interim Analysis"])
    assert r["counts_against_claim"] == "unclear" and "does not show whether it worked" in r["summary"]


@pytest.mark.parametrize("raw,cat", [
    ("Insufficient_Enrollment", "Insufficient Enrolment"), ("Safety_Sideeffects", "Safety and Side Effects"),
    ("Business_Administrative", "Business or Administrative"), ("Covid19", "Covid 19"),
    ("Study_Staff_Moved", "Study Staff Moved"), ("negative", "Negative"), ("Endpoint_Met", "Endpoint Met"),
])
def test_classifier_label_names_are_matched(raw, cat):
    assert mapper.to_categories([raw]) == [cat]


def test_unknown_label_is_an_error_not_a_guess():
    with pytest.raises(ValueError):
        mapper.to_categories(["Weather"])


def test_withdrawn_trial():
    r, _ = m(study(protocolSection__statusModule__overallStatus="WITHDRAWN",
                   protocolSection__designModule__enrollmentInfo={"count": 0, "type": "ACTUAL"}),
             labels=["Business or Administrative"])
    assert "was withdrawn before enrolling anyone for business" in r["summary"]
    assert "(0 enrolled)" not in r["summary"]
    assert r["tested_on"]["sample_size"] == 0


def test_estimated_enrolment_is_not_reported_as_a_sample():
    r, _ = m(study(protocolSection__designModule__enrollmentInfo={"count": 300, "type": "ESTIMATED"}))
    assert "sample_size" not in r["tested_on"]
    assert "planned enrolment 300, an estimate; not the number actually enrolled" in r["tested_on"]["description"]
    assert "enrolled)" not in r["summary"]


def test_fix2_registry_result_tags_do_not_raise_the_tier():
    r, _ = m(study(protocolSection__referencesModule={"references": [
        {"type": "BACKGROUND", "pmid": "1"}, {"type": "RESULT", "pmid": "12345678"}]}))
    assert r["confidence_tier"] == "registry"
    assert "report" not in r["links"]
    assert r["source"]["original_labels"]["resultReferencePmids"] == ["12345678"]
    assert "(registry entry; stop reason classed by a model)" in r["summary"]


@pytest.mark.parametrize("over,labels,reason", [
    ({"protocolSection__statusModule__overallStatus": "SUSPENDED"}, ["Negative"], "status SUSPENDED not taken in"),
    ({"protocolSection__statusModule__overallStatus": "COMPLETED"}, ["Negative"], "status COMPLETED not taken in"),
    ({"protocolSection__statusModule__whyStopped": None}, ["Negative"], "no stop reason given in the registry"),
    ({"protocolSection__designModule__studyType": "OBSERVATIONAL"}, ["Negative"], "not an interventional study"),
    ({"protocolSection__armsInterventionsModule": {"interventions": [{"type": "DRUG", "name": "Placebo"}]}},
     ["Negative"], "no active intervention named"),
    ({"protocolSection__conditionsModule": {"conditions": []}}, ["Negative"], "no condition named"),
    ({}, [], "classifier gave no confident stop reason"),
    ({}, None, "classifier gave no confident stop reason"),
    ({}, ["Endpoint Met"], "stopped for success or endpoint met"),
    ({}, ["Success", "Business or Administrative"], "stopped for success or endpoint met"),
    ({}, ["Invalid Reason"], "stop reason says nothing about why (invalid or no context)"),
    ({}, ["Invalid Reason", "No Context"], "stop reason says nothing about why (invalid or no context)"),
    ({"protocolSection__statusModule__overallStatus": "WITHDRAWN"}, ["Negative"],
     "held for review: withdrawn before enrolling, yet classed as negative or safety"),
    ({"protocolSection__statusModule__overallStatus": "WITHDRAWN"}, ["Safety and Side Effects", "Business or Administrative"],
     "held for review: withdrawn before enrolling, yet classed as negative or safety"),
])
def test_skips(over, labels, reason):
    r, why = m(study(**over), labels=labels)
    assert r is None and why == reason


def test_long_names_still_fit_one_sentence():
    names = [{"type": "DRUG", "name": f"Testdrug-{i} extended release oral formulation in combination regimen"} for i in range(5)]
    conds = [f"Test Condition number {i} with a very long descriptive registry label" for i in range(4)]
    r, why = m(study(protocolSection__armsInterventionsModule={"interventions": names},
                     protocolSection__conditionsModule={"conditions": conds}),
               labels=["Insufficient Enrolment", "Business or Administrative", "Logistics or Resources"])
    assert why is None and len(r["summary"]) <= 300
    assert nrr.validate(r) == ([], [])


def test_registered_in_advance():
    f = mapper._registered_in_advance
    assert f("2015-01-10", "2015-03-01") is True
    assert f("2015-04-10", "2015-03-01") is False
    assert f("2015-01-10", "2015-03") is True
    assert f("2015-03-10", "2015-03") is None
    assert f(None, "2015-03") is None


def test_run_end_to_end(tmp_path):
    studies = [study(protocolSection__identificationModule={"nctId": f"NCT0000000{i}"}) for i in range(1, 6)]
    studies[3]["protocolSection"]["statusModule"]["overallStatus"] = "SUSPENDED"
    sp = tmp_path / "studies.jsonl"
    sp.write_text("".join(json.dumps(s) + "\n" for s in studies))
    sp.with_suffix(".meta.json").write_text(json.dumps({"retrieved": "2026-11-29", "total_in_registry": 5}))
    lp = tmp_path / "labels.jsonl"
    lp.write_text("".join(json.dumps({"nct": f"NCT0000000{i}", "labels": ["Negative"], "scores": {"Negative": 0.95}}) + "\n"
                          for i in range(1, 6)))
    lp.with_suffix(".model.json").write_text(json.dumps({
        "model": "opentargets/clinical_trial_stop_reasons", "revision": "0123456789abcdef", "problem_type": None,
        "multi_label": False, "threshold": 0.5, "labels": ["Negative"]}))
    out = tmp_path / "out"
    assert run.main(["--studies", str(sp), "--labels", str(lp), "--out", str(out), "--sample", "2"]) == 0
    report = json.loads((out / "report.json").read_text())
    assert report["records_mapped"] == 4 and report["skipped"] == {"status SUSPENDED not taken in": 1}
    assert report["review_counts_against"] == 4 and report["review_held"] == 0
    assert len(gzip.open(out / "labels.jsonl.gz", "rt").read().splitlines()) == 5  # fix 8: every trial's scores
    assert len((out / "review" / "counts-against.jsonl").read_text().splitlines()) == 4
    recs = [json.loads(l) for l in gzip.open(out / "records.jsonl.gz", "rt")]
    assert len({r["id"] for r in recs}) == 4 and all(nrr.is_draft_id(r["id"]) for r in recs)
    assert all(nrr.validate(r)[0] == [] for r in recs)
    assert len(list((out / "sample").glob("*.json"))) == 2
    assert "4 records mapped" in (out / "report.md").read_text().replace("**", "")
    # Mapper 0.5: four trials alike in every word but their number; each sentence names its own registry entry.
    assert len({r["summary"] for r in recs}) == 4 and report["summaries_shared"] == 0
    assert all(f"(registry entry {r['source']['record_id']};" in r["summary"] for r in recs)


# ----- one test per Day 4 fix (see CHANGELOG.md) -----

def arms(*groups, interventions):
    return {"armGroups": [{"label": l, "type": t} for l, t in groups], "interventions": interventions}


def test_fix1_comparator_is_not_the_treatment():
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Dressing A", "EXPERIMENTAL"), ("Dressing B", "ACTIVE_COMPARATOR"),
        interventions=[{"type": "DEVICE", "name": "Testdressing-A", "armGroupLabels": ["Dressing A"]},
                       {"type": "DEVICE", "name": "Testdressing-B", "armGroupLabels": ["Dressing B"]}]))
    r, _ = m(s, labels=["Business or Administrative"])
    assert "Testdressing-B" not in r["summary"] and "Testdressing-B" not in r["claim"]
    assert "trial of Testdressing-A in" in r["summary"]
    assert "experimental arms" in r["source"]["changes"]


def test_fix1_background_therapy_in_both_arms_is_not_the_treatment():
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Add-on", "EXPERIMENTAL"), ("Control", "PLACEBO_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testdrug-A", "armGroupLabels": ["Add-on"]},
                       {"type": "DRUG", "name": "Standard chemotherapy", "armGroupLabels": ["Add-on", "Control"]},
                       {"type": "DRUG", "name": "Placebo", "armGroupLabels": ["Control"]}]))
    r, _ = m(s)
    assert "trial of Testdrug-A in" in r["summary"] and "chemotherapy" not in r["summary"]


def test_fix1_without_arms_controls_are_dropped_by_name():
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "OTHER", "name": "Testscore"}, {"type": "OTHER", "name": "Typical Standard of Care"}]})
    r, _ = m(s, labels=["Business or Administrative"])
    assert "Standard of Care" not in r["summary"] and "trial of Testscore in" in r["summary"]
    assert "controls dropped" in r["source"]["changes"]


def test_fix1_head_to_head_keeps_both():
    s = study(protocolSection__armsInterventionsModule=arms(
        ("A", "ACTIVE_COMPARATOR"), ("B", "ACTIVE_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testdrug-A", "armGroupLabels": ["A"]},
                       {"type": "DRUG", "name": "Testdrug-B", "armGroupLabels": ["B"]}]))
    r, _ = m(s)
    assert "Testdrug-A and Testdrug-B" in r["summary"]


def test_fix5_healthy_volunteers():
    r, _ = m(study(protocolSection__conditionsModule={"conditions": ["Healthy"]}), labels=["Business or Administrative"])
    assert " in healthy volunteers " in r["summary"] and r["claim"].startswith("In healthy volunteers,")
    assert r["tested_on"]["description"] == "Conditions listed in the registry: Healthy"


def test_fix6_one_more_is_singular():
    s = study(protocolSection__conditionsModule={"conditions": ["Test Condition", "Second Condition", "Third Condition"]})
    r, _ = m(s)
    assert "(and 1 more condition)" in r["claim"]
    s = study(protocolSection__conditionsModule={"conditions": ["A1", "A2", "A3", "A4"]})
    r, _ = m(s)
    assert "(and 2 more conditions)" in r["claim"]


def test_fix7_draft_id_is_stable_and_from_the_nct_number():
    a, _ = m(study(protocolSection__identificationModule={"nctId": "NCT01739348"}))
    b, _ = m(study(protocolSection__identificationModule={"nctId": "NCT01739348"}))
    assert a["id"] == b["id"] == nrr.id_make(9_001_739_348) and nrr.is_draft_id(a["id"])


def test_fix1b_control_name_filed_as_experimental_is_still_not_the_treatment():
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Score group", "ACTIVE_COMPARATOR"), ("Usual group", "EXPERIMENTAL"),
        interventions=[{"type": "OTHER", "name": "Testscore", "armGroupLabels": ["Score group"]},
                       {"type": "OTHER", "name": "Typical Standard of Care", "armGroupLabels": ["Usual group"]}]))
    r, _ = m(s, labels=["Business or Administrative"])
    assert "trial of Testscore in" in r["summary"] and "Standard of Care" not in r["summary"]


# ----- one test per full-run fix (mapper 0.3, see CHANGELOG.md) -----
# The stop-reason texts below are quoted from real registry entries in the full run (NCT numbers in comments),
# because the rules were set against them. The trials around them are still made-up test data.

def why(text, labels=("Negative",), scores=None, **over):
    return m(study(protocolSection__statusModule__whyStopped=text, **over), labels=labels, scores=scores)


@pytest.mark.parametrize("text", [
    "Stopped by DSMB for overwhelming benefit of indomethacin (unethical to withhold indomethacin from patients)",  # NCT00820612
    "Study has stopped for having met the primary endpoint.",                                    # NCT03892889
    "Interim analysis demonstrated significant benefit in intervention arm",                     # NCT01323595
    "Results showed statistically significant benefit in the experimental group",                # NCT00005776
    "On DSMB advice, trial recruitment has been halted for efficacy. F/U continues",             # NCT01492725
    "Study closed due to positive interim results.",                                             # NCT02734576
    "The study was stopped early due to successfully meeting the primary endpoint",              # NCT01425307
    "Randomization was stopped early because a significant beneficial effect of nutritional intervention was found",  # NCT01472237
    "Because at the interim analysis the pre-specified stopping boundary for an overwhelming benefit had been crossed.",  # NCT03262571
])
def test_fullrun_fix1_success_is_held_never_counted(text):
    r, w = why(text)
    assert r is None and w == mapper.HOLD_SUCCESS and w.detail
    r, w = why(text, labels=["Business or Administrative"])  # held whatever the classifier says
    assert r is None and w == mapper.HOLD_SUCCESS


@pytest.mark.parametrize("text", [
    "Interim analysis showed no significant benefit of levofloxacin.",                           # NCT07320534
    "Interim Analysis result indicated the study will not show a significant benefit of the study medication",  # NCT00428168
    "Lack of efficacy",
    "The study did not meet its primary endpoint.",
    "Voluntarily terminated due to benefit/risk assessment",                                     # NCT04644029
    "Inability to successfully recruit study participants",                                      # NCT02772887
    "Limited efficacy demonstrated in the contRAst program",                                     # NCT03970837
])
def test_fullrun_fix1_negated_or_unrelated_success_words_are_not_success(text):
    assert mapper.signals.success_statement(text) is None


@pytest.mark.parametrize("text", [
    "Upon recommendation of DSMB",                                                               # NCT00545597
    "The trial was stopped earlier than planned after an ad hoc interim analysis",               # NCT04660084
    "Efficacy",                                                                                  # NCT01062698
    "Safety data review",                                                                        # NCT03582007
    "not due to safety reasons",                                                                 # NCT04822701
])
def test_fullrun_fix2_no_stated_failure_is_held(text):
    r, w = why(text)
    assert r is None and w == mapper.HOLD_NO_FAILURE


@pytest.mark.parametrize("text", [
    "Lack of efficacy", "futility", "Study was terminated due to futility.", "Missed endpoint",
    "The primary efficacy endpoint was not met", "Extreme toxicity", "Safety concerns", "Safety",
    "Study halted due to adverse events", "The intervention was not effective for the outcomes",
    "concern over safety of rosiglitazone in heart failure", "Results were not promising",
    "The study was discontinued after the first 10 patients because of discouraging results.",
    "Based on data collected, the combination appeared to be poorly tolearated.",               # registry's own typo
])
def test_fullrun_stated_failure_or_harm_still_counts(text):
    r, w = why(text)
    assert w is None and r["counts_against_claim"] == "yes", text


def test_fullrun_fix3_thin_score_is_held():
    r, w = why("Lack of efficacy", scores={"Negative": 0.62})
    assert r is None and w == mapper.HOLD_LOW_SCORE and w.detail == "score 0.62"
    r, w = why("Lack of efficacy", scores={"Negative": 0.70})
    assert w is None and r["counts_against_claim"] == "yes"
    r, w = why("Lack of efficacy", scores={})  # no score kept: never counted
    assert r is None and w == mapper.HOLD_LOW_SCORE
    r, w = why("Drug toxicity", labels=["Safety and Side Effects"], scores={"Safety_Sideeffects": 0.91})  # raw label name
    assert w is None and r["counts_against_claim"] == "yes"


@pytest.mark.parametrize("text", [
    "Animal Safety Data",                                                                        # NCT00316550
    "Safety concerns from other studies.",                                                       # NCT00037622
    "Following the failure to demonstrate efficacy in EIG-UBX-001, the sponsor decided to terminate the study",  # NCT02736149
    "The study was halted after a Phase 3 study of dimebon failed to show efficacy.",            # NCT00704782
    "Safety issues from trials in CLL",                                                          # NCT02439138
    "Clinical study terminated due to preclinical safety findings in non-human primates.",       # NCT02555085
])
def test_fullrun_fix4_outside_evidence_is_held(text):
    r, w = why(text)
    assert r is None and w == mapper.HOLD_OUTSIDE and w.detail


def test_fullrun_fix4_this_study_is_not_outside():
    assert mapper.signals.outside_evidence("No effect of the ACE inhibitor evaluated halfway in the study") is None
    assert mapper.signals.outside_evidence("Study stopped due to safety concerns in both study arms") is None


@pytest.mark.parametrize("text", [
    "DSMB halted the study due to futility as a result of lower than anticipated HIV incidence rates",  # NCT00270257
    "Futility analysis undertaken, determined that study was underpowered.",                     # NCT00432328
    "termination due to futility (very slow patient enrollment)",                                # NCT00407147
])
def test_fullrun_fix2_failure_from_too_few_events_is_held(text):
    r, w = why(text)
    assert r is None and w == mapper.HOLD_TOO_FEW


def test_fullrun_fix2_lack_of_efficacy_with_slow_accrual_still_counts():
    r, w = why("Lack of efficacy and slow accrual")                                              # NCT01514864
    assert w is None and r["counts_against_claim"] == "yes"


def test_fullrun_fix5_terminated_with_nobody_enrolled_is_held():
    r, w = m(study(protocolSection__designModule__enrollmentInfo={"count": 0, "type": "ACTUAL"}))
    assert r is None and w == mapper.HOLD_NOBODY


def test_fullrun_fix6_empty_reason_beside_a_real_one():
    r, w = why("Study never opened; never enrolled participants", labels=["Insufficient Enrolment", "Invalid Reason"])
    assert w is None and r["counts_against_claim"] == "no"                                       # NCT00000270
    assert r["stop_reasons"] == ["Insufficient Enrolment", "Invalid Reason"]                     # the model's labels kept
    assert "gives no reason" not in r["summary"] and "too few participants enrolling" in r["summary"]


def test_fullrun_fix7_registry_escapes_are_removed():
    r, w = why(r"Study terminated as principal investigator \[PI\] left the university \& the site closed.",
               labels=["Study Staff Moved"],
               protocolSection__conditionsModule={"conditions": ["Huntington&#39;s Disease"]})
    assert w is None
    assert r["source"]["original_labels"]["whyStopped"] == \
        "Study terminated as principal investigator [PI] left the university & the site closed."
    assert "Huntington's Disease" in r["claim"] and "&#39;" not in json.dumps(r)
    assert "escapes removed" in r["source"]["changes"]


def test_fullrun_fix8_conditions_that_are_arms_or_controls():
    arms_ = {"armGroups": [{"label": "Active tDCS", "type": "EXPERIMENTAL"}, {"label": "Sham tDCS", "type": "SHAM_COMPARATOR"}],
             "interventions": [{"type": "DEVICE", "name": "Testdevice", "armGroupLabels": ["Active tDCS"]}]}
    r, w = m(study(protocolSection__armsInterventionsModule=arms_,
                   protocolSection__conditionsModule={"conditions": ["Active tDCS", "Sham tDCS"]}))
    assert r is None and w.startswith("no condition named") and "Sham tDCS" in w.detail
    r, w = m(study(protocolSection__conditionsModule={"conditions": ["Test Condition", "Placebo", "Double-blind Design"]}))
    assert w is None and r["claim"].startswith("In Test Condition, Testdrug-A meets")
    assert "left out of the claim as not conditions: Placebo; Double-blind Design" in r["source"]["changes"]
    assert "Placebo" in r["tested_on"]["description"]                                            # the registry's list, as listed
    r, w = m(study(protocolSection__conditionsModule={"conditions": ["Motor Vehicle Injury"]}))
    assert w is None and "Motor Vehicle Injury" in r["claim"]                                    # "vehicle" here is not a control
    # Arms are often labelled by condition: that does not make the condition an arm (regression found in the 0.3 run).
    by_cond = {"armGroups": [{"label": "Breast Cancer", "type": "EXPERIMENTAL"}, {"label": "Placebo Comparator: Placebo", "type": "PLACEBO_COMPARATOR"}],
               "interventions": [{"type": "DRUG", "name": "Testdrug-A", "armGroupLabels": ["Breast Cancer"]},
                                 {"type": "DRUG", "name": "Placebo", "armGroupLabels": ["Placebo Comparator: Placebo"]}]}
    r, w = m(study(protocolSection__armsInterventionsModule=by_cond, protocolSection__conditionsModule={"conditions": ["Breast Cancer"]}))
    assert w is None and r["claim"].startswith("In Breast Cancer, Testdrug-A meets")
    r, w = m(study(protocolSection__conditionsModule={"conditions": ["Active Crohn's Disease"]}))
    assert w is None and "Active Crohn's Disease" in r["claim"]                                  # "Active" alone is not an arm
    r, w = m(study(protocolSection__conditionsModule={"conditions": ["Test Condition", "Testdrug-A"]}))
    assert w is None and r["claim"].startswith("In Test Condition, Testdrug-A meets")              # the intervention is not a condition
    r, w = m(study(protocolSection__conditionsModule={"conditions": ["Testdrug-A HCl 50 MG Oral Tablet", "Placebo"]}))
    assert r is None and w.startswith("no condition named")                                      # NCT06140420's shape


def test_fullrun_fix9_every_skipped_and_held_trial_is_listed(tmp_path):
    studies = [study(protocolSection__identificationModule={"nctId": f"NCT0000000{i}"}) for i in range(1, 4)]
    studies[1]["protocolSection"]["statusModule"]["overallStatus"] = "SUSPENDED"
    studies[2]["protocolSection"]["statusModule"]["whyStopped"] = "Stopped for efficacy"
    sp = tmp_path / "studies.jsonl"
    sp.write_text("".join(json.dumps(s) + "\n" for s in studies))
    lp = tmp_path / "labels.jsonl"
    lp.write_text("".join(json.dumps({"nct": f"NCT0000000{i}", "labels": ["Negative"], "scores": {"Negative": 0.95}}) + "\n"
                          for i in range(1, 4)))
    lp.with_suffix(".model.json").write_text(json.dumps({"model": "m", "revision": "0123456789abcdef", "problem_type": None,
                                                         "multi_label": True, "threshold": 0.5, "labels": ["Negative"]}))
    out = tmp_path / "out"
    assert run.main(["--studies", str(sp), "--labels", str(lp), "--out", str(out), "--sample", "1"]) == 0
    skipped = [json.loads(l) for l in (out / "review" / "skipped.jsonl").read_text().splitlines()]
    held = [json.loads(l) for l in (out / "review" / "held.jsonl").read_text().splitlines()]
    assert [(x["nct"], x["reason"]) for x in skipped] == [("NCT00000002", "status SUSPENDED not taken in")]
    assert [(x["nct"], x["reason"], x["detail"]) for x in held] == [("NCT00000003", mapper.HOLD_SUCCESS, "Stopped for efficacy")]


def test_fullrun_fix11_an_early_phase_1_trial():
    r, w = m(study(protocolSection__designModule__phases=["EARLY_PHASE1"]))
    assert w is None and r["summary"].startswith("An early phase 1 trial of ")


def test_fullrun_summary_always_fits():
    names = [{"type": "DRUG", "name": "Testdrug-" + "x" * 90} for _ in range(6)]
    conds = ["Test Condition " + "y" * 110 for _ in range(6)]
    r, w = m(study(protocolSection__armsInterventionsModule={"interventions": names},
                   protocolSection__conditionsModule={"conditions": conds},
                   protocolSection__statusModule__overallStatus="WITHDRAWN",
                   protocolSection__designModule__phases=["EARLY_PHASE1", "PHASE1"]),
             labels=["Insufficient Enrolment", "Business or Administrative", "Logistics or Resources", "Study Staff Moved"])
    assert w is None and len(r["summary"]) <= 300


@pytest.mark.parametrize("text", [
    "Terminated for non-safety reasons.",                                                        # NCT03466216
    "Terminated for non-safety reasons when Sponsor felt that sufficient long-term safety data was obtained.",  # NCT01349673
    "Not related to safety concerns or lack of efficacy",                                        # NCT04190628
    "The early termination is not related to safety/toxicity but to initiate new Phase III with biomarker",  # NCT01444118
    "Following a serious adverse event that is unrelated to the study product, the sponsor paused the study",
])
def test_fullrun_fix2_denied_safety_or_efficacy_is_not_a_failure(text):
    r, w = why(text, labels=["Safety and Side Effects"])
    assert r is None and w in (mapper.HOLD_NO_FAILURE, mapper.HOLD_HARM_DENIED), text


@pytest.mark.parametrize("text", [
    "Not due to safety but due to a lack of efficacy at the 5 mg azeliragon dose.",              # NCT02080364
    "This study was terminated due to lack of clinical activity and not due to safety reasons.",  # NCT02296476
    "Terminated not based on safety concerns, but due to insufficient efficacy.",                # NCT01198002
    "The study has been terminated due to Non-Safety reasons because of lack of efficacy in the short-term acute phase.",  # NCT04947579
    "Risk of death at 3 months higher in Albumin group than in control group",                   # NCT01359813: harm in the treatment arm
])
def test_fullrun_fix2_failure_stated_beside_a_denied_safety_still_counts(text):
    r, w = why(text)
    assert w is None and r["counts_against_claim"] == "yes", text


def test_fullrun_fix2_harm_in_the_control_arm_is_held():
    for text in ["due to unexpectedly high rate of relapse in the active comparator arm.",       # NCT04402580
                 "too many side effect in the control arm (DMSO)"]:                              # NCT04268810
        r, w = why(text, labels=["Negative", "Safety and Side Effects"])
        assert r is None and w == mapper.HOLD_CONTROL_ARM, text


def test_fullrun_fix2_futility_of_enrolment_is_about_recruiting():
    r, w = why("The study was terminated early due to futility of enrolment and not for safety reasons.")  # NCT03221842
    assert r is None and w == mapper.HOLD_TOO_FEW


@pytest.mark.parametrize("text", [
    "Early termination not due to patient safety",                                               # NCT03603964
    "Study was terminated early by Heron, and was not terminated for safety reasons.",           # NCT04470622
    "The study was not stopped due to safety reasons",                                           # NCT05626751
    "Unanticipated and extremely high screen failure rate. There was no evidence of safety concerns in the study.",  # NCT05027867
    "No dose-limiting toxicity was observed. The sponsor concluded the study after 3 subjects at the higher dose level.",  # NCT00726687
    "Slow recruitment limited feasibility. No interim efficacy analysis was performed.",           # NCT02976766 (shape)
])
def test_fullrun_more_denials_are_not_failures(text):
    r, w = why(text)
    assert r is None and w.startswith(mapper.HOLD), text
    assert w != mapper.HOLD_SUCCESS


@pytest.mark.parametrize("text", [
    "The study was terminated early as the combination was deemed to be not tolerable, hence no efficacy analysis was conducted.",  # NCT01133990
    "The interim analysis showed a low probability that the study would meet the primary endpoint. The interim analysis did not demonstrate any safety concerns.",  # NCT02006069
    "No efficacy (interim.analysis)",                                                            # NCT01103583
    "No signal of significant toxicity and no signal of activity in the population of the study",  # NCT06162351
    "Based interim analysis results, Data Monitoring Committee did not believe the primary efficacy endpoint would be met. No patient safety concerns.",  # NCT02964325
    "Because of the low probability of achieving the primary endpoint.",                         # NCT00102791
])
def test_fullrun_more_failures_still_count(text):
    r, w = why(text)
    assert w is None and r["counts_against_claim"] == "yes", text


def test_fullrun_clinically_meaningful_goal_is_success():
    t = ("Study was terminated early having identified clinically meaningful magnitude of proteinuria reduction due to "
         "cemdisiran (study goal).")                                                            # NCT03841448
    r, w = why(t)
    assert r is None and w == mapper.HOLD_SUCCESS


@pytest.mark.parametrize("text", [
    "As a consequence of the results of IBM4809 which did not meet any of its efficacy endpoints.",  # NCT04049097
    "RECOVERY Trial results - no efficacy",                                                      # NCT04345692
])
def test_fullrun_named_other_trials_are_outside(text):
    r, w = why(text)
    assert r is None and w == mapper.HOLD_OUTSIDE, text


def test_fullrun_safety_label_with_harm_denied_is_held():
    for text in ["Safety reasons, though no safety issues arose.",                                  # NCT00577356
                 "No signal of significant toxicity and no signal of activity in the population"]:  # NCT06162351
        r, w = why(text, labels=["Safety and Side Effects"])
        assert r is None and w == mapper.HOLD_HARM_DENIED, text
    r, w = why("No signal of significant toxicity and no signal of activity in the population")  # labelled Negative: a failure
    assert w is None and r["counts_against_claim"] == "yes"


def test_fullrun_one_no_covers_a_list_of_harms():
    t = ("The Sponsor terminated study after dosing 2 dose groups (7 pts). RTX-224 was well-tolerated with no DLTs, "
         "no related deaths, SAEs or Gr. 3/4 AEs and cleared rapidly.")                          # NCT05219578
    assert mapper.signals.failure_statement(t) is None


@pytest.mark.parametrize("text", [
    "Toxicity in an independent study IMEX. The trial was subsequently terminated (54 pts instead of 140)",  # NCT00169221
    "Study stopped early following termination of associated clinical development program (due to lack of efficacy)",  # NCT03212690
    "This study was prematurely discontinued because the program for progressive supranuclear palsy was discontinued due to lack of efficacy",  # NCT03391765
    "Rofecoxib was withdrawn from the market due to safety concerns.",                           # NCT00904397
])
def test_fullrun_programme_and_independent_study_are_outside(text):
    r, w = why(text, labels=["Safety and Side Effects", "Negative"])
    assert r is None and w == mapper.HOLD_OUTSIDE, text


def test_fullrun_larger_sample_needed_is_too_few():
    r, w = why("interim analysis revealed no significant difference between study groups & increased sample size required to gain significance")  # NCT02518971
    assert r is None and w == mapper.HOLD_TOO_FEW


@pytest.mark.parametrize("text", [
    "Pre-specified non-inferiority criterion met at interim analysis.",                          # NCT03796650
    "The 95% confidence interval for non-inferiority was met before planned enrollment was reached.",  # NCT06369077
])
def test_fullrun_non_inferiority_met_is_success(text):
    r, w = why(text)
    assert r is None and w == mapper.HOLD_SUCCESS, text


@pytest.mark.parametrize("text", [
    "primary efficacy analysis at Week 24 did not demonstrate non-inferiority of raltegravir versus lopinavir",  # NCT00443703
    "Interim results showed that the HATCP material was not non-inferior to the AUTO graft.",    # NCT01770574
])
def test_fullrun_non_inferiority_not_shown_is_a_failure(text):
    r, w = why(text)
    assert w is None and r["counts_against_claim"] == "yes", text


@pytest.mark.parametrize("text,reason", [
    ("Study stopped since it was considered that one of the pre-defined stopping criterion was met.", "HOLD_NO_FAILURE"),  # NCT01016951
    ("The stopping rule was met and hence the study was closed", "HOLD_NO_FAILURE"),                # NCT01135329
    ("Phase 2 completed normally, Phase 3 terminated for futility due to lack of aggravation events.", "HOLD_TOO_FEW"),  # NCT04417257
    ("Enrollment futility", "HOLD_TOO_FEW"),                                                        # NCT01715012
    ("Safety concerns with the COX-2 specific inhibitor class of drug.", "HOLD_OUTSIDE"),            # NCT00904605
    ("LTS15823 was stopped after protocol specified interim analysis for futility of the parent EFC15392 study", "HOLD_OUTSIDE"),  # NCT04705051
])
def test_fullrun_acceptance_round_three(text, reason):
    r, w = why(text, labels=["Negative", "Safety and Side Effects"])
    assert r is None and w == getattr(mapper, reason), text


def test_fullrun_harm_in_the_comparators_group_is_held():
    arms_ = {"armGroups": [{"label": "Testdrug-A", "type": "EXPERIMENTAL"}, {"label": "Standard", "type": "ACTIVE_COMPARATOR"}],
             "interventions": [{"type": "DRUG", "name": "Testdrug-A", "armGroupLabels": ["Testdrug-A"]},
                               {"type": "DRUG", "name": "Cyclosporin A", "armGroupLabels": ["Standard"]}]}
    r, w = m(study(protocolSection__armsInterventionsModule=arms_,
                   protocolSection__statusModule__whyStopped="Terminated: higher rate of acute rejection in the Cyclosporin A group"),  # NCT01002339
             labels=["Safety and Side Effects"])
    assert r is None and w == mapper.HOLD_CONTROL_ARM and w.detail == "in the Cyclosporin A group"
    r, w = m(study(protocolSection__armsInterventionsModule=arms_,
                   protocolSection__statusModule__whyStopped="higher rate of acute rejection in the Testdrug-A group"),
             labels=["Safety and Side Effects"])
    assert w is None and r["counts_against_claim"] == "yes"                                       # harm in the treatment's own group still counts


@pytest.mark.parametrize("text,reason", [
    ("At 75% patient completion overall mortality was much lower than expected and without significant difference", "HOLD_TOO_FEW"),  # NCT02392689
    ("High dropout, problems recruiting, and smaller than expected decline in FEV1.", "HOLD_TOO_FEW"),  # NCT00839644
    ("Post-marketing reports of hepatotoxicity associated with obeticholic acid emerged", "HOLD_OUTSIDE"),  # NCT02039219
    ("Based on lack of efficacy in PAI2003, sponsor made the decision to discontinue the trial.", "HOLD_OUTSIDE"),  # NCT00973024
    ("This study was terminated due to the lack of efficacy of GSK1605786A in Crohn's disease based on the results of Study CCX114151.", "HOLD_OUTSIDE"),  # NCT01316939
])

def test_fullrun_acceptance_round_four(text, reason):
    r, w = why(text, labels=["Negative", "Safety and Side Effects"])
    assert r is None and w == getattr(mapper, reason), text


@pytest.mark.parametrize("text", [
    "Study terminated due to lack of efficacy of GSK2798745 in chronic cough.",                   # NCT03372603: the drug's code, this trial
    "Interim futility analyses identified a lack of SYNB1020 efficacy.",                         # NCT03447730
    "No clear benefit of GB1275 was observed either as monotherapy or in combination with pembrolizumab.",  # NCT04060342
])
def test_fullrun_a_drug_code_is_not_another_trial(text):
    r, w = why(text)
    assert w is None and r["counts_against_claim"] == "yes", text


@pytest.mark.parametrize("text,reason", [
    ("The DSMB recommended to stop the study after the interim analysis, as the results shown a superiority of the embolization arm.", "HOLD_SUCCESS"),  # NCT04742920
    ("an interim analysis to rule out futility was positive, we completed active patients and stopped recruitment", "HOLD_NO_FAILURE"),  # NCT04989413
    ("Enrollment suspended based upon interim analysis; subjects allowed to stay on study until disease progression.", "HOLD_NO_FAILURE"),  # NCT00061646
    ("Decision taken to halt progression of mefloquine as a potential partner for OZ439 as a single dose cure", "HOLD_NO_FAILURE"),  # NCT01615822
])
def test_fullrun_procedure_and_development_words_are_not_harm(text, reason):
    r, w = why(text)
    assert r is None and w == getattr(mapper, reason), text


@pytest.mark.parametrize("text", [
    "High rate of disease progression in the treatment arm", "high relapse rate",               # NCT00278564
    "Higher than expected occurrence of VTE (venous thromboembolic event)",                    # NCT03701711
    "Due to high incidence of neurological complication in those with ilioinguinal block",      # NCT00471692
])
def test_fullrun_harm_words_with_context_still_count(text):
    r, w = why(text)
    assert w is None and r["counts_against_claim"] == "yes", text


@pytest.mark.parametrize("text,reason", [
    ("Only Asia cohort is early terminated.Limited efficacy demonstrated in the contRAst program does not support a suitable", "HOLD_OUTSIDE"),  # NCT03970837
    ("recommendation by the study's DSMB due to insufficient data to determine efficacy.", "HOLD_TOO_FEW"),  # NCT01628198
])
def test_fullrun_acceptance_round_six(text, reason):
    r, w = why(text)
    assert r is None and w == getattr(mapper, reason), text


def test_fullrun_insufficient_efficacy_still_counts():
    r, w = why("Insufficient clinical benefit to participants at the selected recommended phase 2 dose in Part A.")  # NCT03449030
    assert w is None and r["counts_against_claim"] == "yes"


def test_a_measure_ending_in_a_full_stop_gives_one_full_stop():
    # mapper 0.3 wrote 2,417 claims ending in ".." (check of the prototype at v146, 1 Dec 2026), e.g. NCT00099691803's
    # "... Number of Participants Reporting a Serious Adverse Event.."
    r, _ = m(study(protocolSection__outcomesModule__primaryOutcomes=[{"measure": "Number of Participants Reporting a Serious Adverse Event."}]))
    assert r["claim"].endswith("primary outcome: Number of Participants Reporting a Serious Adverse Event.")
    assert not r["claim"].endswith("..")
    r, _ = m(study(protocolSection__outcomesModule__primaryOutcomes=[{"measure": "Score A."}, {"measure": "Score B."}]))
    assert r["claim"].endswith("Score A (and 1 more primary outcome).") and ".." not in r["claim"]


# ----- mapper 0.5 (sweep of the full 0.3 run, 1 Dec 2026) -----

@pytest.mark.parametrize("name", ["Control", "Control group", "None", "None available", "Observation", "Wait-list control",
                                  "Best Supportive Care", "Standard therapy", "Routine care", "No medication"])
def test_fix05_a_control_by_name_is_never_the_treatment(name):
    # NCT00146263 and 33 more named "Control" as a treatment; NCT02129699 "None, standard chemotherapy only".
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Drug arm", "EXPERIMENTAL"), ("Other arm", "EXPERIMENTAL"),
        interventions=[{"type": "DRUG", "name": "Testamab", "armGroupLabels": ["Drug arm"]},
                       {"type": "OTHER", "name": name, "armGroupLabels": ["Other arm"]}]))
    r, _ = m(s, labels=["Business or Administrative"])
    assert "trial of Testamab in" in r["summary"] and name not in r["claim"], r["claim"]


@pytest.mark.parametrize("name", ["Controlled-release metformin", "No drug name provided by sponsor; drug ABC-123",
                                  "Standard therapy + physical activity programme"])
def test_fix05_a_treatment_whose_name_only_starts_like_a_control_stays(name):
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Drug arm", "EXPERIMENTAL"), interventions=[{"type": "DRUG", "name": name, "armGroupLabels": ["Drug arm"]}]))
    r, _ = m(s, labels=["Business or Administrative"])
    assert r is not None and name[:20] in r["claim"]


def test_fix05_a_cut_inside_a_bracket_closes_it():
    # NCT00180414: "A trial of CRT devices with ventricular rate regulation [VRR] (CE… in Atrial Fibrillation".
    from ctgov.mapper import _short
    cut = _short("CRT devices with ventricular rate regulation [VRR] (CE marked, investigational) and more words here", 60)
    assert cut.count("(") == cut.count(")") and cut.count("[") == cut.count("]") and len(cut) <= 60


def test_fix05_names_and_measures_end_cleanly_and_open_brackets_close():
    # NCT00401895 "hepatic encephalopathy incidence:." ; NCT00578578 "eicosapentaenoic acid (EPA), in Coronary …";
    # NCT00403702 "Densiron [(F6H8) in Retinal Detachment".
    r, _ = m(study(protocolSection__outcomesModule__primaryOutcomes=[{"measure": "hepatic encephalopathy incidence:"}]))
    assert r["claim"].endswith("primary outcome: hepatic encephalopathy incidence.")
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Drug arm", "EXPERIMENTAL"), interventions=[{"type": "DRUG", "name": "eicosapentaenoic acid (EPA),", "armGroupLabels": ["Drug arm"]},
                                                     {"type": "DRUG", "name": "Densiron [(F6H8)", "armGroupLabels": ["Drug arm"]}]))
    r, _ = m(s, labels=["Business or Administrative"])
    assert "eicosapentaenoic acid (EPA) and Densiron [(F6H8)] in" in r["summary"]
    # the registry's own mismatch is left as written, never "repaired" by guessing
    from ctgov.mapper import balanced
    assert balanced("Overall response rate (complete clinical response [CCR) and partial response [PR])") == \
        "Overall response rate (complete clinical response [CCR) and partial response [PR])"


def test_fix06_a_name_ending_in_a_full_stop_and_entities_escaped_twice():
    # NCT00278486 "Hematopoietic stem cell transplantation. meets this trial's primary outcome" (about 250 sentences);
    # NCT06561425 "Lymphomas Non-Hodgkin&Amp;Amp;#39;s B-Cell".
    s = study(protocolSection__armsInterventionsModule={"interventions": [{"type": "OTHER", "name": "Hematopoietic stem cell transplantation."}]},
              protocolSection__conditionsModule={"conditions": ["Lymphomas Non-Hodgkin&Amp;Amp;#39;s B-Cell"]})
    r, _ = m(s, labels=["Business or Administrative"])
    assert "transplantation in Lymphomas Non-Hodgkin's B-Cell" in r["summary"]
    assert r["claim"].startswith("In Lymphomas Non-Hodgkin's B-Cell, Hematopoietic stem cell transplantation meets")
    assert "&" not in r["claim"] and ". meets" not in r["claim"]
