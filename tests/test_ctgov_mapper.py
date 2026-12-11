"""Tests for mapper 1 (ClinicalTrials.gov). The studies here are TEST DATA shaped like
ClinicalTrials.gov API v2 records; their NCT numbers and names are made up and are not real trials.
The stop-reason texts in the full-run tests are quoted from real registry entries (their NCT numbers
are in the comments), because the mapper 0.3 rules were set against them."""
import copy
import gzip
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ctgov import mapper, run  # noqa: E402
from ctgov.nrr_import import nrr  # noqa: E402

BY = "model:opentargets/clinical_trial_stop_reasons@0123456789ab"


LEAD = 'In the trial "Testdrug-A in Test Condition (TEST DATA)", '  # mapper 0.11: the claim names the trial by its own title


def named(r: dict) -> str:
    """What the claim says after the trial's title: the treatments and what they are claimed to do."""
    return r["claim"].split('", ', 1)[1]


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
    # mapper 0.11: the trial's own title and stop reason, in quotation marks, with whose reading the reason is
    assert r["summary"] == ("A phase 2/3 trial, \"Testdrug-A in Test Condition (TEST DATA)\" (412 enrolled), measuring Change in Test "
                            "Score at Week 52, was terminated; reason given: \"Futility at interim analysis (test text)\", which an "
                            "automatic classifier reads as lack of efficacy or futility "
                            "(registry entry).")
    assert r["claim"] == LEAD + "Testdrug-A meets this trial's primary outcome: Change in Test Score at Week 52."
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
    assert "which an automatic classifier reads as business or administrative reasons, not about whether it works (registry entry)." in r["summary"]


def test_several_reasons():
    r, _ = m(study(), labels=["Insufficient Enrolment", "Negative"])
    assert r["stop_reasons"] == ["Insufficient Enrolment", "Negative"] and r["counts_against_claim"] == "yes"
    r, _ = m(study(), labels=["Insufficient Enrolment", "Interim Analysis"])
    # round 4 (L-ctgov-44): an unclear record no longer adds "not showing whether it worked", which was false where the
    # other study tested the same treatment
    assert r["counts_against_claim"] == "unclear" and "not showing whether it worked" not in r["summary"]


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
    assert "was withdrawn before enrolling anyone; reason given: " in r["summary"] and "reads as business" in r["summary"]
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
    assert "which an automatic classifier reads as" in r["summary"] and r["summary"].endswith("(registry entry).")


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
    assert f("2019-03-15", "2019-03-15") is True      # submitted on the start day: on or before (A-91: "<" passed every test)
    assert f("2015-04-10", "2015-03-01") is False
    assert f("2015-01-10", "2015-03") is True
    assert f("2015-03-10", "2015-03") is None
    assert f(None, "2015-03") is None


def test_run_end_to_end(tmp_path):
    # each its own drug: four trials of one drug stopped alike would read as one decision across trials (mapper 0.13)
    studies = [study(protocolSection__identificationModule={"nctId": f"NCT0000000{i}"},
                     protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": f"Testdrug-{i}"},
                                                                                {"type": "DRUG", "name": "Placebo"}]})
               for i in range(1, 6)]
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
    # mapper 0.13 (L-ctgov-7): the comparator is named as what it was compared with, never as a treatment tested
    assert "Testdressing-B" not in r["summary"] and "Testdressing-A, compared with Testdressing-B, meets" in r["claim"]
    assert "experimental arms" in r["source"]["changes"]


def test_fix1_background_therapy_in_both_arms_is_not_the_treatment():
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Add-on", "EXPERIMENTAL"), ("Control", "PLACEBO_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testdrug-A", "armGroupLabels": ["Add-on"]},
                       {"type": "DRUG", "name": "Standard chemotherapy", "armGroupLabels": ["Add-on", "Control"]},
                       {"type": "DRUG", "name": "Placebo", "armGroupLabels": ["Control"]}]))
    r, _ = m(s)
    assert LEAD + "Testdrug-A " in r["claim"] and "chemotherapy" not in r["claim"]


def test_fix1_without_arms_controls_are_dropped_by_name():
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "OTHER", "name": "Testscore"}, {"type": "OTHER", "name": "Typical Standard of Care"}]})
    r, _ = m(s, labels=["Business or Administrative"])
    assert "Standard of Care" not in r["claim"] and LEAD + "Testscore" in r["claim"]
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
    # mapper 0.11: no condition is written into the sentence or the claim any more (the trial's title says who was tested)
    assert "healthy" not in r["summary"].lower() and "people with" not in r["claim"].lower()
    assert r["tested_on"]["description"] == "Conditions listed in the registry: Healthy"


def test_fix6_one_more_is_singular():
    s = study(protocolSection__conditionsModule={"conditions": ["Test Condition", "Second Condition", "Third Condition"]})
    r, _ = m(s)
    assert r["tested_on"]["description"] == "Conditions listed in the registry: Test Condition; Second Condition; Third Condition"
    r, _ = m(study(protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": n} for n in ("Testa", "Testb", "Testc", "Testd")]}))
    # mapper 0.13 (L-ctgov-20): the claim names every treatment where it reads in 300 characters; the count stays singular
    assert "Testa, Testb, Testc and Testd meets" in r["claim"]     # no arms in the entry: not called a combination
    assert mapper._listing(["Testa", "Testb", "Testc", "Testd"], 3, 100, "interventions").endswith("(and 1 more intervention)")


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
    assert LEAD + "Testscore" in r["claim"] and "Standard of Care" not in r["claim"]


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
    assert "Huntington's Disease" in r["tested_on"]["description"] and "&#39;" not in json.dumps(r)
    assert "escapes removed" in r["source"]["changes"]


def test_fullrun_fix8_conditions_that_are_arms_or_controls():
    arms_ = {"armGroups": [{"label": "Active tDCS", "type": "EXPERIMENTAL"}, {"label": "Sham tDCS", "type": "SHAM_COMPARATOR"}],
             "interventions": [{"type": "DEVICE", "name": "Testdevice", "armGroupLabels": ["Active tDCS"]}]}
    r, w = m(study(protocolSection__armsInterventionsModule=arms_,
                   protocolSection__conditionsModule={"conditions": ["Active tDCS", "Sham tDCS"]}))
    assert r is None and w.startswith("no condition named") and "Sham tDCS" in w.detail
    r, w = m(study(protocolSection__conditionsModule={"conditions": ["Test Condition", "Placebo", "Double-blind Design"]}))
    assert w is None and r["claim"].startswith(LEAD + "Testdrug-A meets")
    assert "not taken as conditions (left out of the tags): Placebo; Double-blind Design" in r["source"]["changes"]
    assert "Placebo" in r["tested_on"]["description"]                                            # the registry's list, as listed
    r, w = m(study(protocolSection__conditionsModule={"conditions": ["Motor Vehicle Injury"]}))
    assert w is None and "Motor Vehicle Injury" in r["tags"]                                     # "vehicle" here is not a control
    # Arms are often labelled by condition: that does not make the condition an arm (regression found in the 0.3 run).
    by_cond = {"armGroups": [{"label": "Breast Cancer", "type": "EXPERIMENTAL"}, {"label": "Placebo Comparator: Placebo", "type": "PLACEBO_COMPARATOR"}],
               "interventions": [{"type": "DRUG", "name": "Testdrug-A", "armGroupLabels": ["Breast Cancer"]},
                                 {"type": "DRUG", "name": "Placebo", "armGroupLabels": ["Placebo Comparator: Placebo"]}]}
    r, w = m(study(protocolSection__armsInterventionsModule=by_cond, protocolSection__conditionsModule={"conditions": ["Breast Cancer"]}))
    assert w is None and r["claim"].startswith(LEAD + "Testdrug-A meets") and "Breast Cancer" in r["tags"]
    r, w = m(study(protocolSection__conditionsModule={"conditions": ["Active Crohn's Disease"]}))
    assert w is None and "Active Crohn's Disease" in r["tags"]                                   # "Active" alone is not an arm
    r, w = m(study(protocolSection__conditionsModule={"conditions": ["Test Condition", "Testdrug-A"]}))
    assert w is None and r["claim"].startswith(LEAD + "Testdrug-A meets")              # the intervention is not a condition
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
    assert w is None and r["summary"].startswith("An early phase 1 trial, ")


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
    assert LEAD + "Testamab " in r["claim"] and name not in r["claim"], r["claim"]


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
    assert named(r).startswith("the combination of eicosapentaenoic acid (EPA) and Densiron [(F6H8)] meets")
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
    assert "Lymphomas Non-Hodgkin's B-Cell" in r["tested_on"]["description"]
    assert r["claim"].startswith(LEAD + "Hematopoietic stem cell transplantation meets")
    assert "&" not in r["claim"] and ". meets" not in r["claim"]


# ----- mapper 0.7 (Day 7 review of 100 mapped records and of all 2,000 counts-against trials, 1 Dec 2026) -----
# Stop-reason texts are quoted from the real registry entries named in the comments; the trials around them are test data.

SAFETY_FIRST = [{"measure": "Number of Participants With Adverse Events"}]


def test_day7_claim_follows_the_stop_reason():
    # 273 efficacy stops named a safety measure and 340 safety stops named an efficacy measure in the 0.6 run
    r, _ = m(study(protocolSection__outcomesModule__primaryOutcomes=SAFETY_FIRST))
    assert r["claim"] == LEAD + "Testdrug-A shows a benefit (this trial's primary outcomes measure only safety)."
    r, _ = m(study(protocolSection__outcomesModule__primaryOutcomes=SAFETY_FIRST + [{"measure": "Overall Response Rate"}]))
    # mapper 0.11: the count is of every other primary outcome, the safety one too (NCT03635073 said "and 4 more" of 28)
    assert r["claim"] == LEAD + "Testdrug-A meets this trial's primary outcome: Overall Response Rate (and 1 more primary outcome)."
    r, _ = m(study(protocolSection__statusModule__whyStopped="Hepatic safety signal identified."),  # NCT00762684
             labels=["Safety and Side Effects"])
    assert r["claim"] == LEAD + "Testdrug-A can be used safely as tested."
    r, _ = m(study(protocolSection__statusModule__whyStopped="Lack of benefit and safety concern"),  # NCT00549757
             labels=["Negative", "Safety and Side Effects"])
    assert r["claim"] == (LEAD + "Testdrug-A meets this trial's primary outcome: Change in Test Score at Week 52, "
                          "and can be used safely as tested.")
    r, _ = m(study(protocolSection__outcomesModule__primaryOutcomes=SAFETY_FIRST), labels=["Business or Administrative"])
    assert r["claim"] == LEAD + "Testdrug-A can be used safely as tested."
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
    assert r["stop_reasons_by"] == mapper.RULES and "an automatic classifier had read it as lack of efficacy or futility" in r["outcome"]["description"]
    assert "which DeepFind reads as futility in" in r["summary"]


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
    assert w is None and r["claim"].startswith(LEAD + "Testmab meets")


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
    # mapper 0.10.1: a drug-level study stopped for lack of efficacy cannot be where the lack of efficacy was found: held
    s = study(protocolSection__outcomesModule={"primaryOutcomes": [{"measure": "Pharmacokinetics (PK): Maximum Concentration (Cmax)"}]})
    r, w = m(s)
    assert r is None and w == mapper.HOLD_NO_DATA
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
    assert r["claim"].startswith(LEAD + "Testdrug-A meets")
    s = study(protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "Comparator: Testdrug-A"}]})
    r, _ = m(s)
    assert r["claim"].startswith(LEAD + "Testdrug-A meets")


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
    assert r["claim"].startswith(LEAD + "Testcitabine, Testplatin and Testlimab with or without Fianotest meets")
    assert r["summary"].startswith('A phase 2/3 trial, "Testdrug-A in Test Condition (TEST DATA)"')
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
    assert r["claim"].startswith(LEAD + '"Testlipid, 20% Emulsion" and Testropine meets')
    assert r["tested_on"]["description"] == "Conditions listed in the registry: Respiratory Distress Syndrome, Adult"  # as listed
    # a phase tag before a condition is left out of the sentence (NCT01898156 "Phase 2 Portion : Small Cell Lung Cancer(SCLC)")
    r, w = m(study(protocolSection__conditionsModule={"conditions": ["Phase 2 Portion : Test Cancer(TC)"]}))
    assert r["claim"].startswith(LEAD + "Testdrug-A meets")


