"""review/scope_check.py: no Alzheimer's trial is left out for its topic, and nothing else is listed as Alzheimer's
(Web, 28 Dec 2026; L-scope-1, L-scope-2)."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("scope_check", ROOT / "review" / "scope_check.py")
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)


def entry(n, title, conditions, keywords=(), status="COMPLETED", rules=""):
    return {n: {"protocolSection": {"identificationModule": {"nctId": n, "briefTitle": title},
                                    "conditionsModule": {"conditions": list(conditions), "keywords": list(keywords)},
                                    "statusModule": {"overallStatus": status}, "designModule": {"studyType": "INTERVENTIONAL"},
                                    "eligibilityModule": {"eligibilityCriteria": rules}}}}


PHOTO = entry("NCT90000001", "Learning photography and thinking in older adults", ["Aging"], ["Alzheimer's disease", "prevention"])
CARERS = entry("NCT90000002", "Phone support for family caregivers", ["Dementia"])
APP = entry("NCT90000003", "An app for low back pain", ["Low Back Pain"], ["App"], rules="Exclusion: dementia or cognitive impairment")
HEART = entry("NCT90000004", "Tafamidis in transthyretin amyloid cardiomyopathy", ["Transthyretin Amyloidosis"])


def test_the_ledger_in_the_repository_keeps_its_own_rules():
    ledger = sc.load_ledger()
    assert len(ledger) > 2500 and sc.check(ledger) == []


@pytest.mark.parametrize("reason", ["not a treatment", "measures the carer", "diagnostic test or tracer", "healthy people"])
def test_a_trial_cannot_be_left_out_for_its_topic(reason):
    # NCT03962439: photography lessons, first left out because its people were healthy
    assert "needs Web's yes" in sc.check({"NCT90000001": ("left_out", reason)})[0]


def test_calling_it_not_alzheimers_is_tested_against_the_entry():
    for e in (PHOTO, CARERS):
        n = next(iter(e))
        assert "its entry names it" in sc.check({n: ("left_out", "not_alzheimers")}, e)[0]


def test_a_trial_nobody_listed_is_found():
    assert "nowhere in the ledger" in sc.check({}, CARERS)[0]
    assert sc.check({}, CARERS, live={"NCT90000002"}) == []
    assert sc.check({}, entry("NCT90000005", "Dementia trial", ["Dementia"], status="RECRUITING")) == []


def test_nothing_else_comes_in_as_alzheimers():
    # the registry reads "App" as amyloid precursor protein; a joining rule that names dementia does not count
    for e in (APP, HEART):
        n = next(iter(e))
        assert "never names it" in sc.check({n: ("to_draft", "failure_in_its_paper")}, e)[0]
        assert sc.check({n: ("left_out", "not_alzheimers")}, e) == []


def test_a_live_trial_is_not_marked_left_out():
    assert "live record" in sc.check({"NCT90000002": ("left_out", "worked")}, live={"NCT90000002"})[0]


def test_the_issue_step_refuses_a_draft_that_is_not_about_it():
    d = {"id": "DF9X", "source": {"name": "ClinicalTrials.gov", "record_id": "NCT90000003"},
         "entities": [{"type": "condition", "name": "Alzheimer Disease"}]}
    assert sc.not_about_it([d], APP) == ["DF9X"]
    d["source"]["record_id"] = "NCT90000002"
    assert sc.not_about_it([d], CARERS) == []
    assert "scope.not_about_it(batch" in (ROOT / "review" / "issue.py").read_text()
