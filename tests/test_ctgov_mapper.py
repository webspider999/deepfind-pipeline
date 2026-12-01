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
    # mapper 0.10: the sentence says what the trial measured, and whose reading the stop reason is, in plain words
    assert r["summary"] == ("A phase 2/3 trial of Testdrug-A in Test Condition (412 enrolled), measuring Change in Test Score at "
                            "Week 52, was terminated; an automatic classifier read its stop reason as lack of efficacy or futility "
                            "(registry entry).")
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
    assert "was terminated; an automatic classifier read its stop reason as business or administrative reasons, which does not bear on whether it works" in r["summary"]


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
    assert "was withdrawn before enrolling anyone; an automatic classifier read its stop reason as business" in r["summary"]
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
    assert "an automatic classifier read its stop reason as" in r["summary"] and r["summary"].endswith("(registry entry).")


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
    assert all(f"(registry entry {r['source']['record_id']})." in r["summary"] for r in recs)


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


def test_fix1_head_to_head_is_held():
    # mapper 0.7 (Day 7 review): a claim naming both ("Testdrug-A and Testdrug-B meets …") misstated head-to-head trials;
    # futility there means no difference found, not that both failed (NCT02595840 afatinib against pemetrexed)
    s = study(protocolSection__armsInterventionsModule=arms(
        ("A", "ACTIVE_COMPARATOR"), ("B", "ACTIVE_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testdrug-A", "armGroupLabels": ["A"]},
                       {"type": "DRUG", "name": "Testdrug-B", "armGroupLabels": ["B"]}]))
    for labels in (["Negative"], ["Business or Administrative"]):
        r, w = m(s, labels=labels)
        assert r is None and w == mapper.HOLD_HEAD_TO_HEAD and "Testdrug-A" in w.detail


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


def expect(r, w, reason, text):
    if reason == "OUTSIDE":
        assert is_outside(r, w), text
    elif reason == "RECRUITING":
        assert w is None and r["counts_against_claim"] == "no" and r["stop_reasons_by"] == mapper.RULES, text
    else:
        assert r is None and w == getattr(mapper, reason), text


def is_outside(r, w):
    """Mapper 0.7 (Day 7 review, format answer 4): evidence from outside a trial never counts against its claim. The trial
    is a record stopped for another study, judged by DeepFind's rules, which is unclear; the outcome says what the rules read."""
    return (w is None and r["counts_against_claim"] == "unclear" and r["stop_reasons"] == ["Another Study"]
            and r["stop_reasons_by"] == mapper.RULES and "resting on another study's result" in r["summary"]
            and "evidence from outside this trial" in r["outcome"]["description"] and nrr.validate(r)[0] == [])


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
def test_fullrun_fix4_outside_evidence_is_unclear(text):
    r, w = why(text)
    assert is_outside(r, w), text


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
    # mapper 0.7: the rules' reading replaces the classifier's; recruiting does not bear on whether it works
    r, w = why("The study was terminated early due to futility of enrolment and not for safety reasons.")  # NCT03221842
    assert w is None and r["counts_against_claim"] == "no" and r["stop_reasons"] == ["Insufficient Enrolment"]
    assert r["stop_reasons_by"] == mapper.RULES and "futility in recruiting the trial, not the treatment" in r["summary"]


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
    assert is_outside(r, w), text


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
    assert is_outside(r, w), text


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
    ("Enrollment futility", "RECRUITING"),                                                          # NCT01715012
    ("Safety concerns with the COX-2 specific inhibitor class of drug.", "OUTSIDE"),                 # NCT00904605
    ("LTS15823 was stopped after protocol specified interim analysis for futility of the parent EFC15392 study", "OUTSIDE"),  # NCT04705051
])
def test_fullrun_acceptance_round_three(text, reason):
    r, w = why(text, labels=["Negative", "Safety and Side Effects"])
    expect(r, w, reason, text)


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
    ("Post-marketing reports of hepatotoxicity associated with obeticholic acid emerged", "OUTSIDE"),  # NCT02039219
    ("Based on lack of efficacy in PAI2003, sponsor made the decision to discontinue the trial.", "OUTSIDE"),  # NCT00973024
    ("This study was terminated due to the lack of efficacy of GSK1605786A in Crohn's disease based on the results of Study CCX114151.", "OUTSIDE"),  # NCT01316939
])

def test_fullrun_acceptance_round_four(text, reason):
    r, w = why(text, labels=["Negative", "Safety and Side Effects"])
    expect(r, w, reason, text)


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
    ("Only Asia cohort is early terminated.Limited efficacy demonstrated in the contRAst program does not support a suitable", "OUTSIDE"),  # NCT03970837
    ("recommendation by the study's DSMB due to insufficient data to determine efficacy.", "HOLD_TOO_FEW"),  # NCT01628198
])
def test_fullrun_acceptance_round_six(text, reason):
    r, w = why(text)
    expect(r, w, reason, text)


def test_fullrun_insufficient_efficacy_still_counts():
    r, w = why("Insufficient clinical benefit to participants at the selected recommended phase 2 dose in Part A.")  # NCT03449030
    assert w is None and r["counts_against_claim"] == "yes"


def test_a_measure_ending_in_a_full_stop_gives_one_full_stop():
    # mapper 0.3 wrote 2,417 claims ending in ".." (check of the prototype at v146, 1 Dec 2026), e.g. NCT00099691803's
    # "... Number of Participants Reporting a Serious Adverse Event.."
    r, _ = m(study(protocolSection__outcomesModule__primaryOutcomes=[{"measure": "Change in Test Score at Week 12."}]))
    assert r["claim"].endswith("primary outcome: Change in Test Score at Week 12.")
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


# ----- mapper 0.7 (Day 7 review of 100 mapped records and of all 2,000 counts-against trials, 1 Dec 2026) -----
# Stop-reason texts are quoted from the real registry entries named in the comments; the trials around them are test data.

SAFETY_FIRST = [{"measure": "Number of Participants With Adverse Events"}]


def test_day7_claim_follows_the_stop_reason():
    # 273 efficacy stops named a safety measure and 340 safety stops named an efficacy measure in the 0.6 run
    r, _ = m(study(protocolSection__outcomesModule__primaryOutcomes=SAFETY_FIRST))
    assert r["claim"] == "In Test Condition, Testdrug-A shows a benefit (this trial's primary outcomes measure only safety)."
    r, _ = m(study(protocolSection__outcomesModule__primaryOutcomes=SAFETY_FIRST + [{"measure": "Overall Response Rate"}]))
    assert r["claim"] == "In Test Condition, Testdrug-A meets this trial's primary outcome: Overall Response Rate."
    r, _ = m(study(protocolSection__statusModule__whyStopped="Hepatic safety signal identified."),  # NCT00762684
             labels=["Safety and Side Effects"])
    assert r["claim"] == "In Test Condition, Testdrug-A can be used safely as tested in this trial."
    r, _ = m(study(protocolSection__statusModule__whyStopped="Lack of benefit and safety concern"),  # NCT00549757
             labels=["Negative", "Safety and Side Effects"])
    assert r["claim"] == ("In Test Condition, Testdrug-A meets this trial's primary outcome: Change in Test Score at Week 52, "
                          "and can be used safely as tested in this trial.")
    r, _ = m(study(protocolSection__outcomesModule__primaryOutcomes=SAFETY_FIRST), labels=["Business or Administrative"])
    assert r["claim"] == "In Test Condition, Testdrug-A can be used safely as tested in this trial."
    pk = [{"measure": "Maximum Plasma Concentration (Cmax)"}]
    r, _ = m(study(protocolSection__outcomesModule__primaryOutcomes=pk), labels=["Business or Administrative"])
    assert r["claim"].endswith("meets this trial's primary outcome: Maximum Plasma Concentration (Cmax).")