def test_v09_part_tags_and_group_names():
    # NCT04374136 "Part 1 Blinded - AL001 and Part 2 (OLE Treatment) - AL001"
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Part 1 Blinded - Testmab", "EXPERIMENTAL"), ("Part 1 Blinded - Placebo", "PLACEBO_COMPARATOR"),
        ("Part 2 (OLE Treatment) - Testmab", "EXPERIMENTAL"),
        interventions=[{"type": "DRUG", "name": "Part 1 Blinded - Testmab", "armGroupLabels": ["Part 1 Blinded - Testmab"]},
                       {"type": "DRUG", "name": "Part 1 Blinded - Placebo", "armGroupLabels": ["Part 1 Blinded - Placebo"]},
                       {"type": "DRUG", "name": "Part 2 (OLE Treatment) - Testmab", "armGroupLabels": ["Part 2 (OLE Treatment) - Testmab"]}]))
    r, w = m(s)
    assert w is None and r["claim"].startswith(LEAD + "Testmab meets")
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
    assert w is None and "Scopolamine" not in named(r) and "TST-071 meets" in r["claim"]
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
    assert w is None and "Testplatin" not in named(r)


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
    assert w is None and r["claim"].startswith(LEAD + "Testmembrane Placement meets") and "EPIC" not in r["claim"]


def test_v092_a_procedure_in_an_arm_beside_the_experimental_arm_stays_out():
    # NCT00873886: "Oseltamivir (Tamiflu) and Blood Draws" in the 0.9.1 run; the blood draws are given in an arm filed as other
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Testamivir", "EXPERIMENTAL"), ("Esterase", "OTHER"),
        interventions=[{"type": "DRUG", "name": "Testamivir", "armGroupLabels": ["Testamivir"]},
                       {"type": "PROCEDURE", "name": "Blood Draws", "armGroupLabels": ["Esterase"]}]))
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and r["claim"].startswith(LEAD + "Testamivir meets") and "Blood" not in r["claim"]
    # NCT03694548: a survey in its own arms beside a yoga programme (and the programme's part tag leaves its name)
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Part A Survey: Group 1", "OTHER"), ("Part B Testyoga Program", "EXPERIMENTAL"),
        interventions=[{"type": "BEHAVIORAL", "name": "Part A Survey", "armGroupLabels": ["Part A Survey: Group 1"]},
                       {"type": "BEHAVIORAL", "name": "Part B Testyoga Program", "armGroupLabels": ["Part B Testyoga Program"]}]))
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and r["claim"].startswith(LEAD + "Testyoga Program meets") and "Survey" not in r["claim"]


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
    assert w is None and r["claim"].startswith(LEAD + "Testatron System meets"), r["claim"]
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
    assert w is None and r["claim"].startswith(LEAD + claimed), r["claim"]


def test_v092_a_control_behind_a_part_tag_is_a_control():
    # NCT05449665 "Phase 1 - Control", "Phase 2 - High Fibre", "Phase 3 - Low Fibre"
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Diet", "EXPERIMENTAL"),
        interventions=[{"type": "OTHER", "name": "Phase 1 - Control", "armGroupLabels": ["Diet"]},
                       {"type": "OTHER", "name": "Phase 2 - High Testfibre", "armGroupLabels": ["Diet"]}]))
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and r["claim"].startswith(LEAD + "High Testfibre meets") and "Control" not in r["claim"]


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
    assert w is None and ", measuring Percentage Reduction in Test Marker (TM), was terminated; reason given: " in r["summary"]
    assert "what a model reads as" not in r["summary"]
    # NCT00983437: ten of eleven primary outcomes measure safety
    outs = [{"measure": f"Number of Participants With Adverse Events {i}"} for i in range(10)] + [{"measure": "Change in Test Mood Scale"}]
    r, w = m(study(protocolSection__outcomesModule={"primaryOutcomes": outs}))
    assert w is None and "measuring mainly safety" in r["summary"]
    # mapper 0.11: the measure is in the sentence where the record bears on the claim; a stop that does not bear on it leaves it out
    r, w = m(study(protocolSection__outcomesModule={"primaryOutcomes": outs}), labels=("Business or Administrative",))
    assert w is None and "measuring" not in r["summary"]
    # a long measure is cut at its first qualifier, never mid-word; a tag in front is left out (NCT01911325 "Phase II: ...")
    long = "Phase II: Percentage of Participants Achieving a Test Reduction in Test Volume From Baseline at Week 24 by Test Imaging"
    r, w = m(study(protocolSection__outcomesModule={"primaryOutcomes": [{"measure": long}]}))
    assert w is None and "measuring Percentage of Participants Achieving a Test Reduction in Test Volume" in r["summary"]
    # mapper 0.13 (L-ctgov-46): the cut says it is one, so the head never reads as the whole outcome
    assert "Phase II:" not in r["summary"] and "measuring Percentage of Participants Achieving a Test Reduction in Test Volume…," in r["summary"]
    # and a stop reason cut inside a bracket gains no bracket of DeepFind's (L-ctgov-59, DF000000016879)
    assert mapper._cut_words("Unacceptable toxicity (nasopharynx necrosis and massive hemorrhage)", 50, verbatim=True) == \
        "Unacceptable toxicity (nasopharynx necrosis…"    # and never ends on "and…" (scan reason_dangling)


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
    assert w is None and "Testlisib added to Testaxel meets" in r["claim"]
    # NCT00762957: a joined name, "TAK-559 and metformin", beside a metformin arm
    arms = _arms(("Testglitazar and testformin", "EXPERIMENTAL", ["Testglitazar and testformin"]),
                 ("Testformin", "ACTIVE_COMPARATOR", ["Testformin"]))
    r, w = m(study(protocolSection__armsInterventionsModule=arms["armsInterventionsModule"]), labels=("Safety and Side Effects",))
    assert w is None and r["claim"].startswith(LEAD + "Testglitazar added to testformin can be used safely")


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
    # mapper 0.11: the trial's own title says who was tested; 0.10's "people with" read "people with Patients Undergoing ..."
    # and "people with healthy volunteers" (round-2 audit, 46 claims)
    s = study(protocolSection__designModule__designInfo__primaryPurpose="SUPPORTIVE_CARE",
              protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "Testgel for Mouth Sores in Patients Undergoing Testradiation"},
              protocolSection__conditionsModule={"conditions": ["Patients Undergoing Testradiation"]})
    r, w = m(s)
    assert w is None and r["claim"].startswith('In the trial "Testgel for Mouth Sores in Patients Undergoing Testradiation", ')
    assert "people with" not in r["claim"] and "people with" not in r["summary"]


