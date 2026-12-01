"""Tests for Mapper 2 (FORRT Replication Database, FReD).

The base row is a real FReD 2026.11.2 row (effect fe01188-style fields, CC BY 4.0, FORRT Replication
Database, https://doi.org/10.5281/zenodo.24475962), trimmed to the columns the mapper reads; each test
changes one thing about it.
"""
import copy
import json

import pytest

from ctgov.nrr_import import nrr
from forrt.mapper import draft_number, map_row

BASE = {
    "effect_uid": "fe01188",
    "reported_success": "failed",
    "description": "Goal primed participants learned more than participants in the control group",
    "title_o": "Unconscious goal pursuit in the learning of a new motor skill",
    "author_o": json.dumps([{"given": "Baruch", "family": "Eitam"}, {"given": "Ran", "family": "Hassin"}, {"given": "Yaacov", "family": "Schul"}]),
    "year_o": "2008", "ref_o": "Eitam, B., Hassin, R. R., & Schul, Y. (2008). Nonconscious goal pursuit in novel environments.",
    "doi_o": "10.1111/j.1467-9280.2008.02068.x", "study_o": "1", "n_o": "41",
    "author_r": json.dumps([{"given": "A", "family": "Replicator"}, {"given": "B", "family": "Second"}, {"given": "C", "family": "Third"}]),
    "year_r": "2019", "ref_r": "Replicator, A., Second, B., & Third, C. (2019). A replication.",
    "doi_r": "10.1098/rsos.181234", "journal_r": "Royal Society Open Science", "study_r": "1", "n_r": "158",
    "es_value_r": "-0.05", "es_type_r": "d", "es_value_o": "0.67", "es_type_o": "d",
    "pval_value_r": "0.61", "pval_type_r": "e (=)", "prereg_r": "https://osf.io/abcde",
    "author_overlap_pct": "0", "discipline": "Social Psychology",
    "tags": "goal priming, implicit learning, replication",
    "reported_success_quote": "The present study failed to replicate the original result.",
    "reported_success_quote_source": "abstract",
}
REL = {"version": "2026.11.2", "doi": "10.5281/zenodo.24475962", "url": "https://doi.org/10.5281/zenodo.24475962"}


def run(**change):
    row = copy.deepcopy(BASE)
    row.update(change)
    return map_row(row, retrieved="2026-11-30", added="2026-11-30", release=REL)


def test_failed_replication_counts_against_the_claim_and_is_valid():
    rec, why = run()
    assert why is None
    assert nrr.validate(rec) == ([], [])
    assert rec["failure_type"] == "failed_replication" and rec["counts_against_claim"] == "yes"
    assert "failure_degree" not in rec
    assert rec["confidence_tier"] == "published"
    assert rec["claim"] == "Goal primed participants learned more than participants in the control group."
    assert rec["summary"].startswith("Goal primed participants learned more than participants in the control group (Eitam et al. 2008): "
                                     "this finding did not hold in a replication by Replicator et al. 2019")
    assert "as the replication's authors report (158 in the critical test; published replication)" in rec["summary"]
    assert rec["tested_on"] == {"description": "The replication's sample (Replicator et al. 2019)", "sample_size": 158,
                                "sample_unit": "in the replication's critical test"}
    assert rec["outcome"]["effect"] == {"measure": "d", "value": -0.05}
    assert rec["outcome"]["original_effect"] == {"measure": "d", "value": 0.67}
    assert rec["outcome"]["p_value"] == 0.61
    assert rec["links"] == {"tested_work": "https://doi.org/10.1111/j.1467-9280.2008.02068.x",
                            "report": "https://doi.org/10.1098/rsos.181234", "registration": "https://osf.io/abcde"}
    assert rec["method"]["preregistered"] is True
    assert "No author of the replication is an author of the original." in rec["method"]["description"]
    assert rec["source"]["record_id"] == "fe01188" and rec["source"]["licence"] == "CC-BY-4.0"
    assert rec["dates"]["result"] == "2019"
    assert rec["id"].startswith("DF9") and nrr.is_draft_id(rec["id"])


def test_mixed_is_partial_judged_by_the_source():
    rec, _ = run(reported_success="mixed")
    assert rec["counts_against_claim"] == "yes"
    assert rec["failure_degree"] == "partial" and rec["failure_degree_by"] == "source"
    assert "held only in part (a mixed result)" in rec["summary"]
    assert nrr.validate(rec) == ([], [])


