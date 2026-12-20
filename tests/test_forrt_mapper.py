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
    assert "as the FReD replication database codes it (158 participants; published replication)" in rec["summary"]
    assert rec["tested_on"] == {"description": "The replication's sample (Replicator et al. 2019)", "sample_size": 158,
                                "sample_unit": "participants in the replication's test of this effect"}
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
    # FORRT 0.6 (reader audit): held in part is not "did not hold" (FLORA-000018 replicated four of five findings)
    assert rec["counts_against_claim"] == "unclear"
    assert rec["failure_degree"] == "partial" and rec["failure_degree_by"] == "source"
    assert "had a mixed result in a replication" in rec["summary"] and "held only in part" not in rec["summary"]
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
    assert "report not peer reviewed" in rec["summary"]


def test_no_description_no_guess():
    rec, why = run(description="")
    assert rec is None and "would have to be guessed" in why


def test_a_name_becomes_the_claim_that_the_original_finding_holds():
    rec, _ = run(description="Flanker Task", reported_success="mixed")
    # mapper 0.4 (Day 7 review): "The original finding holds: Stroop Task" read as if the label were the finding
    assert rec["claim"] == ("The original finding FReD labels \"Flanker Task\" holds "
                            "(original paper: \"Unconscious goal pursuit in the learning of a new motor skill\").")
    # FORRT mapper 0.8 (round-3 audit, fe03198): the first line names the label as FReD's, not as the finding
    assert rec["summary"].startswith("The finding FReD labels \"Flanker Task\" (")
    rec, _ = run(description="Association between ApaLI allele presence and schizophrenia", reported_success="mixed")
    assert rec["claim"] == "The original finding FReD labels \"Association between ApaLI allele presence and schizophrenia\" holds."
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
    assert 'The replication\'s authors write (abstract): "The present study failed to replicate the original result."' in run()[0]["outcome"]["description"]
    rec, _ = run(reported_success_quote="x" * 400)
    assert "x" * 300 not in rec["outcome"]["description"]
    # FORRT mapper 0.7: a long quote is cut at a word to at most 300 characters, never copied whole
    rec, _ = run(reported_success_quote="We did not replicate the effect. " * 20)
    d = rec["outcome"]["description"]
    assert "We did not replicate the effect." in d and "\u2026" in d and len(d.split('write (abstract): "', 1)[1]) <= 302


@pytest.mark.parametrize("quote, source", [
    ("subjective replication success rating 0.75", "https://doi.org/10.1098/rsos.231240; Discussion"),
    ("no marked in Replicate column", "data file at https://osf.io/fgjvw"),
    ("The effect was not found.", "coding rule"),
    ("The effect was not found.", ""),
])
def test_a_coders_note_is_never_shown_as_the_authors_words(quote, source):
    rec, _ = run(reported_success_quote=quote, reported_success_quote_source=source)
    assert "authors write" not in rec["outcome"]["description"]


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
    assert rec["claim"] == ("The original study's finding that the replication retested holds (\"Mental contrasting instigates goal pursuit\", "
                            "Kappes and Oettingen 2012).")
    # FORRT mapper 0.7: the replication's own words say what it found; FLoRA's code is named as FLoRA's
    assert rec["summary"] == ("\"Mental contrasting instigates goal pursuit\" (Kappes and Oettingen 2012): a replication by Milyavskaya "
                              "et al. 2019 reports \"We did not find the effect\", which the FLoRA replication database codes as failed "
                              "(published replication).")
    assert rec["counts_against_claim"] == "yes" and rec["failure_type"] == "failed_replication"
    assert rec["confidence_tier"] == "published" and rec["source"]["record_id"] == "FLORA-000123"


def test_a_pair_fred_holds_is_left_to_fred():
    pair = fred_keys({"doi_o": FL["doi_o"], "doi_r": FL["doi_r"]})
    rec, why = flora(fred_pairs=pair)
    assert rec is None and "already in FReD" in why


def test_reproductions():
    rec, _ = flora(type="reproduction", outcome="NA", outcome_computation="computationally reproducible", outcome_robustness="robustness challenges")
    # FORRT mapper 0.8 (L-forrt-19): "robustness challenges" is unclear, as a mixed result is
    assert rec["failure_type"] == "failed_reproduction" and rec["counts_against_claim"] == "unclear"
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
    assert rec["outcome"]["description"].startswith("The FReD replication database codes 3 effects of this finding in this study, "
                                                    "each as failed.")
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