@pytest.mark.parametrize("arm_label,arm_type,name", [
    ("Placebo", "EXPERIMENTAL", "Placebos"),                                      # NCT03535675
    ("Group 2: Single dose Placebo", "EXPERIMENTAL", "Tris Buffered Saline (TBS)"),  # NCT05238025
    ("Saline", "PLACEBO_COMPARATOR", "Normal saline"),                            # NCT00642382, drug arm filed as a comparator
])
def test_day7_a_placebo_by_any_name_or_arm_is_never_the_treatment(arm_label, arm_type, name):
    drug_type = "ACTIVE_COMPARATOR" if arm_type == "PLACEBO_COMPARATOR" else "EXPERIMENTAL"
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Drug arm", drug_type), (arm_label, arm_type),
        interventions=[{"type": "DRUG", "name": "Testamab", "armGroupLabels": ["Drug arm"]},
                       {"type": "DRUG", "name": name, "armGroupLabels": [arm_label]}]))
    r, w = m(s)
    assert w is None and "Testamab" in r["claim"] and name not in r["claim"], (w, r and r["claim"])
    assert [e["name"] for e in r["entities"] if e["type"] != "condition"] == ["Testamab"]


@pytest.mark.parametrize("name", ["Diluent", "Negative Control - Intradermal Diluent", "Standard PIV Dressing"])  # NCT05216510, NCT01292070, NCT02725788
def test_day7_diluents_and_standard_care_by_name_are_controls(name):
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "DRUG", "name": "Testamab"}, {"type": "OTHER", "name": name}]})
    r, _ = m(s, labels=["Business or Administrative"])
    assert name not in r["claim"] and "Testamab" in r["claim"]


def test_day7_study_procedures_are_not_treatments_beside_a_drug():
    # NCT01239355 and 42 more named "Laboratory Biomarker Analysis" and the like, typed as drugs
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "DRUG", "name": "Testamab"}, {"type": "OTHER", "name": "Laboratory Biomarker Analysis"},
        {"type": "OTHER", "name": "Pharmacological Study"}, {"type": "OTHER", "name": "Quality-of-Life Assessment"}]})
    r, _ = m(s, labels=["Business or Administrative"])
    assert "Biomarker" not in r["claim"] and "Testamab" in r["claim"] and "more intervention" not in r["claim"]
    assert "Laboratory Biomarker Analysis" in r["method"]["description"]  # the registry's full list stays
    s = study(protocolSection__armsInterventionsModule={"interventions": [{"type": "PROCEDURE", "name": "Research tumor biopsy"}]})
    r, _ = m(s, labels=["Business or Administrative"])
    assert "Research tumor biopsy" in r["claim"]  # named alone, the procedure is what was tested


def test_day7_background_treatment_is_held():
    # NCT00423189: ranibizumab in both arms; photodynamic therapy was tested
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Ranibizumab + PDT", "EXPERIMENTAL"), ("Ranibizumab", "ACTIVE_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testizumab", "armGroupLabels": ["Ranibizumab + PDT", "Ranibizumab"]}]))
    r, w = m(s)
    assert r is None and w == mapper.HOLD_BACKGROUND
    # a placebo-then-drug arm (NCT04248465) is not background: the drug is what was tested
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Testizumab", "EXPERIMENTAL"), ("Placebo then Testizumab", "PLACEBO_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testizumab", "armGroupLabels": ["Testizumab", "Placebo then Testizumab"]},
                       {"type": "DRUG", "name": "Placebo", "armGroupLabels": ["Placebo then Testizumab"]}]))
    r, w = m(s)
    assert w is None and "Testizumab" in r["claim"]


def test_day7_dose_arms_of_one_drug_are_not_head_to_head():
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Low", "EXPERIMENTAL"), ("High", "EXPERIMENTAL"),
        interventions=[{"type": "DRUG", "name": "Testamab 10 mg", "armGroupLabels": ["Low"]},
                       {"type": "DRUG", "name": "Testamab 40 mg", "armGroupLabels": ["High"]}]))
    r, w = m(s)
    assert w is None and r["counts_against_claim"] == "yes"


@pytest.mark.parametrize("text,held", [
    ("Cohort A,B,C end enrollments. Cohort D and E were considered to have no significant clinical benefit at the SMC meeting and decided to terminate enrollment.", True),  # NCT03838848
    ("Terminated: higher rate of acute rejection in the Testamab group", True),                    # NCT01002339 (shape)
    ("VIR-2482 1200 mg did not demonstrate efficacy versus placebo in the primary analysis of the primary endpoint", True),  # NCT05567783
    ("No clear benefit of GB1275 was observed either as monotherapy or in combination with pembrolizumab.", False),  # NCT04060342
    ("Interim analysis showed no difference between groups", False),                                # NCT05441579
    ("This study was halted prematurely because the efficacy endpoints were not met for either treatment arm.", False),  # NCT03323398
])
def test_day7_a_stop_naming_part_of_the_trial_is_held(text, held):
    s = study(protocolSection__statusModule__whyStopped=text, protocolSection__armsInterventionsModule=arms(
        ("Testamab", "EXPERIMENTAL"), ("Testinib", "EXPERIMENTAL"), ("Placebo", "PLACEBO_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testamab", "armGroupLabels": ["Testamab"]},
                       {"type": "DRUG", "name": "Testinib", "armGroupLabels": ["Testinib"]},
                       {"type": "DRUG", "name": "Placebo", "armGroupLabels": ["Placebo"]}]))
    r, w = m(s, labels=["Negative", "Safety and Side Effects"])
    assert (w == mapper.HOLD_PART) == held, (text, w)


@pytest.mark.parametrize("text,ident", [
    ("In HPS2-THRIVE, MK-0524A did not meet the primary efficacy objective and there was a significant increase in incidence of some types of non-fatal SAEs",  # NCT01274559
     {"nctId": "NCT01274559", "briefTitle": "Efficacy and Safety of ER Niacin/Laropiprant (TEST DATA)"}),
    ("This study was terminated early because the primary endpoint of PARAGON-HF was not met.",  # NCT03909295
     {"nctId": "NCT03909295", "briefTitle": "An Open-label Extension Study of Testdrug-A in Subjects Who Completed PARAGON-HF"}),
    ("Study DAR-312 did not meet its primary co-endpoints.",  # NCT00389675, sponsor ID DAR-312-E
     {"nctId": "NCT00389675", "briefTitle": "A Long-Term Safety Extension Study to the Phase 3 Study (Protocol DAR-312) (TEST DATA)",
      "orgStudyIdInfo": {"id": "Protocol DAR-312-E"}}),
    ("This study was terminated early due to lack of efficacy based on the results of Part I of the AURORA study.",  # NCT03059446
     {"nctId": "NCT03059446", "briefTitle": "Rollover Study of Testdrug-A (TEST DATA)"}),
    ("Based on interim Analysis outcome being futile for FLZ3001; decision was taken to stop (early terminate) both FLZ3001/3002",  # NCT03381196
     {"nctId": "NCT03381196", "briefTitle": "Testdrug-A in Hospitalized Patients (TEST DATA)", "secondaryIdInfos": [{"id": "63623872FLZ3002"}]}),
    ("Phase 3 clinical trial of somavaratan in PGHD did not meet its primary endpoint of non-inferiority.",  # NCT02719990
     {"nctId": "NCT02719990", "briefTitle": "Open-label Extension Study of Long-term Testdrug-A (TEST DATA)"}),
    ("After the analysis of the main ADORE study it is concluded that there is no clinical benefit for the patients.",  # NCT05866926
     {"nctId": "NCT05866926", "briefTitle": "Study of the Long-term Safety of Testdrug-A (TEST DATA)", "acronym": "ADOREXT"}),
])
def test_day7_another_studys_result_is_outside(text, ident):
    s = study(protocolSection__statusModule__whyStopped=text, protocolSection__identificationModule=ident,
              protocolSection__armsInterventionsModule={"interventions": [
                  {"type": "DRUG", "name": "MK-0524A"}, {"type": "DRUG", "name": "Placebo"}]})
    r, w = m(s, labels=["Negative", "Safety and Side Effects"])
    assert is_outside(r, w), text