def test_v010_posted_results_and_the_registry_summary_are_carried():
    s = study(hasResults=True, protocolSection__descriptionModule={"briefSummary": "This test study asks whether Testdrug-A lowers a test score."})
    s["resultsSection"] = {"outcomeMeasuresModule": {"outcomeMeasures": [{"type": "PRIMARY", "title": "Change in Test Score",
        "unitOfMeasure": "points", "groups": [{"id": "OG000", "title": "Testdrug-A"}, {"id": "OG001", "title": "Placebo"}],
        "classes": [{"categories": [{"measurements": [{"groupId": "OG000", "value": "-1.2"}, {"groupId": "OG001", "value": "-1.4"}]}]}]}]}}
    r, w = m(s)
    assert w is None and 'Posted result for the primary outcome the claim names ("Change in Test Score"; points): Testdrug-A: -1.2; Placebo: -1.4.' in r["outcome"]["description"]  # mapper 0.13
    assert r["source"]["original_labels"]["briefSummary"].startswith("This test study asks")


# ----- mapper 0.10.1: loop run 1, round 2 (re-audit c1 and the read of the 0.10 run) -----

def test_v0101_another_study_beside_the_trials_own_id_is_outside():
    # NCT00848107 "The TDE-DU-202 extension study was discontinued after the randomized, placebo-controlled TDE-DU-201 study
    # did not meet its primary efficacy objective." (its own is TDE-DU-202): 0.10 read only the first phrase and counted it
    ident = {"nctId": "NCT00000001", "briefTitle": "Open-Label Study of Testdrug-A (TEST DATA)", "orgStudyIdInfo": {"id": "TST-DU-202"}}
    r, w = why("The TST-DU-202 extension study was discontinued after the randomized, placebo-controlled TST-DU-201 study did not "
               "meet its primary efficacy objective.", protocolSection__identificationModule=ident)
    assert is_outside(r, w)
    # NCT03642132: a study code with no hyphen ("Phase 3 B9991010 study was stopped"; its own is B9991030)
    ident = {"nctId": "NCT00000001", "briefTitle": "Testdrug-A in Test Condition (TEST DATA)", "orgStudyIdInfo": {"id": "T9991030"}}
    r, w = why("Phase 3 T9991010 study was stopped due to futility of efficacy at interim analysis, and the sponsor decided stopping "
               "enrollment in the T9991030 study.", protocolSection__identificationModule=ident)
    assert is_outside(r, w)


def test_v0101_the_trials_own_failure_beside_another_study_still_counts():
    # NCT05327803 "EBO-301 truncated Phase 3 study (n=97) misses primary endpoint; results unable to confirm clinical efficacy
    # observed in Phase 2 study" (its own is EBO-301); NCT05978063 "In Part A of CR845-310601 ... did not demonstrate ...
    # similar to prior trials"
    ident = {"nctId": "NCT00000001", "briefTitle": "Testdrug-A in Test Condition (TEST DATA)", "orgStudyIdInfo": {"id": "TST-301"}}
    r, w = why("TST-301 truncated Phase 3 study (n=97) misses primary endpoint; results unable to confirm clinical efficacy observed "
               "in Phase 2 study.", protocolSection__identificationModule=ident)
    assert w is None and r["counts_against_claim"] == "yes"
    ident = dict(ident, orgStudyIdInfo={"id": "CR845-310601"})
    r, w = why("In Part A of CR845-310601, oral Testdrug-A did not demonstrate a meaningful clinical benefit at any dose compared to "
               "placebo. The drug was generally well tolerated with a safety profile similar to prior trials.",
               protocolSection__identificationModule=ident)
    assert w is None and r["counts_against_claim"] == "yes"


def test_v0101_factorial_trials_keep_the_head_to_head_hold():
    # NCT00147355: two antiemetic regimens compared, filed as factorial; 0.10 skipped every design hold for factorial trials
    s = study(protocolSection__designModule__designInfo={"allocation": "RANDOMIZED", "interventionModel": "FACTORIAL"},
              protocolSection__armsInterventionsModule=arms(
                  ("Regimen A", "ACTIVE_COMPARATOR"), ("Regimen B", "ACTIVE_COMPARATOR"),
                  interventions=[{"type": "DRUG", "name": "Testsetron", "armGroupLabels": ["Regimen A"]},
                                 {"type": "DRUG", "name": "Testpramide", "armGroupLabels": ["Regimen B"]}]))
    r, w = m(s, labels=["Business or Administrative"])
    assert r is None and w == mapper.HOLD_HEAD_TO_HEAD


def test_v0101_nothing_is_added_to_itself():
    # NCT00571714 "Peginterferon alpha-2a , ribavirin and betaine" added to peginterferon and ribavirin is betaine
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Triple", "EXPERIMENTAL"), ("Double", "ACTIVE_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testferon, Testvirin and Testaine", "armGroupLabels": ["Triple"]},
                       {"type": "DRUG", "name": "Testferon and Testvirin", "armGroupLabels": ["Triple", "Double"]}]))
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and ", Testaine added to Testferon and Testvirin meets" in r["claim"]
    # NCT00450333 "Dynepo (Epoetin delta) added to Dynepo": another form of the treatment is what it is compared with
    s = study(protocolSection__armsInterventionsModule=arms(
        ("New form", "EXPERIMENTAL"), ("Old form", "ACTIVE_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testpo (Epoetin test)", "armGroupLabels": ["New form"]},
                       {"type": "DRUG", "name": "Testpo", "armGroupLabels": ["New form", "Old form"]}]))
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and "added to" not in r["claim"]


def test_v0101_an_active_comparator_named_for_the_added_treatment_is_held():
    # NCT01077518 "Ofatumumab Bendamustine Combination Compared With Bendamustine Monotherapy": the registry lists ofatumumab
    # in both arms, so 0.10.1's reading would have said "bendamustine added to ofatumumab"
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Testumab and Testamustine (Arm A)", "EXPERIMENTAL"), ("Testamustine (Arm B)", "ACTIVE_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testumab", "armGroupLabels": ["Testamustine (Arm B)", "Testumab and Testamustine (Arm A)"]},
                       {"type": "DRUG", "name": "Testumab and Testamustine infusions (Arm A)", "armGroupLabels": ["Testumab and Testamustine (Arm A)"]}]))
    r, w = m(s)
    assert r is None and w == mapper.HOLD_INVERTED
    # beside a placebo arm the treatment arm filed as active comparator is the treatment (NCT00318474 MMF)
    s = study(protocolSection__armsInterventionsModule=arms(
        ("Testofetil (TMF)", "ACTIVE_COMPARATOR"), ("TMF Placebo", "PLACEBO_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testofetil (TMF)", "armGroupLabels": ["Testofetil (TMF)"]},
                       {"type": "DRUG", "name": "Testace", "armGroupLabels": ["Testofetil (TMF)", "TMF Placebo"]},
                       {"type": "DRUG", "name": "Placebo", "armGroupLabels": ["TMF Placebo"]}]))
    r, w = m(s)
    assert w is None and "Testofetil (TMF) added to Testace" in r["claim"]


def test_v0101_the_treatment_the_title_names_comes_first():
    # NCT00539838 "A Study to Evaluate Two Doses of Ocrelizumab ..." claimed "Prednisone, Methylprednisolone and Ocrelizumab"
    s = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "A Study to Evaluate Two Doses of Testizumab"},
              protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "Testisone"},
                                                                          {"type": "DRUG", "name": "Testizumab"}]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and named(r).startswith("Testizumab and Testisone meets")
    # mapper 0.11 (round-2 audit): a word the title shares with a comparison names nothing (NCT05812183 "Gastric Sleeve-Induced
    # Weight Loss" led with "Medical weight loss"); a second form of a placed treatment goes after the title's next one
    # (NCT02963051 "Copper Loading With Oral Disulfiram" hid disulfiram behind "Copper and Copper gluconate")
    s = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "Gastric Sleeve-Induced Weight Loss on Test Breath"},
              protocolSection__armsInterventionsModule={"interventions": [{"type": "PROCEDURE", "name": "Bariatric surgery"},
                                                                          {"type": "OTHER", "name": "Medical weight loss"}]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and named(r).startswith("Bariatric surgery and Medical weight loss meets")
    s = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "Testcopper Loading With Oral Testsulfiram"},
              protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": n} for n in
                                                                          ("Testcopper", "Testcopper gluconate", "Testsulfiram", "Testamine")]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and named(r).startswith("Testcopper, Testsulfiram, Testcopper gluconate and Testamine meets")   # mapper 0.13: all named