def test_a_quote_that_ends_the_description_stays_and_brackets_are_closed():
    # FReD fe01884: 'Main Effect of Verb Type at Word 15 i.e. "in"' lost its closing quote in mapper 0.2.
    rec, _ = run(description='Main Effect of Verb Type at Word 15 i.e. "in"', reported_success="mixed")
    assert rec["claim"].count('"') % 2 == 0 and 'i.e. "in"' in rec["claim"] and 'i.e. "in"' in rec["summary"]
    # FReD fe04220 leaves its own bracket open; what DeepFind writes after it must not read as inside it.
    rec, _ = run(description="cleanliness priming effect (scrambled\u2026", reported_success="mixed")
    for s in (rec["claim"], rec["summary"]):
        assert s.count("(") == s.count(")"), s
    assert "(scrambled\u2026)" in rec["summary"] and "a bracket FReD's description leaves open is closed" in rec["source"]["changes"]
    # A cut inside a bracket closes it (fe04764: "(rather than\u2026 (Tel\u00f3 et al. 2022)").
    long = "A significant three-way interaction was driven by the treatment preference ratings given to Tagalog speakers (rather than English speakers) in low-performance scenarios, where Tagalog speakers received higher ratings in low- versus high-prestige jobs"
    rec, _ = run(description=long)
    assert rec["summary"].count("(") == rec["summary"].count(")") and len(rec["summary"]) <= 300
    # A lone quote mark at the end of FReD's description is FReD's (fe05184: '... with an excellent model fit."').
    rec, _ = run(description='Judgments of trustworthiness are strongly predicted by interactions, with an excellent model fit."')
    assert '"' not in rec["claim"] and '"' not in rec["summary"]
    # Leaving out the middle never leaves a bracket closed that was not opened (fe02749: "brand … salient) (Lee et al.").
    from forrt.mapper import cut_middle
    s = ("Unearned luxury consumption will lead to lower brand attitude than earned luxury consumption when the cues "
         "are many (effect in the earned conditions when fairness was salient)")
    c = cut_middle(s, 110)
    assert c.count("(") == c.count(")") and c.endswith("fairness was salient)") and len(c) <= 110


@pytest.mark.parametrize("label, said", [
    ("2", "its study 2"), ("1 (Effect 1)", "its study 1, Effect 1"), ("Study 1 Survey 2", "its Study 1 Survey 2"),
    ("Experiment 1", "its Experiment 1"), ("4.6 (as labeled in Many Labs 3 supplement).", "its study 4.6, as labeled in Many Labs 3 supplement"),
    ("birch2007_1", "its study, FReD's label \"birch2007_1\""), ("combined", "its study, FReD's label \"combined\""),
])
def test_fred_study_labels_read_as_words(label, said):
    from forrt.mapper import study_phrase
    assert study_phrase(label, "its") == said
    rec, _ = run(study_r=label)
    assert "study study" not in rec["method"]["description"].lower() and ".)" not in rec["method"]["description"]


@pytest.mark.parametrize("desc, claim", [
    ("The replication tested whether money priming increases system justification. It did not replicate: d = -0.02, p = .43.",
     "Money priming increases system justification."),
    ("Replicated the effect of clipboard weight on perceived importance. No significant differences were observed (p = .54).",
     "The original finding FReD labels \"the effect of clipboard weight on perceived importance\" holds."),
    ("Original study proposed that visual working memory supports mental rotation; replication confirms object-based rather than spatial memory is implicated.",
     "Visual working memory supports mental rotation."),
])
def test_a_description_of_the_replication_is_not_used_as_the_claim(desc, claim):
    # FReD fe00691, fe02366, fe02206: the description says what the replication found; as a claim it read as a result.
    rec, _ = run(description=desc)
    assert rec["claim"] == claim
    assert "did not replicate" not in rec["summary"] and "No significant" not in rec["summary"] and "confirms" not in rec["summary"]
    assert f'FReD describes this replication: "{desc}"' in rec["outcome"]["description"]
    assert "the description is of the replication" in rec["source"]["changes"]
    assert run(description="The replication found nothing at all")[1].startswith("FReD's description is of the replication")


@pytest.mark.parametrize("desc, statement", [
    ("impact of code variants on code perceived readability", False),                 # fe00502: "perceived" is no verb
    ("effects of presentation rate [...] on total number of [...] correctly recalled times", False),   # fe02874: "rate"
    ("effects of recall delay [...] percentage of items that were correctly recalled", False),         # fe02879
    ("The effect of product units displayed on the package on perceived product quantity", False),      # fe02933
    ("The impact of God salience on AI acceptance is mediated by feelings of smallness.", True),         # fe02415
    ("The influence of congruency on task performance depends on alignment", True),                     # fe05381
])
def test_a_name_for_an_effect_is_not_read_as_a_statement(desc, statement):
    rec, _ = run(description=desc, reported_success="mixed")     # FORRT mapper 0.8: a failed label alone is held
    assert rec["claim"].startswith("The original finding FReD labels") is not statement, rec["claim"]


def test_different_samples_give_a_range_not_one_number():
    rows = fred_rows({"effect_uid": "fe00001", "n_r": "133"}, {"effect_uid": "fe00002", "n_r": "140"})
    rec = map_fred(rows, retrieved="2026-11-30", added="2026-11-30", release=REL)[0][0]
    assert "sample_size" not in rec["tested_on"]
    assert rec["tested_on"]["description"].endswith("FReD gives 133 to 140 participants in the tests of its 2 effects")
    assert "133 to 140 participants" in rec["summary"]


def test_no_two_records_share_a_sentence():
    long = "Unearned luxury consumption will lead to lower brand attitude than earned luxury consumption when " + "the cues " * 25
    rows = fred_rows(
        # two original studies, one description: the original's study is named
        {"effect_uid": "fe00010", "study_o": "1"}, {"effect_uid": "fe00011", "study_o": "2"},
        # long descriptions that differ only at the end: the end is kept
        {"effect_uid": "fe00020", "description": long + "when fairness is salient", "entry_id": "9"},
        {"effect_uid": "fe00021", "description": long + "when consumption resources are salient", "entry_id": "9"},
        # one finding in two studies of one report: the study is named
        {"effect_uid": "fe00030", "description": "Warmth increases generosity", "study_r": "1", "entry_id": "7"},
        {"effect_uid": "fe00031", "description": "Warmth increases generosity", "study_r": "2", "entry_id": "7"})
    recs, _ = map_fred(rows, retrieved="2026-11-30", added="2026-11-30", release=REL)
    assert len(recs) == 6 and len({r["summary"] for r in recs}) == 6
    by = {r["source"]["record_id"]: r["summary"] for r in recs}
    assert "the original's study 1" in by["fe00010"] and "the original's study 2" in by["fe00011"]
    assert "fairness is salient" in by["fe00020"] and "consumption resources are salient" in by["fe00021"]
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
    # FORRT mapper 0.8: the replication's words lead; the note that tells the reports apart stays whole
    # FORRT mapper 0.8.1 (L-forrt-30): the report's title names the experiment it replicated, so the first lines differ by it
    assert "a replication of its Experiment 1 by" in fl[0]["summary"] and "a replication of its Experiment 3 by" in fl[1]["summary"]