@pytest.mark.parametrize("outcome", ["successful", "statistically successful but flawed", "descriptive only", "uninformative"])
def test_what_the_authors_do_not_call_a_failure_is_left_out(outcome):
    rec, why = run(reported_success=outcome)
    assert rec is None and "replication's authors report" in why


def test_a_preprint_or_a_report_is_registry_not_published():
    assert run(doi_r="10.31234/osf.io/mtsx8")[0]["confidence_tier"] == "registry"   # PsyArXiv, whatever journal_r says
    assert run(journal_r="OSF")[0]["confidence_tier"] == "registry"
    assert run(journal_r="University of Helsinki", doi_r="")[0]["confidence_tier"] == "registry"
    rec, _ = run(journal_r="", doi_r="", url_r="https://example.org/report.pdf")
    assert rec["confidence_tier"] == "registry" and rec["links"]["report"] == "https://example.org/report.pdf"
    assert "replication report listed in FReD" in rec["summary"]


def test_no_description_no_guess():
    rec, why = run(description="")
    assert rec is None and "would have to be guessed" in why


def test_a_name_becomes_the_claim_that_the_original_finding_holds():
    rec, _ = run(description="Flanker Task")
    assert rec["claim"] == ("The original finding holds: Flanker Task "
                            "(in the original paper \"Unconscious goal pursuit in the learning of a new motor skill\").")
    rec, _ = run(description="Association between ApaLI allele presence and schizophrenia")
    assert rec["claim"] == "The original finding holds: Association between ApaLI allele presence and schizophrenia."
    assert run(description="Awe leads to humility")[0]["claim"] == "Awe leads to humility."


def test_several_links_in_one_cell_keep_the_first_and_tags_stay_unique():
    rec, _ = run(prereg_r="https://osf.io/mhwbe/ https://osf.io/j4rpc/", tags="replication, Replication, a, b")
    assert rec["links"]["registration"] == "https://osf.io/mhwbe/"
    assert rec["tags"] == ["a", "b", "replication"]
    assert nrr.validate(rec) == ([], [])


def test_numbers_only_when_they_are_plain_numbers():
    rec, _ = run(es_value_r="F(1, 64) = 0.20", es_type_r="test statistic", pval_type_r="l (<)")
    assert "effect" not in rec["outcome"] and "p_value" not in rec["outcome"]


def test_long_author_quotes_are_not_copied():
    assert 'In their words (abstract): "The present study failed to replicate the original result."' in run()[0]["outcome"]["description"]
    rec, _ = run(reported_success_quote="x" * 400)
    assert "In their words" not in rec["outcome"]["description"]


@pytest.mark.parametrize("quote, source", [
    ("subjective replication success rating 0.75", "https://doi.org/10.1098/rsos.231240; Discussion"),
    ("no marked in Replicate column", "data file at https://osf.io/fgjvw"),
    ("The effect was not found.", "coding rule"),
    ("The effect was not found.", ""),
])
def test_a_coders_note_is_never_shown_as_the_authors_words(quote, source):
    rec, _ = run(reported_success_quote=quote, reported_success_quote_source=source)
    assert "In their words" not in rec["outcome"]["description"]


def test_quoted_descriptions_lose_their_quote_marks():
    rec, _ = run(description='"Critically, L-DOPA also increases the number of reactivations. "')
    assert rec["claim"] == "Critically, L-DOPA also increases the number of reactivations." and not rec["summary"].startswith('"')


def test_draft_numbers_are_stable_distinct_and_never_issued():
    assert draft_number("fe01188") == 9_100_001_188
    a, b = draft_number("score_e3G7_single-trace"), draft_number("score_e3G8_single-trace")
    assert a != b and a >= 9_150_000_000 and draft_number("score_e3G7_single-trace") == a
    with pytest.raises(ValueError):
        draft_number("x99")


# ---------------------------------------------------------------- FLoRA
from forrt.mapper import flora_number, fred_keys, map_flora_row  # noqa: E402