def test_v0101_dose_levels_and_forms_of_one_treatment_are_one():
    # NCT05063734 "THR-687 dose level 1, THR-687 dose level 2 and THR-687 selected dose level"; NCT02041091 two injection devices
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "DRUG", "name": f"TST-687 {x}"} for x in ("dose level 1", "dose level 2", "selected dose level")]})
    r, w = m(s, labels=["Business or Administrative"])
    # mapper 0.11 (round-2 audit): named alone, with no count (counts were wrong: an induction and its maintenance, cohorts never
    # dosed), and never a generic word (NCT00683449 "Dose (3 dose levels)"; the drug, MN-221, is the registry's other name)
    assert w is None and named(r).startswith("TST-687 meets")
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "DRUG", "name": "Testumab Auto-Injector"}, {"type": "DRUG", "name": "Testumab Prefilled Syringe"}]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and named(r).startswith("Testumab meets")
    s = study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "DRUG", "name": f"Dose Group {k}", "otherNames": ["TST-221", "testoradrine"]} for k in (1, 2, 3)]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and named(r).startswith("TST-221 (testoradrine) meets")


def test_v0101_the_setting_the_title_names_is_kept():
    # NCT01599754 "Adjuvant Axitinib Therapy of Renal Cell Cancer in High Risk Patients" read as axitinib failing in renal cancer.
    # Mapper 0.11: the title itself, quoted, in the sentence and the claim (0.10.1's setting phrases read "(children)" for
    # "Adults and Children", NCT03635073 and NCT04936113, and "(sleeve-induced)")
    s = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "Adjuvant Testinib Therapy in High Risk Patients"})
    r, w = m(s)
    assert w is None and r["claim"].startswith('In the trial "Adjuvant Testinib Therapy in High Risk Patients", Testdrug-A meets')
    assert r["summary"].startswith('A phase 2/3 trial, "Adjuvant Testinib Therapy in High Risk Patients" (412 enrolled)')
    s = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "Testdrug-A in Adults and Children With Test Condition"})
    r, w = m(s)
    assert "(children)" not in r["summary"] and '"Testdrug-A in Adults and Children With Test Condition"' in r["summary"]


def test_v0101_what_everyone_undergoes_is_the_setting_not_the_treatment():
    # NCT02528877 ruxolitinib "in Preventing Acute Graft-versus-Host Disease During ... Donor Stem Cell Transplant"
    title = "Testinib in Preventing Graft-versus-Host Disease During Donor Stem Cell Transplant"
    s = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": title},
              protocolSection__designModule__designInfo={"allocation": "NA", "interventionModel": "SINGLE_GROUP", "primaryPurpose": "SUPPORTIVE_CARE"},
              protocolSection__armsInterventionsModule={"interventions": [{"type": "PROCEDURE", "name": "Allogeneic Stem Cell Transplantation"},
                                                                          {"type": "DRUG", "name": "Testinib"}]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and ", Testinib meets" in r["claim"] and "Transplantation" not in r["claim"]
    # not what the arms compare (NCT00260208 "Receiving Either Cyclosporine ... or Tacrolimus")
    s = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "Patients Receiving Either Testsporine or Testrolimus"},
              protocolSection__designModule__designInfo={"allocation": "RANDOMIZED", "interventionModel": "PARALLEL", "primaryPurpose": "PREVENTION"},
              protocolSection__armsInterventionsModule=arms(("A", "ACTIVE_COMPARATOR"), ("B", "ACTIVE_COMPARATOR"), interventions=[
                  {"type": "DRUG", "name": "Testsporine", "armGroupLabels": ["A"]}, {"type": "DRUG", "name": "Testrolimus", "armGroupLabels": ["B"]}]))
    r, w = m(s, labels=["Business or Administrative"])
    assert r is None and w == mapper.HOLD_HEAD_TO_HEAD


@pytest.mark.parametrize("text,primaries,conds,held", [
    ("No patients were dosed before the sponsor stopped the study for lack of efficacy.", None, None, True),
    ("Lack of efficacy", [{"measure": "Maximum Plasma Concentration (Cmax)"}], None, True),                 # NCT02041091
    ("Study terminated due to unacceptable pharmacokinetic (PK) profile.", [{"measure": "Maximum Plasma Concentration (Cmax)"}], None, False),  # NCT01640249
    ("lack of evidence for clinical efficacy", [{"measure": "Number of Participants With Adverse Events"}], ["Healthy"], True),  # NCT01298505
    ("interim immunogenicity results do not justify these formulations", [{"measure": "Antibody titre at Day 21"}], ["Healthy"], False),  # NCT00562237
])
def test_v0101_a_stop_the_trial_could_not_have_given_is_held(text, primaries, conds, held):
    over = {"protocolSection__statusModule__whyStopped": text}
    if primaries:
        over["protocolSection__outcomesModule__primaryOutcomes"] = primaries
    if conds:
        over["protocolSection__conditionsModule"] = {"conditions": conds}
    r, w = m(study(**over))
    assert (w == mapper.HOLD_NO_DATA) == held, (text, w)


def test_v0101_posted_results_skip_the_baseline_row_and_say_what_they_count():
    # NCT05708586 showed the before-treatment pain scores, which read the other way; NCT01599754 showed "NA" unexplained
    s = study(hasResults=True)
    s["resultsSection"] = {"outcomeMeasuresModule": {"outcomeMeasures": [{"type": "PRIMARY", "title": "Test Pain Score", "paramType": "MEAN",
        "unitOfMeasure": "units on a scale", "groups": [{"id": "OG000", "title": "Control"}, {"id": "OG001", "title": "Testdrug-A"}],
        "denoms": [{"units": "Participants", "counts": [{"groupId": "OG000", "value": "28"}, {"groupId": "OG001", "value": "35"}]}],
        "classes": [{"title": "Pre-Intervention", "categories": [{"measurements": [{"groupId": "OG000", "value": ".5"}, {"groupId": "OG001", "value": "1.2"}]}]},
                    {"title": "Post-Intervention", "categories": [{"measurements": [{"groupId": "OG000", "value": "1.07"}, {"groupId": "OG001", "value": "NA"}]}]}]}]}}
    r, w = m(s)
    # mapper 0.13 (L-ctgov-65): the only posted primary outcome is not the one the claim names, and the record says so
    assert ('Posted result for the first primary outcome, which is not the outcome the claim names ("Test Pain Score"; mean; units on a scale; row "Post-Intervention"): '
            'Control (n=28): 1.07; Testdrug-A (n=35): not estimable (NA in the registry).') in r["outcome"]["description"]
    s["resultsSection"]["outcomeMeasuresModule"]["outcomeMeasures"][0]["denoms"][0]["counts"] = [{"groupId": "OG000", "value": "0"}, {"groupId": "OG001", "value": "0"}]
    r, w = m(s)
    assert "Results posted on ClinicalTrials.gov: yes, with no participants analysed for the first primary outcome." in r["outcome"]["description"]
    assert "Posted result" not in r["outcome"]["description"]


def test_v0101_a_sentence_drops_what_a_reader_can_spare_before_it_cuts_a_name():
    # NCT01958580 lost docetaxel and radiation with no "(and N more)"; 6,376 sentences of the 0.10 run cut a name mid-word
    names = [{"type": "DRUG", "name": n} for n in ("Testcitabine Hydrochloride", "Testaxel", "Internal Radiation Therapy",
                                                   "Testamide", "Testoxin")]
    conds = [f"Stage {x} Test Sarcoma" for x in ("IA", "IB", "IC", "IIA", "IIB", "IIIA", "IIIB", "IIIC", "IVA", "IVB", "IVC")]
    r, w = m(study(protocolSection__armsInterventionsModule={"interventions": names},
                   protocolSection__conditionsModule={"conditions": conds},
                   protocolSection__outcomesModule={"primaryOutcomes": [{"measure": "Recurrence-free Survival"}]}),
             labels=["Insufficient Enrolment"])
    # mapper 0.13 (L-ctgov-20): every treatment named, as one combination
    assert w is None and "Internal Radiation Therapy, Testamide and Testoxin meets" in r["claim"]
    assert "the combination of" not in r["claim"]                    # the entry has no arms to show it
    # mapper 0.11: the title stays whole; what is given up first is the enrolment, then the long wording of whose reading it
    # is, then the stop reason's later words (the outcome keeps them all)
    long_why = ("The sponsor decided to stop the study after a review of the programme, because recruitment had been much slower "
                "than planned in every participating country and the remaining budget could not cover the follow-up visits")
    r, w = m(study(protocolSection__statusModule__whyStopped=long_why), labels=["Insufficient Enrolment"])
    assert w is None and len(r["summary"]) <= 300 and '"Testdrug-A in Test Condition (TEST DATA)"' in r["summary"]
    assert "\u2026" in r["summary"] and long_why in r["outcome"]["description"]