@pytest.mark.parametrize("text,ident", [
    ("AIM-HIGH was stopped on the recommendation of the DSMB because of lack of efficacy of niacin in preventing primary outcome events.",  # NCT00120289
     {"nctId": "NCT00120289", "briefTitle": "Niacin Plus Statin to Prevent Vascular Events (TEST DATA)", "acronym": "AIM-HIGH"}),
    ("251PP301(PASSPORT) primary endpoint was not met;Biogen decision to close the study early.",  # NCT03068468
     {"nctId": "NCT03068468", "briefTitle": "Study of Testdrug-A in PSP (TEST DATA)", "acronym": "PASSPORT", "orgStudyIdInfo": {"id": "251PP301"}}),
    ("The VITAL study was terminated due to futility analysis",  # NCT02312206
     {"nctId": "NCT02312206", "briefTitle": "The VITAL Amyloidosis Study of Testdrug-A (TEST DATA)"}),
])
def test_day7_the_trials_own_name_is_not_another_study(text, ident):
    r, w = m(study(protocolSection__statusModule__whyStopped=text, protocolSection__identificationModule=ident))
    assert w is None and r["counts_against_claim"] == "yes", text


@pytest.mark.parametrize("text,cat", [
    ("Study terminated prematurely due to operational futility.", "Logistics or Resources"),       # NCT04892680
    ("Operational futility (i.e. near zero circulation of influenza in the community during year 2)", "Logistics or Resources"),  # NCT04141917
    ("Study futility with regards to recruitment", "Insufficient Enrolment"),                       # NCT02547142
    ("Stopped early for futility, unable to meet accrual goals", "Insufficient Enrolment"),         # NCT00782834
])
def test_day7_futility_in_running_the_trial_does_not_count(text, cat):
    r, w = why(text)
    assert w is None and r["counts_against_claim"] == "no" and r["stop_reasons"] == [cat], text
    assert r["stop_reasons_by"] == mapper.RULES and "a model had classed it as Negative" in r["outcome"]["description"]
    assert "DeepFind's fixed rules read its stop reason as futility in" in r["summary"]


@pytest.mark.parametrize("text,labels,reason", [
    ("The study was stopped due to suspicion of a safety issue that was later found to be negligible", ["Safety and Side Effects"], "HOLD_HARM_DOUBTED"),  # NCT05631431
    ("Stopped by the IP, because the first 6 patients recruited had died and it was unknown if it represented any safety risk or if the sample was insufficient to evaluate the study hypotesis.", ["Safety and Side Effects"], "HOLD_HARM_DOUBTED"),  # NCT04390152
    ("Terminated due to futility. Post-enrollment analysis of baseline disease severity indicated that the enrolled population would not allow for a meaningful assessment of the treatment effect on the primary endpoint.", ["Negative"], "HOLD_NO_ASSESSMENT"),  # NCT06659289
    ("Study was stopped due to perceived futility because the baseline pain score in first 40 patients was too low to be able demonstrate an improvement", ["Negative"], "HOLD_NO_ASSESSMENT"),  # NCT00773890
    ("Mild/moderate hepatic impairment (HI) cohorts completed with no impact to erdafitinib exposure. Severe HI cohort enrollment stopped early.", ["Negative"], "HOLD_NO_ASSESSMENT"),  # NCT03587363
    ("Futility and limited feasibility", ["Negative"], "HOLD_FUTILITY_UNCLEAR"),                    # NCT01275976
    ("due to difficulty with participant recruitment and data futility", ["Negative"], "HOLD_FUTILITY_UNCLEAR"),  # NCT03912428
])
def test_day7_doubted_harm_and_no_assessment_are_held(text, labels, reason):
    r, w = why(text, labels=labels)
    assert r is None and w == getattr(mapper, reason), text


def test_day7_real_harm_resolved_with_caution_still_counts():
    t = ("Unexpected adverse events were observed in a subset of patients on drug. In an over abundance of caution the "
         "study was terminated. All adverse events resolved with no sequelae.")                    # NCT05992922
    r, w = why(t, labels=["Safety and Side Effects"])
    assert w is None and r["counts_against_claim"] == "yes"


def test_day7_lack_of_efficacy_with_slow_accrual_still_counts():
    for t in ["Lack of efficacy and slow accrual", "Slow recruitment and lack of efficacy"]:      # NCT01514864, NCT02222363 (shape)
        r, w = why(t)
        assert w is None and r["counts_against_claim"] == "yes", t


def test_day7_a_treatment_every_arm_gives_is_background():
    # NCT00120289 (AIM-HIGH): niacin + simvastatin against simvastatin. Filed as a comparator, the simvastatin arm is a
    # control, and the claim names niacin, what the arms differ by.
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Combination Therapy", "EXPERIMENTAL"), ("Monotherapy", "ACTIVE_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testacin", "armGroupLabels": ["Combination Therapy"]},
                       {"type": "DRUG", "name": "Teststatin", "armGroupLabels": ["Combination Therapy", "Monotherapy"]}]))
    r, w = m(s)
    # mapper 0.10: what every arm gets is named as what the treatment was added to
    assert w is None and "Testacin added to Teststatin meets" in r["claim"]
    # Two arms under test, one the shared treatment alone, the other it with something added: the registry cannot say
    # which is new (mapper 0.8 named both in registry order, 0.7 the added one); mapper 0.9 says what the arms gave
    # (NCT01034657 LBH589 alone or with epoetin alfa; NCT06571708 gemcitabine, cisplatin and cemiplimab with or without fianlimab)
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Combination Therapy", "EXPERIMENTAL"), ("Monotherapy", "EXPERIMENTAL"),
        interventions=[{"type": "DRUG", "name": "Testacin", "armGroupLabels": ["Combination Therapy"]},
                       {"type": "DRUG", "name": "Teststatin", "armGroupLabels": ["Combination Therapy", "Monotherapy"]}]))
    r, w = m(s)
    assert w is None and "Teststatin with or without Testacin meets" in r["claim"]


# ----- mapper 0.8: the fix round after the Day 7 runs (each case is a 0.7 record read in the full run) -----

def test_v08_background_of_a_placebo_arm_filed_as_experimental():
    # NCT00430677 (abatacept in lupus nephritis) claimed "Corticosteroids and Mycophenolate mofetil": its placebo arm,
    # "Placebo+Corticosteroids+MMF", was filed as experimental, and a long-term extension arm gave abatacept alone
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Testmab 30 mg/kg+Steroid+Testmofetil", "EXPERIMENTAL"), ("Placebo+Steroid+Testmofetil", "EXPERIMENTAL"),
        ("Testmab 10mg/kg", "EXPERIMENTAL"),
        interventions=[{"type": "DRUG", "name": "Steroid", "armGroupLabels": ["Testmab 30 mg/kg+Steroid+Testmofetil", "Placebo+Steroid+Testmofetil"]},
                       {"type": "DRUG", "name": "Testmab", "armGroupLabels": ["Testmab 30 mg/kg+Steroid+Testmofetil"]},
                       {"type": "DRUG", "name": "Testmofetil", "armGroupLabels": ["Testmab 30 mg/kg+Steroid+Testmofetil", "Placebo+Steroid+Testmofetil"]},
                       {"type": "DRUG", "name": "Testmab", "armGroupLabels": ["Testmab 10mg/kg"]}]))
    r, w = m(s)
    assert w is None and r["claim"].startswith("In Test Condition, Testmab meets")


def test_v08_new_drug_alone_and_with_a_backbone_is_the_new_drug():
    # NCT03323398 claimed durvalumab for mRNA-2416 alone or with durvalumab
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Testnib alone", "EXPERIMENTAL"), ("Testnib + Testumab", "EXPERIMENTAL"),
        interventions=[{"type": "DRUG", "name": "Testnib", "armGroupLabels": ["Testnib alone", "Testnib + Testumab"]},
                       {"type": "DRUG", "name": "Testumab", "armGroupLabels": ["Testnib + Testumab"]}]))
    r, w = m(s)
    assert w is None and "Testnib with or without Testumab meets" in r["claim"]  # mapper 0.9 wording