FL = {  # shaped like a FLoRA 2026.11.2 row (https://doi.org/10.5281/zenodo.24477135, CC BY 4.0)
    "id": "FLORA-000123", "type": "replication", "title_o": "Mental contrasting instigates goal pursuit",
    "year_o": "2012", "doi_o": "10.1016/j.jesp.2012.02.002", "url_o": "NA",
    "apa_ref_o": "Kappes, A., & Oettingen, G. (2012). Mental contrasting instigates goal pursuit. JESP.",
    "year_r": "2019", "doi_r": "10.1177/0956797619835000", "url_r": "NA",
    "apa_ref_r": "Milyavskaya, M., Smith, A., & Jones, B. (2019). A replication. Psychological Science.",
    "author_overlap_pct": "0", "outcome": "failed", "outcome_quote": "We did not find the effect.",
    "outcome_quote_source": "abstract", "outcome_computation": "NA", "outcome_robustness": "NA", "source": "manual entry",
}


def flora(fred_pairs=frozenset(), **change):
    row = dict(FL, **change)
    return map_flora_row(row, retrieved="2026-11-30", added="2026-11-30", release=REL, fred_pairs=set(fred_pairs))


def test_flora_replication_is_mapped_with_the_title_as_the_claim():
    rec, why = flora()
    assert why is None and nrr.validate(rec) == ([], [])
    assert rec["claim"] == "The central finding of the original study holds (\"Mental contrasting instigates goal pursuit\", Kappes and Oettingen 2012)."
    assert rec["summary"].startswith("\"Mental contrasting instigates goal pursuit\" (Kappes and Oettingen 2012): its central finding did not hold "
                                     "in a replication by Milyavskaya et al. 2019")
    assert rec["counts_against_claim"] == "yes" and rec["failure_type"] == "failed_replication"
    assert rec["confidence_tier"] == "published" and rec["source"]["record_id"] == "FLORA-000123"


def test_a_pair_fred_holds_is_left_to_fred():
    pair = fred_keys({"doi_o": FL["doi_o"], "doi_r": FL["doi_r"]})
    rec, why = flora(fred_pairs=pair)
    assert rec is None and "already in FReD" in why


def test_reproductions():
    rec, _ = flora(type="reproduction", outcome="NA", outcome_computation="computationally reproducible", outcome_robustness="robustness challenges")
    assert rec["failure_type"] == "failed_reproduction" and rec["counts_against_claim"] == "yes"
    assert rec["failure_degree"] == "unstable" and rec["failure_degree_by"] == "source"
    rec, _ = flora(type="reproduction", outcome="NA", outcome_computation="computational issues", outcome_robustness="not checked")
    assert rec["counts_against_claim"] == "unclear"
    rec, _ = flora(type="reproduction", outcome="NA", outcome_computation="computational issues", outcome_robustness="robust")
    assert rec["counts_against_claim"] == "no"
    assert flora(type="reproduction", outcome="NA", outcome_computation="technical failure", outcome_robustness="not checked")[0] is None
    assert flora(type="reproduction", outcome="NA", outcome_computation="computationally reproducible", outcome_robustness="robust")[0] is None


def test_flora_ids_map_to_distinct_draft_numbers():
    assert flora_number("FLORA-000123") == 9_200_000_123
    assert len({flora_number(x) for x in ("FLORA-000001", "VAL-000001", "REPL-000001", "REPRO-000001", "FRED-000001", "MAN-000001")}) == 6
    with pytest.raises(ValueError):
        flora_number("XYZ-1")


# ---------------------------------------------------------------- mapper 0.2: one attempt, one record; no two records share a sentence
from forrt.mapper import field_lookup, field_name, map_fred  # noqa: E402


def fred_rows(*changes):
    return [dict(copy.deepcopy(BASE), **c) for c in changes]