@pytest.mark.parametrize("name", ["Venipuncture", "Interviews", "Symptom Diary", "Photo documentation of lesions",
                                  "28-day swabbing of the lip", "Blood drawings", "Cold pressor test"])
def test_v0101_tests_a_participant_goes_through_are_not_treatments(name):
    # NCT03745235 venipunctures, NCT04461327 interviews and diaries, NCT04539483 photo documentation and swabbing
    s = study(protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "Testdrug-A"},
                                                                          {"type": "OTHER", "name": name}]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and name not in r["claim"]


def test_v0101_an_abbreviation_with_a_name_reads_with_it():
    # re-audit c1: "OCA" never explained (obeticholic acid)
    s = study(protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "TCA", "otherNames": ["testocholic acid"]}]})
    r, w = m(s, labels=["Business or Administrative"])
    assert w is None and ", TCA (testocholic acid) meets" in r["claim"]


# ----- mapper 0.11 (round-2 reader audit, 1 Dec 2026; Web chose to build records on the registry's own words, 3 Dec) -----

def test_v011_the_sentence_quotes_the_title_and_the_stop_reason():
    r, w = m(study())
    assert w is None
    assert '"Testdrug-A in Test Condition (TEST DATA)"' in r["summary"] and 'reason given: "Futility at interim analysis (test text)"' in r["summary"]
    # inner double quotes become single, so DeepFind's own quotation marks stay readable
    r, w = why('Stopped after the "TEST-1" review found no benefit')
    assert w is None and "reason given: \"Stopped after the 'TEST-1' review found no benefit\"" in r["summary"]


def test_v011_no_response_from_a_person_is_no_failure():
    # NCT00580151 "Closed due to no response from PI to IRB" counted against clonidine as futility
    r, w = why("Closed due to no response from PI to IRB")
    assert r is None and w.startswith(mapper.HOLD_NO_FAILURE)
    r, w = why("No response to treatment in the first 10 participants")
    assert w is None and r["counts_against_claim"] == "yes"


def test_v011_harm_read_as_futility_is_read_as_harm():
    # NCT01653418 "high rate of morbidity and mortality" was shown as lack of efficacy (6 of 8 had a complete response)
    r, w = why("high rate of morbidity and mortality")
    assert w is None and r["stop_reasons"][0] == "Safety and Side Effects" and r["stop_reasons_by"] == mapper.RULES
    assert "can be used safely as tested" in r["claim"] and "which DeepFind reads as safety or side effects" in r["summary"]
    assert "an automatic classifier had read it as lack of efficacy or futility" in r["outcome"]["description"]
    # a safety label over a text that also says the treatment did not work keeps the efficacy failure ("lack of activity and
    # G3-4 toxicity")
    r, w = why("lack of activity and G3-4 toxicity", labels=["Safety and Side Effects"])
    assert w is None and set(r["stop_reasons"]) >= {"Negative", "Safety and Side Effects"}
    assert "meets this trial's primary outcome" in r["claim"] and "can be used safely as tested" in r["claim"]


def test_v011_the_trials_own_ids_and_this_study_are_not_another_study():
    # NCT00973024 "lack of efficacy in PAI2003", its own secondary ID 42160443PAI2003
    ident = {"nctId": "NCT00000001", "briefTitle": "Testdrug-A in Test Condition (TEST DATA)",
             "secondaryIdInfos": [{"id": "42160443TST2003"}]}
    r, w = why("Lack of efficacy in TST2003", protocolSection__identificationModule=ident)
    assert w is None and r["counts_against_claim"] == "yes"
    # NCT02588261: SOLAR is the trial's own acronym, given in its title
    ident = {"nctId": "NCT00000001", "briefTitle": "Testinib Versus Testchemo in Test Condition (TESTSOLAR)"}
    r, w = why("Recommendation from TESTSOLAR Study IDMC", labels=["Another Study"], protocolSection__identificationModule=ident)
    assert r is None and w.startswith(mapper.HOLD_OWN_STUDY)
    # NCT00609180 "The Omega arm of this study was stopped for futility. The EDEN arm continues ... as a separate independent study."
    r, w = why("The Testomega arm of this study was stopped for futility. The Testeden arm continues to enroll as a separate independent study.")
    assert not (r and r["counts_against_claim"] == "unclear"), r and r["summary"]


def test_v011_a_drug_code_or_a_parent_study_is_not_the_trials_own_id():
    # Found in the 0.11 move review, before commit: the own-ID rule of the round-2 fix matched too much.
    # NCT06029439: the drug's code NMRA-335140 starts its own ID NMRA-335140-501; the failure is of three other trials
    ident = {"nctId": "NCT00000001", "briefTitle": "Safety of TSTX-335140-501", "orgStudyIdInfo": {"id": "TSTX-335140-501"}}
    ints = {"interventions": [{"type": "DRUG", "name": "TSTX-335140"}]}
    r, w = why("TSTX-335140 did not achieve the primary endpoint across three randomized controlled trials. Program discontinued "
               "due to lack of efficacy.", protocolSection__identificationModule=ident, protocolSection__armsInterventionsModule=ints)
    assert not (r and r["counts_against_claim"] == "yes"), r and r["summary"]
    # NCT05038020 "safety findings in other AKST4290 studies", its own ID AKST4290-231
    ident = {"nctId": "NCT00000001", "briefTitle": "Testdrug in Test Condition", "orgStudyIdInfo": {"id": "TSTK4290-231"}}
    r, w = why("Study terminated due to safety findings in other TSTK4290 studies", labels=["Another Study"],
               protocolSection__identificationModule=ident)
    assert not (w or "").startswith(mapper.HOLD_OWN_STUDY), w
    # NCT00160563: the title brackets the predecessor's NCT number; NCT00823420: a drug class "(PDE3-I)"; NCT00853762: the
    # official title brackets the parent study's acronym, "Extension of Study 28063 (ATAMS)"
    for title, text in (("Testdrug-A Follow-up of Study A00309 (NCT00000099)", "The predecessor study A00309 (NCT00000099) showed no benefit"),
                        ("Influence of a Test Culture With a Test-3 Inhibitor (TST3-I)", "The Test Culture With a Test-3 Inhibitor (TST3-I) has been replaced"),
                        ("A Phase II Extension of Study 28063 (TSTAMS) in Test Condition", "Terminated after increased disease activity in trial 28063 TSTAMS")):
        ident = {"nctId": "NCT00000001", "briefTitle": "Testdrug-A in Test Condition", "officialTitle": title, "acronym": "TSTAMS ext"}
        r, w = why(text, labels=["Another Study"], protocolSection__identificationModule=ident)
        assert not (w or "").startswith(mapper.HOLD_OWN_STUDY), (title, w)
    # a bracketed abbreviation of the words before it is not a name
    ident = {"briefTitle": "Testdrug-A in Chronic Obstructive Pulmonary Disease (COPD)", "officialTitle": "Testdrug-A Graft Versus Host Disease (GVHD)"}
    assert mapper._title_acronyms({"identificationModule": ident}) == []
    # NCT05263999 "... Acute Graft Versus Host Disease (EQUATOR)", stopped "based on the EQUATOR study data"
    ident = {"nctId": "NCT00000001", "briefTitle": "Testdrug-A for Acute Test Disease (TESTQUATOR)"}
    r, w = why("The agency declined to grant a designation based on the TESTQUATOR study data.", labels=["Another Study"],
               protocolSection__identificationModule=ident)
    assert r is None and w.startswith(mapper.HOLD_OWN_STUDY), w


def test_v011_another_study_named_beside_this_study_is_another_study():
    # NCT03909295: "This study was terminated early because the primary endpoint of PARAGON-HF was not met" (its parent)
    r, w = why("This study was terminated early because the primary endpoint of TESTGON-HF was not met.")
    assert not (r and r["counts_against_claim"] == "yes"), r and r["summary"]