def test_v08_dose_text_followed_by_does_not_explain_a_control_arm():
    # NCT01450696 (trastuzumab 10 mg/kg against 6 mg/kg, chemotherapy in both): "loading dose ... followed by 6 mg/kg"
    s = study(protocolSection__armsInterventionsModule={
        "armGroups": [{"label": "Testmab 10 mg/kg + chemo", "type": "EXPERIMENTAL"},
                      {"label": "Testmab 6 mg/kg + chemo", "type": "ACTIVE_COMPARATOR",
                       "description": "A loading dose of 8 mg/kg on Day 1 followed by 6 mg/kg every 3 weeks"}],
        "interventions": [{"type": "DRUG", "name": "Testmab", "armGroupLabels": ["Testmab 10 mg/kg + chemo", "Testmab 6 mg/kg + chemo"]},
                          {"type": "DRUG", "name": "Testplatin", "armGroupLabels": ["Testmab 10 mg/kg + chemo", "Testmab 6 mg/kg + chemo"]}]})
    r, w = m(s)
    assert r is None and w == mapper.HOLD_BACKGROUND


def test_v08_continuing_and_stopping_a_drug_is_head_to_head():
    # NCT01867047 "ACE-I Continuation group" against "ACE-I Cessation group"
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Continuation", "EXPERIMENTAL"), ("Cessation", "EXPERIMENTAL"),
        interventions=[{"type": "DRUG", "name": "Testpril Continuation", "armGroupLabels": ["Continuation"]},
                       {"type": "DRUG", "name": "Testpril Cessation", "armGroupLabels": ["Cessation"]}]))
    r, w = m(s)
    assert r is None and w == mapper.HOLD_HEAD_TO_HEAD


def test_v08_one_of_several_treatments_is_held():
    # NCT04531176 "participants will receive one of the following listed 4 drugs"
    s = study(protocolSection__armsInterventionsModule={
        "armGroups": [{"label": "Programme + drug", "type": "EXPERIMENTAL",
                       "description": "Participants will receive one of the following listed drugs: 1) Teststat, 2) Testlutide"},
                      {"label": "Usual care", "type": "ACTIVE_COMPARATOR"}],
        "interventions": [{"type": "DRUG", "name": "Teststat", "armGroupLabels": ["Programme + drug"]},
                          {"type": "DRUG", "name": "Testlutide", "armGroupLabels": ["Programme + drug"]},
                          {"type": "OTHER", "name": "Usual care", "armGroupLabels": ["Usual care"]}]})
    r, w = m(s)
    assert r is None and w == mapper.HOLD_CHOICE


def test_v08_a_stop_naming_another_treatment_is_held():
    # NCT00967226 "Serious adverse events with prednisolone" (the comparator) counted against propranolol
    s = study(protocolSection__statusModule__whyStopped="Serious adverse events with Testsolone, mainly growth delay.",
              protocolSection__armsInterventionsModule=arms(
                  ("Testolol", "EXPERIMENTAL"), ("Testsolone", "ACTIVE_COMPARATOR"),
                  interventions=[{"type": "DRUG", "name": "Testolol", "armGroupLabels": ["Testolol"]},
                                 {"type": "DRUG", "name": "Testsolone", "armGroupLabels": ["Testsolone"]}]))
    r, w = m(s, labels=["Safety and Side Effects"])
    assert r is None and w == mapper.HOLD_UNCLAIMED and w.detail == "Testsolone"
    # a reference, not the subject: "no improvement over aspirin" (NCT02313909) still counts
    s = study(protocolSection__statusModule__whyStopped="Halted early: no efficacy improvement over Testsolone at interim analysis.",
              protocolSection__armsInterventionsModule=arms(
                  ("Testolol", "EXPERIMENTAL"), ("Testsolone", "ACTIVE_COMPARATOR"),
                  interventions=[{"type": "DRUG", "name": "Testolol", "armGroupLabels": ["Testolol"]},
                                 {"type": "DRUG", "name": "Testsolone", "armGroupLabels": ["Testsolone"]}]))
    r, w = m(s)
    assert w is None and r["counts_against_claim"] == "yes"
    # the title names a drug the registry left out of its interventions (NCT00494338 "due to celecoxib safety issues")
    s = study(protocolSection__statusModule__whyStopped="due to testcoxib safety issues",
              protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "Testtaxel and Testcoxib in Test Condition"})
    r, w = m(s, labels=["Safety and Side Effects"])
    assert r is None and w == mapper.HOLD_UNCLAIMED


def test_v08_harm_from_the_active_control_drug_is_held():
    # NCT01342016 "Due to safety concern of active control drug" counted against tacrolimus
    s = study(protocolSection__statusModule__whyStopped="Due to safety concern of active control drug")
    r, w = m(s, labels=["Safety and Side Effects"])
    assert r is None and w == mapper.HOLD_CONTROL_ARM


def test_v08_another_study_stopping_is_outside_evidence():
    # NCT03107052 "terminated after the episodic cluster study was terminated due to a pre specified futility analyses"
    s = study(protocolSection__statusModule__whyStopped="The study was terminated after the episodic cluster study was terminated due to futility")
    r, w = m(s)
    assert w is None and r["counts_against_claim"] == "unclear" and r["stop_reasons_by"] == mapper.RULES


def test_v08_claim_measures_and_names():
    # a failure to work is not a failure of drug levels (NCT02041091 "Pharmacokinetics (PK): Maximum Concentration")
    s = study(protocolSection__outcomesModule={"primaryOutcomes": [{"measure": "Pharmacokinetics (PK): Maximum Concentration (Cmax)"}]})
    r, _ = m(s)
    assert r["claim"] == "In Test Condition, Testdrug-A shows a benefit (this trial's primary outcomes measure only drug levels in the body)."
    # an area under the curve of the body's response is about whether it works (NCT04628481, C-peptide)
    s = study(protocolSection__outcomesModule={"primaryOutcomes": [{"measure": "2-hour Area Under the Concentration-time Curve (AUC) of C-peptide"}]})
    r, _ = m(s)
    assert "meets this trial's primary outcome: 2-hour Area Under" in r["claim"]
    # a laboratory-results measure is a safety measure (NCT03107052)
    s = study(protocolSection__outcomesModule={"primaryOutcomes": [{"measure": "Participants With Potentially Clinically Significant Abnormal Laboratory Results"}]})
    r, _ = m(s)
    assert "(this trial's primary outcomes measure only safety)" in r["claim"]
    # part tags and role prefixes leave the names; procedures beside a drug are not the treatment
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "DRUG", "name": "Testdrug-A, Part A"}, {"type": "DRUG", "name": "Testdrug-A, Part B"},
        {"type": "PROCEDURE", "name": "Cystoscopy with Biopsy"}, {"type": "OTHER", "name": "CT CAP"},
        {"type": "OTHER", "name": "FACT-67 validated survey"}, {"type": "GENETIC", "name": "gene expression analysis"}]})
    r, _ = m(s)
    assert r["claim"].startswith("In Test Condition, Testdrug-A meets")
    s = study(protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "Comparator: Testdrug-A"}]})
    r, _ = m(s)
    assert r["claim"].startswith("In Test Condition, Testdrug-A meets")


def test_v08_names_that_are_groups_and_conditions_that_are_not():
    # NCT07000344 names its interventions "Cohort 1 (triple-drug group)" and "Cohort 2 (dual-drug group)"
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "DRUG", "name": "Cohort 1 (triple-drug group)"}, {"type": "DRUG", "name": "Cohort 2 (dual-drug group)"}]})
    r, w = m(s)
    assert r is None and w == "no active intervention named"
    for cond in ("Fluorodeoxyglucose F18", "Safety of Testdrug-A", "CYP3A Inhibitor", "Pharmacodynamics of Testdrug-A"):
        s = study(protocolSection__conditionsModule={"conditions": [cond]})
        r, w = m(s)
        assert r is None and w.startswith("no condition named"), cond


# ----- mapper 0.9: the fix round after the 0.8 run (each case is a 0.8 record read in the full run) -----