# ----- mapper 0.4 (Day 7 review, 1 Dec 2026) -----

def test_day7_effects_named_in_a_closing_bracket_are_one_attempt():
    # O'Donnell et al. 2021 of Lee et al. 2018: 22 records of one replication, one per FReD effect row
    d = "Unearned luxury consumption will lead to lower brand attitude than earned luxury consumption"
    rows = fred_rows({"effect_uid": "fe02746", "description": d + " (effect of consumption resources)", "entry_id": "1"},
                     {"effect_uid": "fe02747", "description": d + " (interaction with fairness)", "entry_id": "1"})
    recs, left = map_fred(rows, retrieved="2026-12-01", added="2026-12-01", release=REL)
    assert len(recs) == 1 and recs[0]["claim"] == d + "." and "2 effects tested" in recs[0]["summary"]
    assert [e["description"] for e in recs[0]["source"]["original_labels"]["effects"]] == [r["description"] for r in rows]
    assert nrr.validate(recs[0]) == ([], [])


def test_day7_sites_of_a_multi_site_replication_go_with_the_pooled_result():
    # Many Labs 4 (Klein et al. 2022): a pooled row of 1,550 and 17 rows "- Lab 1" to "- Lab 17" had made 18 records
    d = "Mortality salience increases preference for authors supporting dominant cultural values"
    rows = fred_rows({"effect_uid": "fe01810", "description": d, "n_r": "1550", "entry_id": "1"},
                     {"effect_uid": "fe01811", "description": d + " - In House (IH) - Lab 1", "n_r": "81", "entry_id": "1"},
                     {"effect_uid": "fe01820", "description": d + " - In House (IH) - Lab 10", "n_r": "89", "entry_id": "1",
                      "es_value_r": "0.73"})
    recs, left = map_fred(rows, retrieved="2026-12-01", added="2026-12-01", release=REL)
    assert len(recs) == 1 and recs[0]["source"]["record_id"] == "fe01810"
    assert "at each of 2 sites (Lab 1 to Lab 10" in recs[0]["outcome"]["description"]
    assert [s["effect_uid"] for s in recs[0]["source"]["original_labels"]["sites"]] == ["fe01811", "fe01820"]
    assert recs[0]["tested_on"]["sample_size"] == 1550 and nrr.validate(recs[0]) == ([], [])


@pytest.mark.parametrize("desc,why", [
    ("Experiment 2 Manipulation check Certainty Conditions", "a manipulation check"),            # fe02429
    ("SCORE component 944y; individual completed report; direct", "only a project code"),      # fe05484
])
def test_day7_manipulation_checks_and_codes_are_left_out(desc, why):
    recs, left = map_fred(fred_rows({"effect_uid": "fe09990", "description": desc}), retrieved="2026-12-01",
                          added="2026-12-01", release=REL)
    assert not recs and why in left[0][1]


def test_day7_a_failed_code_its_own_figures_contradict_is_held():
    # fe04410: b -1.3587 against -0.45, p .0002, "We failed to replicate the original result."
    row = {"effect_uid": "fe04410", "es_type_r": "b (unstd)", "es_value_r": "-1.3587", "es_type_o": "b (unstd)",
           "es_value_o": "-0.45", "pval_value_r": "0.0002", "pval_type_r": "e (=)"}
    recs, left = map_fred(fred_rows(row), retrieved="2026-12-01", added="2026-12-01", release=REL)
    assert not recs and left[0][1].startswith("held for a person")
    row["es_value_r"] = "-0.1"                       # smaller than the original's: the code stands
    recs, left = map_fred(fred_rows(row), retrieved="2026-12-01", added="2026-12-01", release=REL)
    assert len(recs) == 1


def test_day7_a_claim_of_no_effect_reads_without_a_double_negative():
    rec, _ = run(description="There was no effect of valence on reading times", pval_value_r="0.01")   # fe00767
    assert ": this finding of no effect did not hold in a replication" in rec["summary"]
    rec, _ = run(description="Awe leads to humility")
    assert ": this finding did not hold" in rec["summary"]


def test_day7_this_study_predicts_is_the_originals_hypothesis():
    rec, _ = run(description="This study predicts that there will be higher preferences for violent experiences after exposure to scarcity")
    assert rec["claim"] == "There will be higher preferences for violent experiences after exposure to scarcity."
    assert 'without its opening "This study predicts that"' in rec["source"]["changes"]