def test_v011_the_trials_own_drug_and_what_a_stop_covered_are_not_another_study():
    # NCT04931862 "Based on these data, Wave decided to stop development of WVE-004"; NCT07100938 "benefit from treatment with
    # BGB-45035": the trial's own drug
    ps = study(protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "TSTV-004"}]})["protocolSection"]
    assert mapper._outside_phrase(ps, "No clinical benefit was seen at 24 weeks. Based on these data, Testco decided to stop development of TSTV-004.") is None
    assert mapper._outside_phrase(ps, "Patients are unlikely to derive sufficient benefit from treatment with TSTV-004.") is None
    assert mapper._outside_phrase(ps, "Futility in the TSTV-004 phase 3 study") is not None
    # NCT02588261 "Following recommendation by SOLAR Study IDMC, Astellas closed enrollment in ASP8273 studies", SOLAR its acronym
    ident = {"nctId": "NCT00000001", "briefTitle": "Testinib in Test Condition", "acronym": "TESTSOLAR"}
    ints = {"interventions": [{"type": "DRUG", "name": "Testinib", "otherNames": ["TST8273"]}]}
    r, w = why("Following recommendation by TESTSOLAR Study IDMC, Testco closed enrollment in TST8273 studies", labels=["Another Study"],
               protocolSection__identificationModule=ident, protocolSection__armsInterventionsModule=ints)
    assert r is None and w.startswith(mapper.HOLD_OWN_STUDY), w


def test_v011_a_cut_keeps_the_word_it_ends_on():
    # NCT00086684 "Interim Analysis showed that study continuation was futile. No safety concerns ..." was quoted "... was…"
    t = "Interim Analysis showed that study continuation was futile. No safety concerns were raised during the trial."
    assert mapper._cut_words(t, 60) == "Interim Analysis showed that study continuation was futile\u2026"
    assert mapper._cut_reason(t, 60, "futile").endswith("futile\u2026")
    assert mapper._cut_words("Testword alpha beta gamma delta epsilon", 20) == "Testword alpha beta\u2026"


def test_v011_a_study_compared_with_is_not_what_the_stop_rests_on():
    # NCT05085366 "... after it did not meet the primary efficacy endpoint at final analysis. The safety profile was consistent
    # with prior studies, and no safety concerns were raised"
    r, w = why("The Sponsor decided to terminate the study after it did not meet the primary efficacy endpoint at final analysis. "
               "The safety profile was consistent with prior studies, and no safety concerns were raised.")
    assert w is None and r["counts_against_claim"] == "yes", (w, r and r["summary"])


def test_v011_a_cut_stop_reason_keeps_the_words_its_reading_rests_on():
    # NCT03174522: "Independent Data Monitoring Committee recommendation to…" was all the quote kept, "futility" further on
    long = ("Independent Data Monitoring Committee recommendation to stop the study after a review of the accumulated data "
            "from all participating test sites in the test countries, due to futility")
    assert mapper._cut_reason(long, 60, "futility").startswith("\u2026") and "futility" in mapper._cut_reason(long, 60, "futility")
    assert len(mapper._cut_reason(long, 60, "futility")) <= 60
    assert mapper._cut_reason(long, 60, None) == mapper._cut_words(long, 60, verbatim=True)   # mapper 0.13: a quote is verbatim
    assert mapper._cut_reason("Short reason, futility", 60, "futility") == "Short reason, futility"
    # NCT00856661 "The recruitment into DIAS4 has been stopped as the result of DIAS 3 indicates ...": the name as a word
    t = "The recruitment into TESTS4 has been stopped as the result of TESTS 3 indicates that the study is unlikely to reach its endpoint"
    assert "TESTS 3" in mapper._cut_reason(t, 60, "TESTS")
    r, w = why(long)
    assert w is None and "futility" in r["summary"], r["summary"]
    # NCT03948178 "... the REFALS study (3119002; NCT03505021). Study 3119002 showed lack of efficacy ...": not from inside a bracket
    t = ("This was an open label extension for patients completing the TESTALS study (3119002; NCT00000099). Study 3119002 "
         "showed lack of efficacy of the test drug so the sponsor decided to terminate this study")
    q = mapper._cut_reason(t, 60, "NCT00000099")
    assert q.count("(") >= q.count(")") and "NCT00000099" in q, q


def test_v011_an_outcome_is_safety_only_when_its_safety_words_come_first():
    # NCT01866709 "Change in Serum Potassium ..." and NCT00414869 "The HVPG will be evaluated ... after the Maximal Tolerated Dose"
    for meas in ("Change in Serum Potassium Levels Over 48 Hours, With Adverse Events Recorded",
                 "The HVPG will be evaluated at entry and after the Maximal Tolerated Dose (MTD) on Day 16"):
        r, w = m(study(protocolSection__outcomesModule={"primaryOutcomes": [{"measure": meas}]}))
        assert w is None and "only safety" not in r["claim"] and "only safety" not in r["summary"], meas
    r, w = m(study(protocolSection__outcomesModule={"primaryOutcomes": [{"measure": "Number of Participants With Laboratory Clinical Chemistry Abnormalities"}]}))
    assert w is None and "only safety" in r["claim"]


def test_v011_a_cut_joined_name_keeps_none_of_its_other_names():
    # NCT00759720 "TAK-559 (Glibenclamide) added to glyburide": the alias was glyburide's, from the joined intervention
    arms = _arms(("Testglitazar and testburide", "EXPERIMENTAL", ["TST-559 and testburide"]),
                 ("Testburide", "ACTIVE_COMPARATOR", ["Testburide"]))
    mod = arms["armsInterventionsModule"]
    for i in mod["interventions"]:
        if i["name"] == "TST-559 and testburide":
            i["otherNames"] = ["Testenclamide", "TST-559"]
    r, w = m(study(protocolSection__armsInterventionsModule=mod), labels=("Safety and Side Effects",))
    assert w is None and "Testenclamide" not in r["claim"] and "TST-559 added to testburide" in r["claim"]


def test_v011_an_open_label_period_of_the_same_drug_is_not_a_background():
    # NCT03715153 "bumetanide added to Open-Label BUMETANIDE weeks 26-52"
    arms = _arms(("Testanide then open-label", "EXPERIMENTAL", ["Testanide", "Open-Label TESTANIDE weeks 26-52"]),
                 ("Placebo then open-label", "PLACEBO_COMPARATOR", ["Placebo", "Open-Label TESTANIDE weeks 26-52"]))
    r, w = m(study(protocolSection__armsInterventionsModule=arms["armsInterventionsModule"]))
    assert w is None and "added to" not in r["claim"]


def test_v011_a_lab_study_and_a_generic_name_are_not_the_treatment():
    # NCT01045928 "polymorphism analysis" named as part of a toxic regimen
    r, w = m(study(protocolSection__armsInterventionsModule={"interventions": [
        {"type": "DRUG", "name": "Testalidomide"}, {"type": "GENETIC", "name": "polymorphism analysis"}]}))
    assert w is None and "polymorphism" not in r["claim"]
    # NCT00740181 names its regimen only "chemotherapy"; the title names the drugs
    s = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "Testabine, Testarabine, GCSF for Test Condition"},
              protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "chemotherapy"}]})
    r, w = m(s)
    assert w is None and named(r).startswith('the treatment the title names ("chemotherapy" in the registry) meets')


def test_v011_treatments_no_arm_gives_together_are_said_to_be_in_arms_of_their_own():
    # NCT05812183 "Bariatric surgery and Medical weight loss" read as one combined treatment
    arms = _arms(("Surgery", "EXPERIMENTAL", ["Testsurgery"]), ("Medical", "EXPERIMENTAL", ["Testdiet"]))
    r, w = m(study(protocolSection__armsInterventionsModule=arms["armsInterventionsModule"],
                   protocolSection__designModule__designInfo={"allocation": "NON_RANDOMIZED", "interventionModel": "PARALLEL"}),
             labels=["Business or Administrative"])
    assert w is None and "Testsurgery and Testdiet (each in arms of its own) meets" in r["claim"]


# ---- mapper 0.12: loop run 1, round 4 (the checker test of 3 Dec 2026, and round 3's misreads) ----

P = "protocolSection__"


def test_v012_a_result_in_several_rows_shows_every_row():
    # NCT00603408 showed "row \"Complete response\": 2" of 5; its rows are 2, 3, 0, 0, so all 5 responded (L-ctgov-42)
    s = study(**{P + "outcomesModule__primaryOutcomes": [{"measure": "Overall Response"}]})
    s["hasResults"] = True
    s["resultsSection"] = {"outcomeMeasuresModule": {"outcomeMeasures": [{
        "type": "PRIMARY", "title": "Overall Response", "paramType": "NUMBER", "unitOfMeasure": "participants",
        "groups": [{"id": "OG000", "title": "Testdrug-A + Radiation"}],
        "denoms": [{"counts": [{"groupId": "OG000", "value": "5"}]}],
        "classes": [{"title": t, "categories": [{"measurements": [{"groupId": "OG000", "value": v}]}]}
                    for t, v in (("Complete response", "2"), ("Partial response", "3"), ("Stable disease", "0"),
                                 ("Progressive disease", "0"))]}]}}
    r, _ = m(s, labels=["Insufficient Enrolment"])
    out = r["outcome"]["description"]
    assert '4 rows' in out and '"Complete response" 2' in out and '"Partial response" 3' in out
    assert '"Progressive disease" 0' in out and 'row "Complete response"' not in out