def test_v09_a_regimen_with_or_without_an_added_drug_names_both():
    # NCT06571708 "Gemcitabine/Cisplatin Plus Cemiplimab With or Without Fianlimab": 0.8 claimed "Gemcitabine and
    # Cisplatin (and 2 more interventions)", the added drug out of sight; both arms filed as experimental
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Group 1: Testcitabine/Testplatin/Testlimab", "EXPERIMENTAL"), ("Group 2: Testcitabine/Testplatin/Testlimab/Fianotest", "EXPERIMENTAL"),
        interventions=[{"type": "DRUG", "name": n, "armGroupLabels": ["Group 1: Testcitabine/Testplatin/Testlimab",
                                                                      "Group 2: Testcitabine/Testplatin/Testlimab/Fianotest"]}
                       for n in ("Testcitabine", "Testplatin", "Testlimab")]
        + [{"type": "DRUG", "name": "Fianotest", "armGroupLabels": ["Group 2: Testcitabine/Testplatin/Testlimab/Fianotest"]}]))
    r, w = m(s)
    assert w is None
    # mapper 0.10: up to three names when they fit
    assert r["claim"].startswith("In Test Condition, Testcitabine, Testplatin and Testlimab with or without Fianotest meets")
    assert "with or without Fianotest in Test Condition" in r["summary"]
    assert "the registry does not say which is new" in r["source"]["changes"]
    # a new drug alone and with one partner or another (NCT05006794 zamzetoclax alone, with docetaxel, with sacituzumab)
    s = study(protocolSection__designModule__designInfo={"allocation": "NON_RANDOMIZED", "interventionModel": "SEQUENTIAL"},
              protocolSection__armsInterventionsModule=arms(
        ("Part A: Testoclax", "EXPERIMENTAL"), ("Part B: Testoclax + Testaxel", "EXPERIMENTAL"), ("Part C: Testoclax + Testecan", "EXPERIMENTAL"),
        interventions=[{"type": "DRUG", "name": "Testoclax", "armGroupLabels": ["Part A: Testoclax", "Part B: Testoclax + Testaxel", "Part C: Testoclax + Testecan"]},
                       {"type": "DRUG", "name": "Testaxel", "armGroupLabels": ["Part B: Testoclax + Testaxel"]},
                       {"type": "DRUG", "name": "Testecan", "armGroupLabels": ["Part C: Testoclax + Testecan"]}]))
    r, w = m(s)
    assert w is None and "Testoclax with or without Testaxel or Testecan meets" in r["claim"]
    # a crossover gives every participant every arm: no "with or without"
    s = study(protocolSection__designModule__designInfo={"allocation": "RANDOMIZED", "interventionModel": "CROSSOVER"},
              protocolSection__armsInterventionsModule=arms(
        ("Testnib alone", "EXPERIMENTAL"), ("Testnib + Testumab", "EXPERIMENTAL"),
        interventions=[{"type": "DRUG", "name": "Testnib", "armGroupLabels": ["Testnib alone", "Testnib + Testumab"]},
                       {"type": "DRUG", "name": "Testumab", "armGroupLabels": ["Testnib + Testumab"]}]))
    r, w = m(s)
    assert w is None and "with or without" not in r["claim"] and "Testnib and Testumab meets" in r["claim"]
    # the same drug in another form is not an added treatment (NCT02058407 capsule and solution)
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Capsule", "EXPERIMENTAL"), ("Capsule + solution", "EXPERIMENTAL"),
        interventions=[{"type": "DRUG", "name": "TST2793660 capsule", "armGroupLabels": ["Capsule", "Capsule + solution"]},
                       {"type": "DRUG", "name": "TST2793660 solution", "armGroupLabels": ["Capsule + solution"]}]))
    r, w = m(s)
    assert w is None and "with or without" not in r["claim"]


def test_v09_a_name_with_a_comma_is_quoted():
    # NCT00434993 "In Respiratory Distress Syndrome, Adult, Albuterol Sulfate meets ...": where does the condition end?
    s = study(protocolSection__conditionsModule={"conditions": ["Respiratory Distress Syndrome, Adult"]},
              protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "Testlipid, 20% Emulsion"},
                                                                          {"type": "DRUG", "name": "Testropine"}]})
    r, w = m(s)
    assert w is None
    assert r["claim"].startswith('In "Respiratory Distress Syndrome, Adult", "Testlipid, 20% Emulsion" and Testropine meets')
    assert 'in "Respiratory Distress Syndrome, Adult"' in r["summary"]
    assert r["tested_on"]["description"] == "Conditions listed in the registry: Respiratory Distress Syndrome, Adult"  # as listed
    # a phase tag before a condition is left out of the sentence (NCT01898156 "Phase 2 Portion : Small Cell Lung Cancer(SCLC)")
    r, w = m(study(protocolSection__conditionsModule={"conditions": ["Phase 2 Portion : Test Cancer(TC)"]}))
    assert r["claim"].startswith("In Test Cancer(TC), Testdrug-A meets")


def test_v09_part_tags_and_group_names():
    # NCT04374136 "Part 1 Blinded - AL001 and Part 2 (OLE Treatment) - AL001"
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Part 1 Blinded - Testmab", "EXPERIMENTAL"), ("Part 1 Blinded - Placebo", "PLACEBO_COMPARATOR"),
        ("Part 2 (OLE Treatment) - Testmab", "EXPERIMENTAL"),
        interventions=[{"type": "DRUG", "name": "Part 1 Blinded - Testmab", "armGroupLabels": ["Part 1 Blinded - Testmab"]},
                       {"type": "DRUG", "name": "Part 1 Blinded - Placebo", "armGroupLabels": ["Part 1 Blinded - Placebo"]},
                       {"type": "DRUG", "name": "Part 2 (OLE Treatment) - Testmab", "armGroupLabels": ["Part 2 (OLE Treatment) - Testmab"]}]))
    r, w = m(s)
    assert w is None and r["claim"].startswith("In Test Condition, Testmab meets")
    # NCT03938337 names its interventions by cohort only; NCT01499251 by phase ("Phase 1 Dose Escalation", "Phase 1b",
    # "Ancillary Study"): no treatment is named, so the trial is skipped, never claimed for a cohort
    for names in (["Cohort 1 Not Previously Treated", "Cohort 2 Treated Previously"],
                  ["Phase 1 Dose Escalation", "Phase 1b", "Ancillary Study"]):
        s = study(protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": n} for n in names]})
        r, w = m(s, labels=["Safety and Side Effects"])
        assert r is None and w == "no active intervention named", names
    # brackets that name the treatment are its name (NCT04540848 "Group A (Exparel plus supraclavicular block)")
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "DRUG", "name": "Group A (Testarel plus supraclavicular block)"}, {"type": "DRUG", "name": "Part 1 (TST-6129)"}]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and "Testarel plus supraclavicular block and TST-6129" in r["claim"]
    # "Part A: Testumab" is a treatment with a tag, not a group
    assert not mapper._group_only("Part A: Testumab") and mapper._group_only("Phase 1b") and mapper._group_only("Cohort 2 Treated Previously")


@pytest.mark.parametrize("name", ["EPIC 26", "PSA Measurement", "Sexual History Inventory for Men", "protein expression analysis",
                                  "Mini Mental State Examination", "6 Minutes Walk Test", "Samples collection", "Echocardiography",
                                  "Leukapheresis", "Multigated Acquisition Scan", "Next Generation Sequencing", "Post test administration",
                                  "Psychological and Sociological evaluation", "Tobacco and alcohol status follow-up"])
def test_v09_procedures_and_questionnaires_beside_a_treatment(name):
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "PROCEDURE", "name": "Testmembrane Placement"}, {"type": "OTHER", "name": name}]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and name not in r["claim"] and "Testmembrane Placement" in r["claim"]