def test_the_effects_of_one_finding_in_one_study_are_one_record():
    # FReD 2026.11.2 codes three effects of one finding in one study of Röseler et al. 2021 (fe03851 to fe03853); in
    # mapper 0.1 they were three records with one sentence, and a reader counted three failed replications
    rows = fred_rows({"effect_uid": "fe03851", "es_value_r": "0.019", "es_type_r": "Cohen's f"},
                     {"effect_uid": "fe03852", "es_value_r": "0.079", "es_type_r": "Cohen's f"},
                     {"effect_uid": "fe03853", "es_value_r": "0.025", "es_type_r": "Cohen's f"})
    recs, left = map_fred(rows, retrieved="2026-11-30", added="2026-11-30", release=REL)
    assert len(recs) == 1 and left == []
    rec = recs[0]
    assert nrr.validate(rec) == ([], [])
    assert rec["source"]["record_id"] == "fe03851, fe03852, fe03853"
    assert rec["id"] == nrr.id_make(draft_number("fe03851"))
    assert "(3 effects tested)" in rec["summary"]
    assert rec["outcome"]["description"].startswith("FReD codes 3 effects of this finding in this study; "
                                                    "the replication's authors report the outcome of each as failed.")
    assert "Cohen's f 0.019, 0.079 and 0.025" in rec["outcome"]["description"]
    assert "effect" not in rec["outcome"] and "p_value" not in rec["outcome"]      # one number would stand for three
    assert rec["source"]["original_labels"]["effect_uid"] == ["fe03851", "fe03852", "fe03853"]
    assert "are one record, one attempt" in rec["source"]["changes"]


def test_a_success_in_the_same_study_is_said_not_hidden():
    rows = fred_rows({"effect_uid": "fe00001"}, {"effect_uid": "fe00002"}, {"effect_uid": "fe00003", "reported_success": "successful"})
    recs, left = map_fred(rows, retrieved="2026-11-30", added="2026-11-30", release=REL)
    assert len(recs) == 1
    assert "did not hold for 2 of the 3 effects tested" in recs[0]["summary"]
    assert "FReD codes 1 more effect of this finding in this study as successful; it is not counted on this record." in recs[0]["outcome"]["description"]
    assert recs[0]["source"]["original_labels"]["not_counted"] == [{"effect_uid": "fe00003", "reported_success": "successful"}]
    assert [r.get("effect_uid") for r, _ in left] == ["fe00003"] and "said on the record" in left[0][1]


def test_the_review_list_never_points_to_a_record_that_was_not_made():
    # All 9 FReD 2026.11.2 groups with a success beside failures give no description, so no record is made; the
    # successes were listed as "said on the record for the same finding in the same study" (14 rows, found 1 Dec 2026).
    rows = fred_rows({"effect_uid": "fe00001", "description": ""}, {"effect_uid": "fe00002", "description": "", "reported_success": "successful"})
    recs, left = map_fred(rows, retrieved="2026-11-30", added="2026-11-30", release=REL)
    assert recs == []
    why = dict((r.get("effect_uid"), w) for r, w in left)
    assert "would have to be guessed" in why["fe00001"]
    assert why["fe00002"] == "the replication's authors report it as successful"


def test_different_samples_give_a_range_not_one_number():
    rows = fred_rows({"effect_uid": "fe00001", "n_r": "133"}, {"effect_uid": "fe00002", "n_r": "140"})
    rec = map_fred(rows, retrieved="2026-11-30", added="2026-11-30", release=REL)[0][0]
    assert "sample_size" not in rec["tested_on"]
    assert rec["tested_on"]["description"].endswith("FReD gives 133 to 140 in the critical tests of its 2 effects")
    assert "133 to 140 in the critical tests" in rec["summary"]


def test_no_two_records_share_a_sentence():
    long = "Unearned luxury consumption will lead to lower brand attitude than earned luxury consumption when " + "the cues " * 25
    rows = fred_rows(
        # two original studies, one description: the original's study is named
        {"effect_uid": "fe00010", "study_o": "1"}, {"effect_uid": "fe00011", "study_o": "2"},
        # long descriptions that differ only at the end: the end is kept
        {"effect_uid": "fe00020", "description": long + "(effect of fairness)", "entry_id": "9"},
        {"effect_uid": "fe00021", "description": long + "(effect of consumption resources)", "entry_id": "9"},
        # one finding in two studies of one report: the study is named
        {"effect_uid": "fe00030", "description": "Warmth primes generosity", "study_r": "1", "entry_id": "7"},
        {"effect_uid": "fe00031", "description": "Warmth primes generosity", "study_r": "2", "entry_id": "7"})
    recs, _ = map_fred(rows, retrieved="2026-11-30", added="2026-11-30", release=REL)
    assert len(recs) == 6 and len({r["summary"] for r in recs}) == 6
    by = {r["source"]["record_id"]: r["summary"] for r in recs}
    assert "the original's study 1" in by["fe00010"] and "the original's study 2" in by["fe00011"]
    assert "(effect of fairness)" in by["fe00020"] and "(effect of consumption resources)" in by["fe00021"]
    assert "(its study 1)" in by["fe00030"] and "(its study 2)" in by["fe00031"]
    assert all(len(s) <= 300 and nrr.validate(r) == ([], []) for s, r in zip(by.values(), recs))