def test_v012_two_outcomes_with_one_title_are_both_counted():
    # NCT03889704: two "Jaw Opening" outcomes and a questionnaire read "Jaw Opening (and 1 more primary outcome)" (L-ctgov-43)
    s = study(**{P + "outcomesModule__primaryOutcomes": [{"measure": "Jaw Opening"}, {"measure": "Jaw Opening"},
                                                          {"measure": "Test Questionnaire Score"}]})
    r, _ = m(s)
    assert "(and 2 more primary outcomes)" in r["claim"]


def test_v012_another_study_of_the_same_drug_keeps_what_it_found_and_no_false_tail():
    # NCT05439941 an extension stopped because its parent trial "did not meet the primary endpoint", quoted to "did not meet
    # the…" with ", not on this trial's"; NCT01251354 cut before "the primary endpoint will not be reached" (L-ctgov-44)
    long = ("A Long-Term Extension Trial in Participants With Atopic Dermatitis Who Participated in Previous Phase 2 And 3 "
            "Testdrug-A Trials (TEST DATA)")
    for labels in (["Another Study"], ["Negative"]):
        r, _ = m(study(**{P + "identificationModule__briefTitle": long,
                          P + "statusModule__whyStopped": "Parent Study (NCT05121480) did not meet the primary endpoint."}),
                 labels=labels)
        assert r["counts_against_claim"] == "unclear"
        assert "did not meet the primary endpoint" in r["summary"]
        assert "not on this trial's" not in r["summary"] and "not showing whether it worked" not in r["summary"]
    r, _ = m(study(**{P + "statusModule__whyStopped": "The futility analysis of study NCT00910091 in patients with endometrial "
                      "cancer shows that the primary endpoint will not be reached."}), labels=["Another Study"])
    assert "the primary endpoint will not be reached" in r["summary"]


def test_v012_a_stop_of_one_cohort_keeps_those_words():
    # NCT00979134 "Termination of study enrolment to Part C, Cohort 3 (08 July 2013) was based on the analysis of data from
    # Study D2610C00004" was quoted from "…analysis of data from Study D2610C00004", read as the whole trial's stop (L-ctgov-44)
    why = ("Termination of study enrolment to Part C, Cohort 3 (08 July 2013) was based on the analysis of data from Study "
           "D2610C00004.\n\nData were available from 33 patients in Part C, enough to judge the cohort and to inform the "
           "programme going forward.")
    r, _ = m(study(**{P + "statusModule__whyStopped": why}), labels=["Another Study"])
    assert 'reason given: "Termination of study enrolment to Part C, Cohort 3' in r["summary"]


def test_v012_the_trial_itself_or_a_study_not_yet_run_is_not_another_study():
    # round 3 (L-ctgov-41): NCT04594681 "this Phase 1 study", NCT02372240 "Study put on full clinical hold", NCT04836117
    # "not to proceed with the larger study" were read as resting on another study
    for why in ("Dose limiting tox is observed. Study put on full clinical hold.",
                "Low feasibility; it was agreed not to proceed with the larger study.",
                "The objectives of this Phase 1 study were not met for efficacy."):
        assert mapper._outside_phrase({}, why) is None, why
    # guard: another study by name still is (NCT04476797 "after the lead study in pancreatic cancer was stopped early")
    assert mapper._outside_phrase({}, "Development halted after the lead study in pancreatic cancer was stopped for futility")
    assert mapper._outside_phrase({}, "Stopped after the larger study failed its primary endpoint")


def test_v012_harm_in_one_group_or_the_placebo_arm_is_not_counted_against_the_treatment():
    # NCT00589693 "lower cure rates and higher mortality rates in one of the treatment groups" and NCT00387348 "placebo arm
    # had more adverse events" counted against "can be used safely"; NCT01813643 "Effects ... was not obvious and showed
    # adverse reaction" lost its efficacy failure (L-ctgov-41)
    r, why = m(study(**{P + "statusModule__whyStopped": "Observed lower cure rates and higher mortality rates in one of the "
                        "treatment groups."}), labels=["Negative"])
    assert r is None and "only part of a trial" in why
    r, why = m(study(**{P + "statusModule__whyStopped": "DSMB stopped study because placebo arm had more adverse events"}),
               labels=["Safety and Side Effects"])
    assert r is None and "control arm" in why
    assert mapper.signals.efficacy_failure("Effects of testdrug was not obvious and showed adverse reaction obviously")


def test_one_drugs_trials_stopped_alike_each_count_their_own_and_a_stated_programme_stop_is_unclear(tmp_path):
    # mapper 0.13.1 (A-93): 0.13 read the ancrod trials NCT00141011 and NCT00300196 (one sponsor, both "Futility", both ended
    # 2008-12) as resting on each other, so the evidence counted nowhere; each counts its own. A stop whose own reason says
    # the programme was stopped rests on a decision beyond the trial: unclear, the claim kept (made-up data below)
    def trial(i, why):
        return study(protocolSection__identificationModule={"nctId": f"NCT0000001{i}", "briefTitle": f"Testdrug-Z study {i} (TEST DATA)",
                                                            "organization": {"fullName": "Test Sponsor (TEST DATA)"}},
                     protocolSection__armsInterventionsModule={"interventions": [{"type": "DRUG", "name": "Testdrug-Z"},
                                                                                {"type": "DRUG", "name": "Placebo"}]},
                     protocolSection__statusModule={"overallStatus": "TERMINATED", "whyStopped": why,
                                                    "studyFirstSubmitDate": "2015-01-10",
                                                    "startDateStruct": {"date": "2015-03-01", "type": "ACTUAL"},
                                                    "completionDateStruct": {"date": "2017-06", "type": "ACTUAL"}})
    studies = [trial(1, "Futility"), trial(2, "Futility"), trial(3, "Futility; the development programme was terminated")]
    sp = tmp_path / "studies.jsonl"
    sp.write_text("".join(json.dumps(s) + "\n" for s in studies))
    lp = tmp_path / "labels.jsonl"
    lp.write_text("".join(json.dumps({"nct": f"NCT0000001{i}", "labels": ["Negative"], "scores": {"Negative": 0.95}}) + "\n" for i in (1, 2, 3)))
    lp.with_suffix(".model.json").write_text(json.dumps({"model": "test/model", "revision": "0" * 40, "multi_label": False,
                                                         "threshold": 0.5, "labels": ["Negative"]}))
    out = tmp_path / "out"
    assert run.main(["--studies", str(sp), "--labels", str(lp), "--out", str(out), "--sample", "1"]) == 0
    recs = {r["source"]["record_id"]: r for r in (json.loads(l) for l in gzip.open(out / "records.jsonl.gz", "rt"))}
    assert recs["NCT00000011"]["counts_against_claim"] == "yes" and recs["NCT00000012"]["counts_against_claim"] == "yes"
    r = recs["NCT00000013"]
    assert r["counts_against_claim"] == "unclear" and r["stop_reasons"] == ["Another Study"] and r["stop_reasons_by"] == mapper.RULES
    assert "development programme was terminated" in r["outcome"]["description"] and nrr.validate(r) == ([], [])
    assert "meets this trial's primary outcome" in r["claim"]

def test_treatments_one_arm_gives_together_are_named_as_a_combination():
    # mapper 0.13 (L-ctgov-61): "X and Y meets" read either as one combined treatment or as each on its own; the arms say
    # (DF000000002717's kind). Only an arm that gives both makes it "the combination of"; separate arms keep their words.
    together = study(protocolSection__armsInterventionsModule=arms(
        ("Combo arm", "EXPERIMENTAL"), interventions=[{"type": "DRUG", "name": "Testamab", "armGroupLabels": ["Combo arm"]},
                                                      {"type": "DRUG", "name": "Testanib", "armGroupLabels": ["Combo arm"]}]))
    r, w = m(together)
    assert w is None and named(r).startswith("the combination of Testamab and Testanib meets")
    apart = study(protocolSection__armsInterventionsModule=arms(
        ("A arm", "EXPERIMENTAL"), ("B arm", "EXPERIMENTAL"), ("Placebo arm", "PLACEBO_COMPARATOR"),
        interventions=[{"type": "DRUG", "name": "Testamab", "armGroupLabels": ["A arm"]},
                       {"type": "DRUG", "name": "Testanib", "armGroupLabels": ["B arm"]},
                       {"type": "DRUG", "name": "Placebo", "armGroupLabels": ["Placebo arm"]}]))
    r, w = m(apart, labels=["Business or Administrative"])       # a comparison counting against would be held
    assert w is None and "the combination of" not in r["claim"] and "(each in arms of its own)" in r["claim"]


def test_a_safety_stop_read_as_resting_on_outside_evidence_keeps_its_safety_claim():
    # mapper 0.13 (round 5): the XL999 trials (NCT00277290 and four more, one sponsor, "cardiac toxicities") became unclear
    # and their claim turned into an efficacy claim; the claim stays the one the stop speaks to
    s = study(protocolSection__statusModule={"overallStatus": "TERMINATED", "whyStopped": "Cardiac toxicity (test text)",
                                             "completionDateStruct": {"date": "2017-06", "type": "ACTUAL"}})
    r, w = mapper.map_study(s, ["Safety and Side Effects"], labelled_by=BY, retrieved="2026-12-06", added="2026-12-06",
                            scores={"Safety and Side Effects": 0.95}, outside_evidence="another trial of the same drug (test)")
    assert w is None and r["counts_against_claim"] == "unclear" and r["stop_reasons"] == ["Another Study"]
    assert r["claim"].endswith("can be used safely as tested.")