def test_v09_a_challenge_agent_is_not_the_treatment():
    # NCT02918266 "TAK-071 Scopolamine-Induced Cognitive Impairment Study" claimed "Scopolamine and TAK-071"
    s = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "TST-071 Scopolamine-Induced Cognitive Impairment Study"},
              protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "Scopolamine"},
                                                                          {"type": "DRUG", "name": "TST-071"}]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and "Scopolamine" not in r["claim"] and "TST-071 meets" in r["claim"]
    assert "Scopolamine (drug)" in r["method"]["description"]  # the registry's list stays
    # NCT01809340: minocycline is named in its own right, so "Ketamine/Minocycline-induced Symptoms Response" leaves it in
    s = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle":
              "The Effect of Testocycline on Relapse After Successful Intravenous Testamine/Testocycline-induced Symptoms Response"},
              protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "Testocycline"},
                                                                          {"type": "DRUG", "name": "Testamine"}]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and "Testocycline and Testamine meets" in r["claim"]
    # NCT00895245 "Preventing Nausea and Vomiting Caused by Cisplatin": cisplatin is the challenge
    s = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "Testitant in Preventing Nausea Caused by Testplatin"},
              protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "Testitant"},
                                                                          {"type": "DRUG", "name": "Testplatin"}]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and "Testplatin" not in r["claim"]


@pytest.mark.parametrize("description,held", [
    ("Patients will be enrolled to one of the following expansion cohorts: Cohort A, Cohort B.", False),  # NCT04577963
    ("Cohort 1 will be randomized to one of the following treatment groups: a) Teststat, b) Testlutide.", False),  # NCT02367690
    ("Participants receive Teststat; glucocorticoid taper with Testlutide at the investigator's discretion.", False),  # NCT04882072
    ("Patients receive Teststat and Testlutide or Testplatin at physician's discretion.", True),  # NCT04971187
    ("Participants will receive one of the following listed drugs: 1) Teststat, 2) Testlutide", True),  # NCT04531176
])
def test_v09_a_choice_must_be_between_treatments(description, held):
    s = study(protocolSection__armsInterventionsModule={
        "armGroups": [{"label": "Drug arm", "type": "EXPERIMENTAL", "description": description}],
        "interventions": [{"type": "DRUG", "name": n, "armGroupLabels": ["Drug arm"]} for n in ("Teststat", "Testlutide", "Testplatin")]})
    r, w = m(s, labels=["Business or Administrative"])
    assert (w == mapper.HOLD_CHOICE) == held, (description, w)


# ----- mapper 0.9.1: the read of the 0.9 run -----

def test_v091_a_procedure_an_arm_gives_on_its_own_is_what_it_tests():
    # NCT00755599 "no-stirrup vaginal examination" against "Vaginal speculum examination done with stirrups": 0.9 left the
    # first out as a study procedure and the comparison read as one treatment; it is head to head, held
    s = study(protocolSection__armsInterventionsModule=arms(
        ("No stirrups", "EXPERIMENTAL"), ("Stirrups", "EXPERIMENTAL"),
        interventions=[{"type": "PROCEDURE", "name": "no-stirrup vaginal examination", "armGroupLabels": ["No stirrups"]},
                       {"type": "PROCEDURE", "name": "Vaginal speculum examination done with stirrups", "armGroupLabels": ["Stirrups"]}]))
    r, w = m(s, labels=["Business or Administrative"])
    assert r is None and w == mapper.HOLD_HEAD_TO_HEAD
    # a procedure every arm gets beside the treatment is still left out (NCT02710422)
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Arm 1 - Testmembrane Placement", "EXPERIMENTAL"), ("Arm 2 - No Testmembrane Placement", "OTHER"),
        interventions=[{"type": "PROCEDURE", "name": "Testmembrane Placement", "armGroupLabels": ["Arm 1 - Testmembrane Placement"]},
                       {"type": "OTHER", "name": "EPIC 26", "armGroupLabels": ["Arm 1 - Testmembrane Placement", "Arm 2 - No Testmembrane Placement"]},
                       {"type": "OTHER", "name": "PSA Measurement", "armGroupLabels": ["Arm 1 - Testmembrane Placement", "Arm 2 - No Testmembrane Placement"]}]))
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and r["claim"].startswith("In Test Condition, Testmembrane Placement meets") and "EPIC" not in r["claim"]


def test_v092_a_procedure_in_an_arm_beside_the_experimental_arm_stays_out():
    # NCT00873886: "Oseltamivir (Tamiflu) and Blood Draws" in the 0.9.1 run; the blood draws are given in an arm filed as other
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Testamivir", "EXPERIMENTAL"), ("Esterase", "OTHER"),
        interventions=[{"type": "DRUG", "name": "Testamivir", "armGroupLabels": ["Testamivir"]},
                       {"type": "PROCEDURE", "name": "Blood Draws", "armGroupLabels": ["Esterase"]}]))
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and r["claim"].startswith("In Test Condition, Testamivir meets") and "Blood" not in r["claim"]
    # NCT03694548: a survey in its own arms beside a yoga programme (and the programme's part tag leaves its name)
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Part A Survey: Group 1", "OTHER"), ("Part B Testyoga Program", "EXPERIMENTAL"),
        interventions=[{"type": "BEHAVIORAL", "name": "Part A Survey", "armGroupLabels": ["Part A Survey: Group 1"]},
                       {"type": "BEHAVIORAL", "name": "Part B Testyoga Program", "armGroupLabels": ["Part B Testyoga Program"]}]))
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and r["claim"].startswith("In Test Condition, Testyoga Program meets") and "Survey" not in r["claim"]


def test_v092_an_arm_that_measures_before_and_after_another_is_not_under_test():
    # NCT03895658: "MRI" and "TMS" arms, filed as experimental, measure before and after the "ECT" arm's treatment
    s = study(protocolSection__armsInterventionsModule={"armGroups": [
        {"label": "ECT", "type": "EXPERIMENTAL", "description": "ECT treatment, within subject cross-over"},
        {"label": "MRI", "type": "EXPERIMENTAL", "description": "Structural and functional neuroimaging pre and post ECT treatment"},
        {"label": "TMS", "type": "EXPERIMENTAL", "description": "Transcranial magnetic stimulation measurements of cortical excitability pre and post ECT treatment"}],
        "interventions": [{"type": "DEVICE", "name": "Testatron System", "armGroupLabels": ["ECT"]},
                          {"type": "DEVICE", "name": "MRI", "armGroupLabels": ["MRI"]},
                          {"type": "DEVICE", "name": "Testmag stimulator and coil", "armGroupLabels": ["TMS"]}]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and r["claim"].startswith("In Test Condition, Testatron System meets"), r["claim"]
    assert "MRI" not in r["claim"] and "Testmag" not in r["claim"]


@pytest.mark.parametrize("names, claimed", [
    (["Part 1 Testumab", "Part 2 Testumab"], "Testumab meets"),                                   # NCT02093689 "Part 1 OMS302"
    (["Arm B-Testumab 3mg/kg IV"], "Testumab 3mg/kg IV meets"),                                    # NCT01984255
    (["Phase Ib - Testumab", "Phase II - Testumab"], "Testumab meets"),                            # NCT03307603
    (["Part B, Cohort 1- TS-4718, Testaxel", "Part B, Cohort 2- TS-4718, Testaxel"], '"TS-4718, Testaxel" meets'),   # NCT02651727
    (["Arm A Double-blind Phase: TMC-Test"], "TMC-Test meets"),                                    # NCT01600963
    (["Group 1 -- using Testlaser Device"], "using Testlaser Device meets"),                        # NCT03945240
    (["Stage 1-Low dose Testgene", "Stage 2-High dose Testgene"], "Testgene meets"),  # NCT03404024; 0.10: doses of one drug are one
    (["Group B Streptococcus Testvaccine"], "Group B Streptococcus Testvaccine meets"),              # a bacterium's group stays
    (["Group 1 or Testcept treated group"], "Group 1 or Testcept treated group meets"),            # two names joined stay as written
    (["Phase 2; Low Dose Testbloc", "Phase 3; Testbloc"], "Testbloc meets"),  # 0.9.3: NCT04099667; 0.10: doses of one drug are one
])
def test_v092_part_tags_without_a_colon_leave_the_names(names, claimed):
    labels = [f"Arm {k}" for k in range(len(names))]
    s = study(protocolSection__armsInterventionsModule=arms(
        *[(l, "EXPERIMENTAL") for l in labels],
        interventions=[{"type": "DRUG", "name": n, "armGroupLabels": [l]} for n, l in zip(names, labels)]))
    s["protocolSection"]["designModule"]["designInfo"]["allocation"] = "NON_RANDOMIZED"
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and r["claim"].startswith("In Test Condition, " + claimed), r["claim"]


def test_v092_a_control_behind_a_part_tag_is_a_control():
    # NCT05449665 "Phase 1 - Control", "Phase 2 - High Fibre", "Phase 3 - Low Fibre"
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Diet", "EXPERIMENTAL"),
        interventions=[{"type": "OTHER", "name": "Phase 1 - Control", "armGroupLabels": ["Diet"]},
                       {"type": "OTHER", "name": "Phase 2 - High Testfibre", "armGroupLabels": ["Diet"]}]))
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and r["claim"].startswith("In Test Condition, High Testfibre meets") and "Control" not in r["claim"]