def test_day7_tier_needs_a_peer_reviewed_paper():
    from forrt.mapper import peer_reviewed
    kinds = {("doi", "10.1/thesis"): ("dissertation", "repository", "X"), ("doi", "10.1/art"): ("article", "journal", "J")}
    assert peer_reviewed("10.1/art", None, "Doe, J. (2020). A replication. Journal, 1, 1.", kinds)[0]
    assert not peer_reviewed("10.1/thesis", None, "Doe, J. (2020). A replication.", kinds)[0]
    assert not peer_reviewed("10.13140/x", None, "Cavojova, V. (2014). Failure to Replicate. Unpublished.", kinds)[0]  # FLORA-000308
    assert not peer_reviewed("10.71889/x", None, "Smith, R. N. (2019). Determined To Conform? [Appalachian State University].", kinds)[0]
    assert not peer_reviewed("10.31234/osf.io/x", None, "Doe (2020).", kinds)[0]
    assert peer_reviewed("10.1/other", None, "Doe, J. (2010). On the hypothesis of X. Journal.", kinds)[0]  # "hypothesis" is no thesis
    # words in a title are not what kind of work it is (FLORA-000256, FLORA-000635)
    assert peer_reviewed("10.1/other", None, "Zahnow, R. (2019). A Partial Replication and Extension of Invariance Thesis. Policing, 15(2).", kinds)[0]
    assert peer_reviewed("10.1/other", None, "Friedrich, J. (2018). Statistical Training in Undergraduate Psychology Programs. Teaching of Psychology.", kinds)[0]
    assert not peer_reviewed("10.1/other", None, "Bischoff, M. (2024). A replication study (Master's thesis, University of Twente).", kinds)[0]
    assert not peer_reviewed(None, None, "Lee, F. (2013). Replication of X [Unpublished manuscript].", kinds)[0]       # FLORA-002814
    assert not peer_reviewed("10.1/other", None, "Bachler, S. (2023). Replication report (I4R Discussion Paper Series No. 43).", kinds)[0]
    assert not peer_reviewed("10.1/other", None, "Khan, H. (2020). A Partial Replication. McNair Research Journal SJSU, 16.", kinds)[0]
    k2 = {("doi", "10.1/conf"): ("conference-paper", "conference", "ICSE"), ("doi", "10.18718/x"): ("article", "repository", "ZBW")}
    assert peer_reviewed("10.1/conf", None, "Doe (2022). A replicated study. Proceedings of ICSE.", k2)[0]           # peer-reviewed proceedings
    assert peer_reviewed("10.18718/x", None, "Roodman, D. (2018). A replication. Journal of Comments and Replications in Economics.", k2)[0]


def test_day7_opposite_direction_is_contradicted_only_when_not_a_null():
    from forrt.mapper import says_opposite
    assert says_opposite("findings failed to replicate, and biases were consistently in the opposite direction")      # VAL-000385
    assert says_opposite("a correlation that was statistically significant, but in the opposite direction")           # FLORA-001059
    assert not says_opposite("observed a nonsignificant effect in the opposite direction")                           # fe01067
    assert not says_opposite("slightly in the opposite direction and not distinguishable from zero")                 # fe00100
    assert not says_opposite("in the opposite direction (d = −0.03, 95% CI = [−0.09, 0.03], vs. original d = 0.31)")  # fe05356


from forrt import mapper  # noqa: E402


def test_v05_mis_decoded_text_is_repaired_and_a_broken_name_left_out():
    # FLoRA-001122 "psi and replication in a testâ€“retest design" (UTF-8 read as Windows-1252 upstream)
    assert mapper.text("a testâ€“retest design") == "a test–retest design"
    assert mapper.text("Café, naïve") == "Café, naïve"
    # FLoRA-000206 "ÿepni, S. B. (2016)" (as Crossref also has it): the summary does not repeat a broken name
    assert mapper.apa_authors("ÿepni, S. B. (2016). A Replication Study.", "2016") is None
    assert mapper.apa_authors("Çepni, S. B. (2016). A Replication Study.", "2016") == "Çepni 2016"
    assert mapper.authors('[{"family": "\\u00ffepni"}]', "2016") is None


# ----- FORRT mapper 0.6: the baseline reader audit (1 Dec 2026) -----
def test_v06_a_null_finding_whose_replication_also_found_none_is_held():
    # fe02176: "did not achienve significant influence", replication d = 0.058, p = .679, coded failed by FReD
    rec, why = run(description="The test condition did not achieve significant influence on test judgements", pval_value_r="0.679")
    assert rec is None and why.startswith("held for a person") and "p-values show no effect" in why


def test_v06_a_statistic_is_not_quoted_as_words():
    rec, _ = run(reported_success_quote="P value: .667", reported_success_quote_source="p. 2")
    assert 'authors write' not in rec["outcome"]["description"]
    assert "The statistic the replication's authors report (p. 2): P value: .667" in rec["outcome"]["description"]


def test_v06_dv_is_spelled_out():
    rec, _ = run(description="Study 2 focal DV was higher after test priming")
    assert "dependent variable" in rec["summary"] and " DV " not in rec["summary"]


