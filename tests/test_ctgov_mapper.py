"""Tests for mapper 1 (ClinicalTrials.gov). The studies here are TEST DATA shaped like
ClinicalTrials.gov API v2 records; the NCT numbers and names are made up and are not real trials."""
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


def m(s, labels=("Negative",)):
    return mapper.map_study(s, list(labels) if labels is not None else None, labelled_by=BY,
                            retrieved="2026-11-29", added="2026-11-29")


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
    lp.write_text("".join(json.dumps({"nct": f"NCT0000000{i}", "labels": ["Negative"], "scores": {}}) + "\n"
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