# ----- mapper 0.10: the baseline reader audit and Web's question on NCT00366301 (1 Dec 2026) -----
def _arms(*arms):
    """arms: (label, type, [intervention names]); returns the arms and interventions modules for study()."""
    names = []
    for _, _, ns in arms:
        names += [n for n in ns if n not in names]
    ivs = [{"type": "DRUG", "name": n, "armGroupLabels": [a[0] for a in arms if n in a[2]]} for n in names]
    groups = [{"label": l, "type": t, "interventionNames": [f"Drug: {n}" for n in ns]} for l, t, ns in arms]
    return {"armsInterventionsModule": {"armGroups": groups, "interventions": ivs}}


def _with(base, **mods):
    s = study(**base)
    s["protocolSection"].update(mods.get("ps", {}))
    return s


def test_v010_the_sentence_says_what_was_measured_and_whose_reading():
    # NCT00366301: "A phase 4 trial of metformin in Type 2 Diabetes ... was terminated for what a model reads as lack of
    # efficacy" read as "metformin does not work in diabetes"; the trial measured C-reactive protein
    r, w = m(study(protocolSection__outcomesModule={"primaryOutcomes": [{"measure": "Percentage Reduction in Test Marker (TM)"}]}))
    assert w is None and ", measuring Percentage Reduction in Test Marker (TM), was terminated; an automatic classifier read" in r["summary"]
    assert "what a model reads as" not in r["summary"]
    # NCT00983437: ten of eleven primary outcomes measure safety
    outs = [{"measure": f"Number of Participants With Adverse Events {i}"} for i in range(10)] + [{"measure": "Change in Test Mood Scale"}]
    r, w = m(study(protocolSection__outcomesModule={"primaryOutcomes": outs}), labels=("Business or Administrative",))
    assert w is None and "measuring mainly safety" in r["summary"]
    # a long measure is cut at its first qualifier, never mid-word; a tag in front is left out (NCT01911325 "Phase II: ...")
    long = "Phase II: Percentage of Participants Achieving a Test Reduction in Test Volume From Baseline at Week 24 by Test Imaging"
    r, w = m(study(protocolSection__outcomesModule={"primaryOutcomes": [{"measure": long}]}))
    assert w is None and "measuring Percentage of Participants Achieving a Test Reduction in Test Volume" in r["summary"]
    assert "Phase II:" not in r["summary"] and "…" not in r["summary"]


def test_v010_a_factorial_trial_names_every_factor_and_is_held_when_it_counts():
    # NCT00366301 (LANCET): "Insulin Glargine plus placebo pill" was read as a control and insulin glargine dropped
    arms = _arms(("Glargine + Testformin", "EXPERIMENTAL", ["Testglargine", "Testformin"]),
                 ("Glargine + placebo pill", "EXPERIMENTAL", ["Testglargine", "Placebo pill"]),
                 ("Testformin + placebo injection", "EXPERIMENTAL", ["Testformin", "Placebo injection"]),
                 ("Placebo pill + placebo injection", "PLACEBO_COMPARATOR", ["Placebo pill", "Placebo injection"]))
    base = {"protocolSection__armsInterventionsModule": arms["armsInterventionsModule"],
            "protocolSection__designModule__designInfo__interventionModel": "FACTORIAL"}
    r, w = m(study(**base), labels=("Business or Administrative",))
    assert w is None and "Testglargine and Testformin (each tested on its own)" in r["claim"]
    r, w = m(study(**base))
    assert r is None and w.startswith(mapper.HOLD_FACTORIAL)


def test_v010_what_every_arm_gets_is_what_the_treatment_was_added_to():
    # NCT01911325: "Buparlisib meets ... PFS" for buparlisib added to docetaxel
    arms = _arms(("Testlisib + testaxel", "EXPERIMENTAL", ["Testlisib", "Testaxel"]),
                 ("Placebo + testaxel", "PLACEBO_COMPARATOR", ["Testlisib matching placebo", "Testaxel"]))
    r, w = m(study(protocolSection__armsInterventionsModule=arms["armsInterventionsModule"]))
    assert w is None and "Testlisib added to Testaxel meets" in r["claim"] and "added to Testaxel" in r["summary"]
    # NCT00762957: a joined name, "TAK-559 and metformin", beside a metformin arm
    arms = _arms(("Testglitazar and testformin", "EXPERIMENTAL", ["Testglitazar and testformin"]),
                 ("Testformin", "ACTIVE_COMPARATOR", ["Testformin"]))
    r, w = m(study(protocolSection__armsInterventionsModule=arms["armsInterventionsModule"]), labels=("Safety and Side Effects",))
    assert w is None and r["claim"].startswith("In Test Condition, Testglitazar added to testformin can be used safely")


def test_v010_a_placebo_of_a_drug_does_not_give_the_drug():
    # NCT00080119: the placebo arms read "Isoniazid placebo (PL) ... + TMP/SMX"; TMP/SMX, not isoniazid, is the background
    s = study()
    s["protocolSection"]["armsInterventionsModule"] = {
        "armGroups": [{"label": "A/INH", "type": "EXPERIMENTAL", "description": "Testniazid (TNZ) daily + Testprim (TPX) daily",
                       "interventionNames": ["Drug: Testniazid (TNZ)", "Drug: Testprim (TPX)"]},
                      {"label": "A/PL", "type": "PLACEBO_COMPARATOR", "description": "Testniazid placebo (PL) daily + TPX daily",
                       "interventionNames": ["Drug: Testniazid Placebo (PL)"]}],
        "interventions": [{"type": "DRUG", "name": "Testniazid (TNZ)", "armGroupLabels": ["A/INH"]},
                          {"type": "DRUG", "name": "Testprim (TPX)", "armGroupLabels": ["A/INH"]},
                          {"type": "DRUG", "name": "Testniazid Placebo (PL)", "armGroupLabels": ["A/PL"]}]}
    r, w = m(s)
    assert w is None and "Testniazid (TNZ) added to Testprim (TPX) meets" in r["claim"]


def test_v010_harm_in_a_trial_of_the_main_drug_with_or_without_another_is_held():
    # NCT05930951: "toxicity", every arm got OBT076, the title names OBT076, balstilimab was added in one arm
    arms = _arms(("Testmab only", "ACTIVE_COMPARATOR", ["TST076"]), ("Testmab then testlimab", "EXPERIMENTAL", ["TST076", "Testlimab"]))
    base = {"protocolSection__armsInterventionsModule": arms["armsInterventionsModule"],
            "protocolSection__identificationModule__briefTitle": "Study of TST076 Associated or Not in Test Condition",
            "protocolSection__statusModule__whyStopped": "toxicity"}
    r, w = m(study(**base), labels=("Safety and Side Effects",))
    assert r is None and w.startswith(mapper.HOLD_ADDON_HARM)
    # NCT01268059: "Carboplatin and Paclitaxel With or Without MEDI-575": the one added is the subject
    base["protocolSection__identificationModule__briefTitle"] = "TST076 With or Without Testlimab in Test Condition"
    r, w = m(study(**base), labels=("Safety and Side Effects",))
    assert w is None and "Testlimab added to TST076 can be used safely" in r["claim"]