def test_a_stop_in_one_cohort_scopes_the_claim_to_its_arm():
    # mapper 0.13 (round 5): DF000000010477 (NCT01266018) "Lack of efficacy in Cohort 2; slow enrollment in Cohort 1"
    s = study(protocolSection__statusModule={"overallStatus": "TERMINATED", "whyStopped": "Lack of efficacy in Cohort 2 (test text)"},
              protocolSection__armsInterventionsModule=arms(
                  ("Cohort 1: Test Sensitive", "EXPERIMENTAL"), ("Cohort 2: Test Refractory", "EXPERIMENTAL"),
                  interventions=[{"type": "DRUG", "name": "Testdrug-A", "armGroupLabels": ["Cohort 1: Test Sensitive",
                                                                                         "Cohort 2: Test Refractory"]}]))
    r, w = m(s)
    assert w is None and 'in its arm "Cohort 2: Test Refractory", Testdrug-A meets' in r["claim"]


def test_twins_are_told_apart_by_enrolment_and_official_title_before_their_number():
    # mapper 0.13 (round 5, L-ctgov-61): the 851B gel trials NCT00117884 and NCT00312286 shared title and claim
    s = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "Testgel for Test Condition",
                                                     "officialTitle": "A Randomized Dose Response Study of Testgel (TEST DATA)"})
    r, w = mapper.map_study(s, ["Negative"], labelled_by=BY, retrieved="2026-12-06", added="2026-12-06",
                            scores={"Negative": 0.95}, name_entry=True)
    assert w is None and "(412 enrolled)" in r["summary"] and "registry entry NCT" not in r["summary"]
    assert r["claim"].startswith('In the trial "A Randomized Dose Response Study of Testgel (TEST DATA)", ')
    r, w = mapper.map_study(s, ["Negative"], labelled_by=BY, retrieved="2026-12-06", added="2026-12-06",
                            scores={"Negative": 0.95}, name_entry="number")
    assert "(registry entry NCT00000001)." in r["summary"] and '(registry entry NCT00000001), ' in r["claim"]


def test_a_safety_claim_without_a_posted_safety_outcome_shows_the_adverse_event_table():
    # mapper 0.13 (L-ctgov-19): DF000000010380 (NCT01179737) showed nothing of its posted results
    s = study(hasResults=True, protocolSection__statusModule={"overallStatus": "TERMINATED", "whyStopped": "Serious adverse event (test text)"})
    s["resultsSection"] = {"adverseEventsModule": {"eventGroups": [
        {"title": "Testdrug-A", "seriousNumAffected": 3, "seriousNumAtRisk": 10},
        {"title": "Placebo", "seriousNumAffected": 1, "seriousNumAtRisk": 9}]}}
    r, w = m(s, labels=["Safety and Side Effects"])
    assert w is None and "Posted result for serious adverse events" in r["outcome"]["description"]
    assert "Testdrug-A: 3 of 10; Placebo: 1 of 9." in r["outcome"]["description"]


def test_poor_tolerability_is_harm():
    # mapper 0.13 (L-ctgov-55): DF000000022408 "Poor tolerability of medication and no preliminary efficacy"
    s = study(protocolSection__statusModule={"overallStatus": "TERMINATED", "whyStopped": "Poor tolerability and no preliminary efficacy (test)"})
    r, w = m(s)
    assert w is None and "Safety and Side Effects" in r["stop_reasons"] and "Negative" in r["stop_reasons"]


def test_a_change_from_baseline_row_is_a_result():
    # mapper 0.13: DF000000021923 (NCT04537299) rows "Baseline to Day 2" were skipped as baseline, so nothing was shown
    assert not mapper.BASELINE_ROW.search("Baseline to Day 2") and not mapper.BASELINE_ROW.search("Change from baseline")
    assert mapper.BASELINE_ROW.search("Baseline") and mapper.BASELINE_ROW.search("Pre-treatment")


def test_v0131_the_reader_audit_a93_cases():
    # A-93 (6 Dec 2026): compared-with for an add-on (NCT01104298 "Doxorubicin vs. Trabectedin Plus Doxorubicin";
    # NCT00525408 arm "Docetaxel+Mw") and for a physician's choice of two comparators (NCT04778397)
    addon = study(protocolSection__identificationModule={"nctId": "NCT00000001", "briefTitle": "Testoxin vs. Testamab Plus Testoxin"},
                  protocolSection__designModule={"phases": ["PHASE3"], "designInfo": {"allocation": "RANDOMIZED"}},
                  protocolSection__armsInterventionsModule=arms(("Arm A", "ACTIVE_COMPARATOR"), ("Arm B", "EXPERIMENTAL"),
                      interventions=[{"type": "DRUG", "name": "Testoxin", "armGroupLabels": ["Arm A"]},
                                     {"type": "DRUG", "name": "Testamab", "armGroupLabels": ["Arm B"]}]))
    r, w = m(addon)
    assert w is not None or ", compared with" not in r["claim"]
    choice = study(protocolSection__designModule={"phases": ["PHASE3"], "designInfo": {"allocation": "RANDOMIZED"}},
                   protocolSection__armsInterventionsModule=arms(("Test arm", "EXPERIMENTAL"), ("Control A", "ACTIVE_COMPARATOR"),
                       ("Control B", "ACTIVE_COMPARATOR"),
                       interventions=[{"type": "DRUG", "name": "Testamab", "armGroupLabels": ["Test arm"]},
                                      {"type": "DRUG", "name": "Testoclax", "armGroupLabels": ["Control A"]},
                                      {"type": "DRUG", "name": "Testarabine", "armGroupLabels": ["Control B"]}]))
    r, w = m(choice)
    assert w is not None or ", compared with" not in r["claim"]
    # "the combination of" never for one or another (NCT01009346 "cisplatin/ carboplatin")
    alt = study(protocolSection__armsInterventionsModule=arms(("Test arm", "EXPERIMENTAL"),
                    interventions=[{"type": "DRUG", "name": n, "armGroupLabels": ["Test arm"]} for n in ("Testamab", "Testplatin", "Testcarbo")]))
    alt["protocolSection"]["armsInterventionsModule"]["armGroups"][0]["description"] = "Testamab with Testplatin/ Testcarbo"
    r, w = m(alt)
    assert w is None and "the combination of" not in r["claim"]
    # dropouts and dose cuts are tolerability; blood levels of the drug are drug levels (NCT04801641, NCT02630251, NCT01359579)
    assert mapper._is_safety("Number of Dropouts Per Treatment Arm") and mapper._is_safety("Number of Participants With Dose Delays and Reduction")
    assert mapper._is_pk("Measure of blood and urine levels of varespladib in subjects with renal impairment")
    assert not mapper._is_pk("Change in blood levels of glucose")
    # the quote keeps whose finding it is (NCT04248465 "The IDMC recommended the study be discontinued … lack of efficacy")
    why = ("The IDMC recommended stopping for lack of efficacy with Testdrug-A in this test population, after a planned "
           "review of every test site's data and no new safety findings in any of the groups treated so far (test text)")
    s = study(protocolSection__statusModule={"overallStatus": "TERMINATED", "whyStopped": why})
    s["protocolSection"]["identificationModule"]["briefTitle"] = ("A Very Long Test Title About Testdrug-A In Adults With A Long "
                                                                 "Named Test Condition Of Several Words (TEST DATA)")
    r, w = m(s)
    q = re.search(r'reason given: "([^"]*)"', r["summary"]).group(1)
    assert w is None and ("IDMC" in q or "\u2026" not in q), q


def test_v0133_no_full_stop_after_a_quoted_reason_that_ends_in_one():
    # the sweep of 10 Dec 2026: 61 issued records read 'Reason given in the registry: "....". ' (DF000000022020,
    # DF000000004463); test text, not a registry entry
    r, _ = m(study(protocolSection__statusModule__whyStopped="Futility at interim analysis (test text)."))
    assert 'Reason given in the registry: "Futility at interim analysis (test text)." Results posted' in r["outcome"]["description"]
    r, _ = m(study())
    assert 'Reason given in the registry: "Futility at interim analysis (test text)". Results posted' in r["outcome"]["description"]
    r, _ = m(study(protocolSection__statusModule__whyStopped="Was it futile (test text)?"))
    assert '"Was it futile (test text)?" Results' in r["outcome"]["description"]


def test_v0134_the_fetch_keeps_the_detailed_description():
    # A-114: a stop reason may send the reader to the Detailed Description; the run must hold it for the mapper to read
    from ctgov import fetch
    assert "protocolSection.descriptionModule.detailedDescription" in fetch.FIELDS.split(",")