def test_v061_a_mixed_code_whose_own_figures_replicate_the_effect_is_held():
    # FORRT 0.6.1 (re-audit c2, DF910000447368): beta -0.21, p < .05, against the original's -0.11, coded mixed for the paper
    row = {"effect_uid": "fe09991", "reported_success": "mixed", "es_type_r": "b", "es_value_r": "-0.21", "es_type_o": "b",
           "es_value_o": "-0.11", "pval_value_r": "0.05", "pval_type_r": "l (<)"}
    recs, left = map_fred(fred_rows(row), retrieved="2026-12-01", added="2026-12-01", release=REL)
    assert not recs and left[0][1] == mapper.HELD_MIXED_HELD
    row["es_value_r"] = "-0.05"                      # 0.8.1 (L-forrt-27): smaller, but significant and in the same direction: held
    recs, left = map_fred(fred_rows(row), retrieved="2026-12-01", added="2026-12-01", release=REL)
    assert not recs and left[0][1] == mapper.HELD_MIXED_REPLICATED
    row["pval_value_r"], row["pval_type_r"] = "0.4", "e (=)"     # not significant: the mixed code stands
    recs, left = map_fred(fred_rows(row), retrieved="2026-12-01", added="2026-12-01", release=REL)
    assert len(recs) == 1 and "had a mixed result" in recs[0]["summary"]
    assert "as the FReD replication database codes it" in recs[0]["summary"]



def test_v062_when_one_effect_of_an_attempt_is_held_the_whole_attempt_is():
    # FORRT 0.6.2 (loop run 1, round 2): FReD's fe05449 and fe05450 are one finding in one replication ("Scarcity leads to
    # over-borrowing"); fe05449's own figures replicate it (1.578 against 1.575, p < .001), so 0.6.1 held it, and fe05450 alone
    # stayed a record reading "had a mixed result". One record stands for the attempt, so the attempt is held whole.
    held = {"effect_uid": "fe09981", "reported_success": "mixed", "es_type_r": "d", "es_value_r": "1.58", "es_type_o": "d",
            "es_value_o": "1.57", "pval_value_r": "0.001", "pval_type_r": "e (=)"}
    other = {"effect_uid": "fe09982", "reported_success": "mixed", "es_type_r": "d", "es_value_r": "0.04", "es_type_o": "d",
             "es_value_o": "0.12", "pval_value_r": "0.31", "pval_type_r": "e (=)"}
    recs, left = map_fred(fred_rows(held, other), retrieved="2026-12-01", added="2026-12-01", release=REL)
    assert recs == []
    assert [why for _, why in left] == [mapper.HELD_MIXED_HELD, mapper.HELD_WITH_ATTEMPT]
    recs, left = map_fred(fred_rows(other), retrieved="2026-12-01", added="2026-12-01", release=REL)
    assert len(recs) == 1 and left == []             # on its own, the smaller effect's mixed code stands


def test_v07_whose_code_it_is_and_codes_their_own_figures_or_words_contradict():
    # round-2 audit: "the replication's authors report the outcome as failed" where FReD's basis is a rating in its issue tracker
    rec, _ = run(reported_success_quote="subjective replication success rating 0", reported_success_quote_source="https://github.com/forrtproject/FReD-data/issues/19")
    d = rec["outcome"]["description"]
    assert d.startswith("The FReD replication database codes the outcome as failed.") and "authors write" not in d
    assert "rests on a coder's note" in d
    # fe04349: d = 0.26, p < .001, coded failed, the original given as a test statistic: held for a person
    recs, left = map_fred(fred_rows(dict(es_type_r="d", es_value_r="0.26", es_type_o="test statistic", es_value_o="Z = 4.12, N = 279",
                                         pval_value_r="0.001", pval_type_r="l (<)")), retrieved="2026-12-03", added="2026-12-03", release=REL)
    assert recs == [] and left[0][1] == mapper.HELD_FAILED_SIGNIFICANT
    # fe01519: coded mixed; the authors' first sentence says this finding was confirmed
    q = "My replication confirmed their finding that merit goods and private consumption are complements. On the other hand, I did not find support for their conclusion."
    recs, left = map_fred(fred_rows(dict(reported_success="mixed", reported_success_quote=q)), retrieved="2026-12-03", added="2026-12-03", release=REL)
    assert recs == [] and left[0][1] == mapper.HELD_MIXED_CONFIRMED
    # a p-value FReD gives as "less than" is said
    rec, _ = run(pval_value_r="0.01", pval_type_r="l (<)")
    assert "In the replication, p < 0.01 (FReD's figures)." in rec["outcome"]["description"]


def test_v07_flora_keeps_the_subtitle_and_the_first_of_several_quotes():
    # REPL-001692 "With a Clean Conscience" lost "Cleanliness Reduces the Severity of Moral Judgments"; FLORA-000356 joined two quotes
    rec, _ = flora(title_o="With a Clean Testscience",
                   bibtex_ref_o="@article{x,\n title = {With a Clean Testscience: Cleanliness Reduces the Severity of Test Judgments},\n year = {2008},\n}",
                   outcome_quote="we did not observe changes in tumor growth; however, unexpectedly expression was lost in vivo. || \u201cWe found the test\u201d")
    assert "Cleanliness Reduces the Severity of Test Judgments" in rec["claim"]
    assert 'unexpectedly expression was lost in vivo' in rec["outcome"]["description"] and "We found the test" not in rec["outcome"]["description"]


def test_v07_a_label_claim_carries_the_original_papers_words():
    # fe03198 "Stroop Task" read as the Stroop effect failing; the original found the ERN's poor reliability in that task
    rec, _ = run(description="Test Task", claim_text_o="Participants in the test task showed poor reliability for the signal.")
    assert rec["claim"] == ('The original finding FReD labels "Test Task" holds; in the original paper\'s words: '
                            '"Participants in the test task showed poor reliability for the signal".')