def test_an_excerpts_leading_dots_are_dropped():
    rec, _ = run(description=".....pharmacologically enhancing dopaminergic activity improves extinction memory")
    assert rec["claim"].startswith("Pharmacologically enhancing") and rec["summary"].startswith("Pharmacologically enhancing")


def test_field_names_have_one_spelling_and_the_source_keeps_its_own():
    assert field_name("Cognitive psychology") == field_name("Cognitive Psychology") == "Cognitive Psychology"
    assert field_name("Judgment and Decision Making") == "Judgment and Decision Making"
    assert field_name("social/cognitive psychology") == "Social/Cognitive Psychology"
    assert field_name("NA") is None
    rec, _ = run(discipline="Cognitive psychology")
    assert rec["field"] == "Cognitive Psychology" and rec["source"]["original_labels"]["discipline"] == "Cognitive psychology"


def test_flora_does_not_claim_a_sample_size_it_does_not_hold():
    rec, _ = flora()
    assert rec["tested_on"] == {"description": "The replication's own sample (FLoRA does not give its size)"}


def test_flora_field_comes_from_fred_or_openalex_and_says_so():
    fields = field_lookup([dict(BASE, doi_o=FL["doi_o"], discipline="Social Psychology")],
                          {"works": {"W1": {"id": "W1", "doi": "10.9/x", "subfield": "Experimental and Cognitive Psychology"}}})
    rec, _ = map_flora_row(dict(FL), retrieved="2026-11-30", added="2026-11-30", release=REL, fred_pairs=set(), fields=fields)
    assert rec["field"] == "Social Psychology" and "field from FReD's discipline for the same original paper" in rec["source"]["changes"]
    rec, _ = map_flora_row(dict(FL, doi_o="10.1/none", oa_work_id_o="W1"), retrieved="2026-11-30", added="2026-11-30", release=REL,
                           fred_pairs=set(), fields=fields)
    assert rec["field"] == "Experimental and Cognitive Psychology"
    assert "field from OpenAlex's classification of the original paper (W1: primary topic's subfield)" in rec["source"]["changes"]
    rec, _ = map_flora_row(dict(FL, doi_o="10.1/none"), retrieved="2026-11-30", added="2026-11-30", release=REL, fred_pairs=set(), fields=fields)
    assert "field" not in rec and "field from" not in rec["source"]["changes"]      # nothing found: no field, never a guess
    # a FReD paper with two disciplines gives none
    assert ("doi", "10.5/y") not in field_lookup([dict(BASE, doi_o="10.5/y", discipline="A"), dict(BASE, doi_o="10.5/y", discipline="B")], None)


def test_flora_reports_on_one_paper_are_told_apart(tmp_path):
    import csv
    from forrt import run as forrt_run
    (tmp_path / "fred").mkdir()
    (tmp_path / "flora").mkdir()
    with open(tmp_path / "fred" / "fred.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(BASE))
        w.writeheader()
        w.writerow(BASE)
    a = dict(FL, id="FLORA-001082", doi_r="10.31234/osf.io/eu9cj", title_r="Second Replication of Finn & Hudson Kam (2008) Experiment 1")
    b = dict(FL, id="FLORA-001083", doi_r="10.31234/osf.io/yt9n8", title_r="Second Replication of Finn & Hudson Kam (2008) Experiment 3")
    with open(tmp_path / "flora" / "flora.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(a))
        w.writeheader()
        w.writerows([a, b])
    assert forrt_run.main(["--source", str(tmp_path), "--out", str(tmp_path / "out")]) == 0
    import gzip
    recs = [json.loads(x) for x in gzip.open(tmp_path / "out" / "records.jsonl.gz", "rt")]
    fl = [r for r in recs if r["source"]["name"].startswith("FORRT Library")]
    assert len(fl) == 2 and fl[0]["summary"] != fl[1]["summary"]
    assert fl[0]["summary"].endswith(': "Second Replication of Finn & Hudson Kam (2008) Experiment 1").')
    assert fl[1]["summary"].endswith(': "Second Replication of Finn & Hudson Kam (2008) Experiment 3").')