def test_v010_a_comparison_of_one_treatment_is_held():
    # NCT00136591: two bortezomib schedules, "An arm closed due to lack of efficacy"
    s = study(protocolSection__armsInterventionsModule={
        "armGroups": [{"label": "A", "type": "ACTIVE_COMPARATOR", "interventionNames": ["Drug: Testomib"]},
                      {"label": "B", "type": "EXPERIMENTAL", "interventionNames": ["Drug: Testomib"]}],
        "interventions": [{"type": "DRUG", "name": "Testomib", "armGroupLabels": ["A"]},
                          {"type": "DRUG", "name": "Testomib", "armGroupLabels": ["B"]}]})
    r, w = m(s)
    assert r is None and w.startswith(mapper.HOLD_SAME)
    # NCT00343096 "Comparing 3 Routes of Delivering Lorazepam", no arms on record
    s = study(protocolSection__identificationModule__briefTitle="Comparing 3 Routes of Delivering Testazepam",
              protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "Testazepam"}]})
    r, w = m(s)
    assert r is None and w.startswith(mapper.HOLD_SAME)
    # NCT00994214: four doses of one drug, none a comparator, "does not support expected inhibition": the drug failing
    arms = _arms(("Testide 1 mg", "EXPERIMENTAL", ["Testide"]), ("Testide 2 mg", "EXPERIMENTAL", ["Testide"]))
    r, w = m(study(protocolSection__armsInterventionsModule=arms["armsInterventionsModule"]))
    assert w is None and "Testide meets" in r["claim"]


def test_v010_a_treatment_the_title_names_and_the_interventions_do_not_is_held():
    # NCT00558922 "AEG35156 With Carboplatin and Paclitaxel", only AEG35156 listed
    s = study(protocolSection__identificationModule__briefTitle="TST35156 With Testplatin and Testaxel in Test Condition",
              protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "TST35156"}]})
    r, w = m(s, labels=("Safety and Side Effects",))
    assert r is None and w.startswith(mapper.HOLD_TITLE)


@pytest.mark.parametrize("why,labels,hold", [
    # NCT03100409: the diet arm had less toxicity, a benefit
    ("The interim analysis found that subjects in the experimental group had less gastrointestinal toxicity.",
     ("Safety and Side Effects",), "HOLD_SUCCESS"),
    # NCT04610879: an internal pilot's stop/go criteria
    ("Following the internal pilot, the study did not meet prespecified stop/go criteria for continuation.", ("Negative",), "HOLD_PILOT"),
])
def test_v010_stop_reasons_read_for_their_direction(why, labels, hold):
    r, w = m(study(protocolSection__statusModule__whyStopped=why), labels=labels)
    assert r is None and w.startswith(getattr(mapper, hold))


def test_v010_the_trials_own_code_is_not_another_study():
    # NCT03285646 "enrollment and dosing in R475-PN-1612 was stopped", its own sponsor ID
    s = study(protocolSection__statusModule__whyStopped="Due to an urgent safety measure, dosing in TST-PN-1612 was stopped",
              protocolSection__identificationModule__orgStudyIdInfo={"id": "TST-PN-1612"})
    r, w = m(s, labels=("Safety and Side Effects",))
    assert (r is None and not w.startswith(mapper.HOLD_OUTSIDE)) or (r and r["stop_reasons_by"] != mapper.RULES)
    # NCT04052204 "the experimental treatments evaluated in study B9991040 may not provide additional clinical benefit"
    s = study(protocolSection__statusModule__whyStopped="Treatments evaluated in study T9991040 may not provide additional benefit",
              protocolSection__identificationModule__orgStudyIdInfo={"id": "T9991040"})
    r, w = m(s, labels=("Another Study",))
    assert r is None and w.startswith(mapper.HOLD_OWN_STUDY)
    # NCT00597649 "The 001 trial did not show benefit versus placebo": another trial, by number
    r, w = m(study(protocolSection__statusModule__whyStopped="The 001 trial did not show benefit versus placebo"))
    assert w is None and r["counts_against_claim"] == "unclear" and "resting on another study's result" in r["summary"]


def test_v010_condition_entities_keep_only_terms_that_match_a_listed_condition():
    # NCT00721110, a hysterectomy trial, indexed "Agnosia" by the registry's automatic MeSH indexing
    s = study(protocolSection__conditionsModule={"conditions": ["Abdominal Testectomy"], "keywords": ["nausea"]},
              derivedSection__conditionBrowseModule={"meshes": [{"id": "D000377", "term": "Agnosia"}, {"id": "D009325", "term": "Nausea"}]})
    r, w = m(s)
    assert w is None and [e["name"] for e in r["entities"] if e["type"] == "condition"] == ["Nausea"]


def test_v010_names_without_trailing_tags_and_dose_levels_with_their_fuller_name():
    # NCT01077518 "... infusions (Arm A)"; NCT03791398 "Dose level 1 ONC201 625mg", other name "ONC201 + Nivolumab"
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "DRUG", "name": "Testumab infusions (Arm A)"}]})
    r, w = m(s)
    assert w is None and "Testumab infusions meets" in r["claim"]
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "DRUG", "name": "Dose level 1 TST201 625mg", "otherNames": ["TST201 + Testolumab"]},
        {"type": "DRUG", "name": "Dose level 2 TST201 500mg", "otherNames": ["TST201 + Testolumab"]}]})
    r, w = m(s)
    assert w is None and "TST201 + Testolumab meets" in r["claim"]
    # a code the registry gives a drug name for (DS102 is epeleuton)
    s = study(protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "TS102", "otherNames": ["testeuton"]}]})
    r, w = m(s)
    assert w is None and "TS102 (testeuton) meets" in r["claim"]


def test_v010_a_comparator_named_in_the_arm_is_not_tested():
    # NCT01386008: "investigational enfilcon A contact lenses in one eye and comparator senofilcon A worn in the other"
    s = study(protocolSection__armsInterventionsModule={
        "armGroups": [{"label": "both", "type": "OTHER", "description": "investigational testfilcon A in one eye and comparator "
                       "senotestcon A in the other", "interventionNames": ["Device: senotestcon A lens", "Device: investigational testfilcon A"]}],
        "interventions": [{"type": "DEVICE", "name": "senotestcon A lens", "armGroupLabels": ["both"]},
                          {"type": "DEVICE", "name": "investigational testfilcon A", "armGroupLabels": ["both"]}]},
        protocolSection__designModule__designInfo__allocation="NA")
    r, w = m(s, labels=("Safety and Side Effects",))
    assert r is None and w.startswith(mapper.HOLD_HEAD_TO_HEAD)


def test_v010_supportive_care_is_tried_in_people_with_the_condition():
    r, w = m(study(protocolSection__designModule__designInfo__primaryPurpose="SUPPORTIVE_CARE"))
    assert w is None and r["claim"].startswith("In people with Test Condition,") and "supportive-care trial" in r["summary"]


def test_v010_posted_results_and_the_registry_summary_are_carried():
    s = study(hasResults=True, protocolSection__descriptionModule={"briefSummary": "This test study asks whether Testdrug-A lowers a test score."})
    s["resultsSection"] = {"outcomeMeasuresModule": {"outcomeMeasures": [{"type": "PRIMARY", "title": "Change in Test Score",
        "unitOfMeasure": "points", "groups": [{"id": "OG000", "title": "Testdrug-A"}, {"id": "OG001", "title": "Placebo"}],
        "classes": [{"categories": [{"measurements": [{"groupId": "OG000", "value": "-1.2"}, {"groupId": "OG001", "value": "-1.4"}]}]}]}]}}
    r, w = m(s)
    assert w is None and 'Posted result for the first primary outcome ("Change in Test Score", points): Testdrug-A: -1.2; Placebo: -1.4.' in r["outcome"]["description"]
    assert r["source"]["original_labels"]["briefSummary"].startswith("This test study asks")