def test_v07_a_cut_quote_keeps_what_the_replication_found():
    # FLoRA: "we could successfully replicate the original results of DKEZ in study 1, study 2 revealed only a weak negative
    # effect ..." (coded mixed) was cut to its success; "We conducted two studies to test the effect of ..." to its set-up
    t = ("we could successfully replicate the original results of the test study in study 1, study 2 revealed only a weak "
         "negative effect of the test factor on test input and no effect on test output.")
    q = mapper.fit_words(t, 70)
    assert q.startswith("\u2026") and "weak" in q and len(q) <= 70, q
    t = "We conducted two studies to test the test effect on test motivation. The results were inconsistent with the original study."
    assert "inconsistent" in mapper.fit_words(t, 70)
    assert mapper.fit_words("We could not replicate the test effect in a large sample of test participants from three test sites.", 60).startswith("We could not")
    assert mapper.fit_words("short", 60) == "short"


# ----- FORRT mapper 0.8 (Day 15, 15 Dec 2026): the open lessons of loop run 1 (round-3 reader audit, A-58 and A-59) -----
from forrt.mapper import shared_words  # noqa: E402


def test_v08_a_flora_first_line_leads_with_the_replications_words_and_never_cuts_the_title():
    # DF920000241582 (FLORA-002415): "...Gun Ownership Rates and Suicide Rates…": its central finding did not hold" read as
    # "no association"; the replication found one. FLORA-000996: a long title cut the quote to "…not associated with ankylosing…"
    long_title = "Genome-wide test study of test spondylitis identifies non-test susceptibility loci in a test population"
    q = "ANTXR2 and IL-1R2 polymorphisms are not associated with test spondylitis in the Chinese Han test population"
    rec, _ = flora(title_o=long_title, outcome_quote=q)
    assert q.rstrip(".") in rec["summary"], rec["summary"]
    assert "…" not in rec["summary"].split(" reports ")[0]            # no title cut short before the words
    assert "central finding" not in rec["summary"] + rec["claim"]
    assert rec["claim"].startswith("The original study's finding that the replication retested holds (")


def test_v08_a_flora_failure_with_none_of_the_replications_words_is_held():
    # DF920000103745 (FLORA-001037): the title named a whole paper when only the behavioural study was retested
    rec, why = flora(outcome_quote="NA")
    assert rec is None and why.startswith("held for a person: FLoRA codes the replication as failed but holds none")
    rec, why = flora(outcome_quote="NA", outcome="mixed")       # mixed is unclear and says so without a guess
    assert rec["counts_against_claim"] == "unclear" and "a replication by Milyavskaya et al. 2019 had a mixed result" in rec["summary"]


def test_v08_words_given_for_three_original_studies_are_a_projects_not_this_studys():
    # DF920000055730 (Murphy et al. 2025): "There was a substantial decrease in the published effect size estimate magnitudes
    # when replicated", the conclusion of a sports-science project, quoted as one study's result
    q = "There was a substantial decrease in the published test effect size estimate magnitudes when replicated."
    rows = [dict(FL, id=f"FLORA-00{i}", doi_o=f"10.1000/test{i}", title_o=f"Test study {i}", outcome_quote=q) for i in range(3)]
    shared = shared_words(rows)
    rec, why = map_flora_row(rows[0], retrieved="2026-11-30", added="2026-11-30", release=REL, fred_pairs=set(), shared=shared)
    assert rec is None and "holds none of the replication's words" in why
    rec, _ = map_flora_row(dict(rows[0], outcome="mixed"), retrieved="2026-11-30", added="2026-11-30", release=REL,
                           fred_pairs=set(), shared=shared)
    assert q.rstrip(".") not in rec["summary"] + rec["outcome"]["description"]
    assert "FLoRA gives the same words for 3 original studies" in rec["outcome"]["description"]


def test_v08_a_projects_binary_indicator_is_a_note_not_anyones_words():
    # FLoRA 2026.11.2 gives "Replicated = No: the project's binary indicator (p < 0.05 in the same direction as the original)
    # is not met." for 7 rows and "Rep. s1 = Yes: ..." for 7
    for note in ("Replicated = No: the project's binary indicator (p < 0.05 in the same direction as the original) is not met.",
                 "Rep. s1 = Yes: the first-stage replication sample reaches significance in the same direction as the original."):
        rec, why = flora(outcome_quote=note)
        assert rec is None and "holds none of the replication's words" in why


def test_v08_robustness_challenges_is_unclear_and_named_as_floras_category():
    # FLORA-002775: "its conclusions did not hold up under robustness checks"; the authors: "the results in the original paper
    # are robust ... However, some of the original results that explain the underlying mechanisms are sensitive"
    q = ("The results in the original paper are robust to variations in the test period. However, some of the original "
         "results that explain the underlying mechanisms are sensitive to how test relationships are defined.")
    rec, _ = flora(type="reproduction", outcome="NA", outcome_computation="computationally reproducible",
                   outcome_robustness="robustness challenges", outcome_robustness_quote=q, out_quote_robust_source="abstract")
    assert rec["counts_against_claim"] == "unclear" and rec["failure_degree"] == "unstable"
    assert "did not hold" not in rec["summary"] and "as its authors report" not in rec["summary"]
    assert "robustness checks challenged its results, in a reproduction" in rec["summary"]
    assert "the results in the original paper are robust" in rec["outcome"]["description"].lower()
    assert rec["claim"].startswith("The original study's results hold when its data are analysed again (")
    rec, _ = flora(type="reproduction", outcome="NA", outcome_computation="computational issues", outcome_robustness="not checked")
    assert "as the FLoRA replication database codes it" in rec["summary"]


def test_v08_a_fred_label_is_named_as_a_label_and_a_label_with_no_original_words_is_held():
    # fe03198 "Stroop Task (Meyer et al. 2013): this finding did not hold" read as the Stroop effect failing
    rec, why = run(description="Test Task", claim_text_o="")
    assert rec is None and why.startswith("held for a person: FReD gives only a label for the finding")
    # 0.8.1 (L-forrt-28): the original's words are never edited; with statistics in them they are not quoted, and a failed
    # label with no words that state one effect is held (0.8 cut "(F[1,234] = 0.002, p = .97)" and read "was significant")
    rec, why = run(description="Analytic Priming",
                   claim_text_o="viewing The Thinker significantly promoted religious disbelief (t(55)=2.24, p=0.03, Cohen's d= 0.60)")
    assert rec is None and why.startswith("held for a person: FReD gives only a label")
    rec, _ = run(description="Analytic Priming", claim_text_o="viewing The Thinker significantly promoted religious disbelief")
    assert rec["summary"].startswith('The finding FReD labels "Analytic Priming" (')
    assert rec["claim"].endswith("in the original paper's words: \"viewing The Thinker significantly promoted religious disbelief\".")


def test_v08_a_fred_row_a_reader_found_misdescribed_is_held_with_the_evidence():
    # fe04720/fe04721: FReD's description names the scrambled-sentence task for the original's study 4, the difficult-to-read font
    rec, why = run(effect_uid="fe04720")
    assert rec is None and why.startswith("held for a person: FReD's own description of this effect is wrong") and "font" in why


def test_v08_a_long_finding_keeps_who_did_the_work_with_a_shorter_tail_before_it_is_cut():
    # cut_headline 76 in the 0.7 run: the finding was cut before a shorter tail was tried
    d = ("Participants who wrote about a test event reported more test feelings than participants who wrote about a neutral "
         "test event, which held a week later")
    rec, _ = run(description=d)
    assert d in rec["summary"] and "(Eitam et al. 2008)" in rec["summary"] and "by Replicator et al. 2019" in rec["summary"]
    assert len(rec["summary"]) <= 300


def test_v08_a_reference_with_no_authors_names_no_one():
    # FLORA-000996: "(2010). Genome-wide association study ..." was read as the authors, and the claim named the title twice
    rec, _ = flora(apa_ref_o="(2012). Mental contrasting instigates goal pursuit. JESP.")
    assert rec["claim"] == "The original study's finding that the replication retested holds (\"Mental contrasting instigates goal pursuit\")."


def test_v08_the_original_papers_words_lead_only_when_they_are_one_whole_statement_of_an_effect():
    # Day 15 move read: a null quoted as the finding read backwards after "did not hold" (Jiang et al. 2015 "The effect of logo
    # shape on overall attitude was not significant"); fragments ("By contrast, in the high- commitment conditions ..."); a word
    # cut at a hyphen ("than in either the angular-")
    for words in ("The effect of logo shape on overall attitude was not significant",
                  "By contrast, in the high commitment conditions participants were more likely to give an offer",
                  "Participants rated the shoe as more durable in the angular-logo condition than in either the circular-",
                  "an independent-samples t test was used to examine the effect. The analysis yielded a null effect"):
        rec, why = run(description="Test Label", claim_text_o=words)
        assert rec is None and why.startswith("held for a person: FReD gives only a label"), words


def test_v08_a_name_with_a_stray_brace_is_not_used():
    # fe01115: "a replication by Thinking} 2024", from a reference FReD keeps in BibTeX braces
    rec, _ = run(author_r=json.dumps([{"given": "A", "family": "Thinking}"}]))
    assert "}" not in rec["summary"] and " by " not in rec["summary"].split(":")[1].split(",")[0]


def test_v08_words_from_the_report_are_the_authors_even_with_dataset_or_coding_in_them():
    # FLORA-002685 "the effect was in the same direction in our replication dataset" (source "Executive Summary"); REPL-001679
    # "incidental encoding protocol" (abstract) were dropped as coder's notes; FLORA-001159 carries a coder's bracket
    q = "The main finding was not replicated in our replication dataset."
    rec, _ = flora(outcome_quote=q, outcome_quote_source="Executive Summary")
    assert "replication dataset" in rec["summary"]
    rec, _ = flora(outcome_quote="We fail to replicate the original effect. [in very different context, so not coded as replication failure]",
                   outcome_quote_source="abstract")
    assert "We fail to replicate the original effect" in rec["summary"] and "coded as replication failure" not in rec["summary"]
    # where FLoRA does not say the words are the report's, "dataset" still marks a note
    rec, why = flora(outcome_quote="Replication dataset shows no effect in the test column.", outcome_quote_source="NA")
    assert rec is None and "holds none of the replication's words" in why
    # a project's coding, not anyone's words (Murphy et al. 2025: "Replication significant but effect sizes incompatible (z=2.71, p=0.003)")
    rec, why = flora(outcome_quote="Replication significant but effect sizes incompatible (z=2.71, p=0.003)", outcome_quote_source="abstract")
    assert rec is None


def test_v08_the_title_stays_before_the_words_are_cut_below_140_characters():
    # "A replication of Vosgerau 2010 ... reports 'we were unable to replicate previous results ...'" said nothing of the subject
    q = ("we were unable to replicate previous results, with a Bayesian meta-analysis demonstrating support for the null "
         "hypothesis across all of the test studies we ran in the test population")
    rec, _ = flora(title_o="How prevalent is test thinking? Six studies of the test kind", outcome_quote=q)
    assert rec["summary"].startswith('"How prevalent is test thinking') and "we were unable to replicate" in rec["summary"]


# ----- FORRT mapper 0.8.1 (Day 15 reader audit, A-128 to A-130) -----

def test_v081_a_failed_effect_the_original_did_not_find_is_held():
    # DF910000167814: "Drink intake was higher for blue cups with bevarage C", the original's own p = 0.12; fe02862 p ≤ .25
    recs, left = map_fred(fred_rows({"pval_value_o": "0.12", "pval_type_o": "e (=)"}), retrieved="2026-12-15", added="2026-12-15", release=REL)
    assert recs == [] and left[0][1] == mapper.HELD_ORIGINAL_NULL
    # a claim that is itself of no effect stays when the replication found one: that is what failed (fe00767)
    recs, left = map_fred(fred_rows({"description": "There was no effect of valence on reading times", "pval_value_o": "0.4",
                                     "pval_value_r": "0.01"}), retrieved="2026-12-15", added="2026-12-15", release=REL)
    assert len(recs) == 1 and "this finding of no effect did not hold" in recs[0]["summary"]


def test_v081_a_reproductions_computational_issues_are_named_as_floras_category_and_a_coders_summary_as_floras():
    # DF920000144582 Barreca: "Of 32 claims, 30 were explicitly stated to have reproduced"; 0.8 said "did not give the reported results"
    rec, _ = flora(type="reproduction", outcome="NA", outcome_computation="computational issues", outcome_robustness="not checked",
                   outcome_computational_quote="Of 32 claims, 30 were explicitly stated to have reproduced, but two claims did not reproduce.",
                   out_quote_computational_source="per-claim Reproduction outcome statements + [TABLE 13] and [TABLE 22] threshold tables")
    assert "did not give the reported results" not in rec["summary"] and "met computational issues" in rec["summary"]
    assert "FLoRA's own summary of the report" in rec["outcome"]["description"]
    assert "The replication's authors write" not in rec["outcome"]["description"]


def test_v081_a_conceptual_or_partial_replication_or_one_of_one_experiment_says_so():
    # DF920000243910 "A Conceptual Replication in the Context of Open Source Systems"; DF920000111311 "A partial replication of
    # Tsimpli and Dimitrakopoulou (2007)"; DF920000261079 "(Experiment 1)"
    for title_r, said in (("Evaluating Trust in Adoption: A Conceptual Replication in the Context of Test Systems", "a conceptual replication by"),
                          ("A partial replication of Test and Test (2007)", "a partial replication by"),
                          ("Replication of Test et al. (2014) (Experiment 1)", "a replication of its Experiment 1 by")):
        rec, _ = flora(title_r=title_r)
        assert said in rec["summary"], rec["summary"]
    assert rec["method"]["description"].startswith("Replication of the original study's Experiment 1.")


def test_v081_a_mixed_result_is_quoted_whole_or_not_at_all():
    # DF920000073966 Rothstein: "confirmed most of its original findings: (1…", the part that did not hold cut away
    q = ("This replication confirmed most of its original findings: (1) test eggs were rejected at the same rate, (2) test size "
         "did not matter; in contrast with the original conclusion that recognition is not tuned toward test eggs, we argue for a "
         "discrimination bias toward rejection of test eggs in every population we sampled across three test seasons")
    rec, _ = flora(outcome="mixed", outcome_quote=q)
    assert "…" not in rec["summary"] and "had a mixed result" in rec["summary"]
    rec, _ = flora(outcome="mixed", outcome_quote="We replicated two of the three test findings.")
    assert "We replicated two of the three test findings" in rec["summary"]


def test_v081_a_quote_fred_gives_for_three_findings_is_the_reports_not_this_effects():
    # DF910000141333: "the effect of social distance consistent with Eyal et al." on a temporal-distance effect
    q = "Overall, the results were consistent with the original test findings for social distance."
    rows = fred_rows(*[{"effect_uid": f"fe0990{i}", "doi_o": f"10.1000/test{i}", "title_o": f"Test {i}", "entry_id": str(i),
                        "reported_success_quote": q} for i in range(3)])
    recs, _ = map_fred(rows, retrieved="2026-12-15", added="2026-12-15", release=REL)
    assert recs and all("which FReD gives for 3 original findings it tested" in r["outcome"]["description"] for r in recs)


def test_v081_author_names_from_a_reference_with_a_leading_comma_or_a_jr():
    # DF920000243910 ", Silic, M., Barlow, J., Back, A., & . (2018)" gave "Barlow and Back"; DF922000167212 lost "Dennis Jr."
    assert mapper.apa_authors(", Silic, M., Barlow, J., Back, A., & . (2018). Evaluating trust.", 2018) == "Silic et al. 2018"
    assert mapper.apa_authors("McKelvie, A., Brattström, A., & Dennis Jr., W. J. (2021). What do they think.", 2021) == "McKelvie et al. 2021"


def test_the_mapper_names_itself_as_issue_py_reads_a_mapper():
    """20 Dec 2026 (L-forrt-issue-1): "Rewritten into this format by the FORRT mapper 0.8.1" did not match issue.py's
    "DeepFind … mapper N", so issue.py would have refused every FORRT run as not one run of one mapper"""
    import re
    from forrt import mapper as fm
    said = f"Rewritten into this format by the {fm.MAPPER}: claim from the original's title"
    assert re.search(r"DeepFind [^:;,]*?mapper [0-9]+(?:\.[0-9]+)*", said).group(0) == fm.MAPPER
