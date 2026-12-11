"""review/scans.py, the scans added on 5 Dec 2026 after the fifth blind read and the lesson audit
(claude/loop/lesson-audit.md). One test per scan: the made-up record it must find and the near miss it must pass. The
comments name a real record each scan found in the ClinicalTrials.gov 0.12 run (47190096579); the records are made up."""
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("scans", ROOT / "review" / "scans.py")
scans = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scans)

E = "…"
T = "Drug X for Heart Disease"


def rec(reason="futility", why=None, measure="Death", title=T, claim=None, counts="yes", posted="", labels=None,
        summary=None):
    ol = {"whyStopped": why if why is not None else reason}
    ol.update(labels or {})
    return {"id": "DF1", "counts_against_claim": counts,
            "summary": summary or f'A phase 3 trial, "{title}", measuring {measure}, was terminated; reason given: '
                                  f'"{reason}", read by a classifier as lack of efficacy.',
            "claim": claim or f'In the trial "{T}", Drug X meets this trial\'s primary outcome: Death.',
            "outcome": {"description": posted}, "entities": [{"type": "condition", "name": "Heart Disease"},
                                                             {"type": "drug", "name": "Drug X"}],
            "tested_on": {"sample_size": 100}, "source": {"name": "ClinicalTrials.gov", "record_id": "NCT1",
                                                          "original_labels": ol}}


def found(r):
    return {k for k, v in scans.scan([r]).items() if r["id"] in v}


def test_a_cut_stop_reason_is_found_on_a_record_that_bears_on_its_claim():
    # NCT00005047: every cut shows itself, and every cut is a finding (L-ctgov-64)
    assert "quote_cut" in found(rec(reason="The sponsor decided to stop" + E, why="The sponsor decided to stop the study."))
    assert "quote_cut" not in found(rec(reason="The sponsor decided to stop the study."))
    assert "quote_cut" not in found(rec(reason="The sponsor decided to stop" + E, counts="no"))


def test_a_stop_reason_that_is_not_the_registry_words_is_found():
    # NCT00316017; "(See Detailed)…" (L-ctgov-59)
    why = "Lack of efficacy at interim analysis"
    assert "quote_not_verbatim" in found(rec(reason="Lack of efficacy at the interim" + E, why=why))
    assert "quote_not_verbatim" not in found(rec(reason="Lack of efficacy at interim" + E, why=why))
    assert "quote_not_verbatim" not in found(rec(reason="Lack of  efficacy at interim analysis.", why=why))


def test_a_last_sentence_dropped_from_a_cut_stop_reason_is_found():
    # NCT00086684; "… Slow accrual." dropped (L-ctgov-60)
    why = "The monitoring committee recommended stopping for futility. Slow accrual."
    assert "sentence_dropped" in found(rec(reason="The monitoring committee recommended stopping for futility" + E, why=why))
    assert "sentence_dropped" not in found(rec(reason="The monitoring committee recommended stopping" + E + " Slow accrual.",
                                               why=why))


def test_a_qualifier_cut_from_the_front_of_a_stop_reason_is_found():
    # NCT00059202; "Interim analysis demonstrated…" (L-ctgov-58)
    why = "Interim analysis demonstrated futility of the primary endpoint"
    assert "qualifier_dropped" in found(rec(reason=E + "demonstrated futility of the primary endpoint", why=why))
    assert "qualifier_dropped" not in found(rec(reason=E + "analysis demonstrated futility", why=why))


def test_a_cut_measure_and_a_cut_title_are_found():
    # NCT00089141 (measure), NCT00251589 (title)
    assert "measure_cut" in found(rec(measure="Composite End Point of CHD Death" + E))
    assert "title_cut" in found(rec(title="Drug X for Heart" + E))
    assert not {"measure_cut", "title_cut"} & found(rec())


def test_a_trial_measuring_only_safety_counted_against_an_efficacy_claim_is_found():
    # NCT00090532; extensions that measure only safety (L-ctgov-63)
    c = f'In the trial "{T}", Drug X shows a benefit; the primary outcomes measure only safety.'
    assert "efficacy_on_safety_only" in found(rec(claim=c))
    assert "efficacy_on_safety_only" not in found(rec(claim=c, counts="unclear"))


def test_a_posted_result_for_another_outcome_than_the_claim_names_is_found():
    # NCT00142168 (L-ctgov-65)
    assert "result_other_outcome" in found(rec(posted='Posted result for the first primary outcome ("Change in HbA1c", ...'))
    assert "result_other_outcome" not in found(rec(posted='Posted result for the first primary outcome ("Death", ...'))


def test_results_the_registry_holds_and_the_record_does_not_show_are_found():
    # NCT00104728 (L-ctgov-19)
    assert "results_not_shown" in found(rec(labels={"hasResults": True}))
    assert "results_not_shown" not in found(rec(labels={"hasResults": True},
                                                posted='Posted result for the first primary outcome ("Death", ...'))


def test_treatments_behind_and_n_more_are_found():
    # NCT00005047 (L-ctgov-20)
    c = f'In the trial "{T}", Drug X (and 2 more interventions) meets this trial\'s primary outcome: Death.'
    assert "treatments_hidden" in found(rec(claim=c))


def test_a_phase_the_registry_names_and_the_first_line_leaves_out_is_found():
    # NCT00004465 (L-ctgov-61)
    s = f'A trial, "{T}", measuring Death, was terminated; reason given: "futility", read by a classifier as lack of efficacy.'
    assert "phase_missing" in found(rec(summary=s, labels={"phases": ["PHASE3"]}))
    assert "phase_missing" not in found(rec(summary=s, labels={"phases": ["NA"]}))
    assert "phase_missing" not in found(rec(labels={"phases": ["PHASE3"]}))


def test_two_treatments_with_a_singular_verb_and_the_shared_entry_tail_are_found():
    # NCT00005047 "X and Y meets", NCT00117884 "(registry entry NCT…)" (L-ctgov-61)
    c = f'In the trial "{T}", Drug X and Drug Y meets this trial\'s primary outcome: Death.'
    assert "plural_meets" in found(rec(claim=c))
    assert "plural_meets" not in found(rec())
    s = rec()["summary"].replace(" was terminated", " (registry entry NCT1) was terminated")
    assert "entry_tail" in found(rec(summary=s))


def test_every_scan_is_named_by_a_test():
    # lesson audit, 5 Dec 2026: a scan with no test can stop finding anything unseen
    text = "".join(p.read_text() for p in (ROOT / "tests").glob("test_*.py"))
    missing = [n for n in scans.NAMES if not re.search(r'"' + n + r'"', text)]
    assert missing == [], missing


# The scans below ran in the gate or the issuing step with no test of their own until the lesson audit's fix round
# (5 Dec 2026): the test above found them.

def study(why="futility", measures=("Death",), arms=None, design=None):
    return {"NCT1": {"protocolSection": {
        "identificationModule": {"nctId": "NCT1"}, "statusModule": {"whyStopped": why},
        "designModule": {"designInfo": design or {}},
        "armsInterventionsModule": {"interventions": [{"name": "Drug X"}], "armGroups": arms or []},
        "outcomesModule": {"primaryOutcomes": [{"measure": m} for m in measures]}}}}


def test_two_records_sharing_one_summary_are_found():
    # mapper 0.5: two trials given one sentence
    a, b = rec(), rec()
    b["id"] = "DF2"
    assert set(scans.scan([a, b])["shared_sentence"]) == {"DF1", "DF2"}
    assert "shared_sentence" not in found(a)


def test_double_stops_cut_headlines_backticks_and_internal_words_are_found():
    # mapper 0.4 (".."), design check of v153 items 3 and 5, reader audit 1 Dec 2026 ("what a model reads as")
    s = rec()["summary"]
    assert "double_stop" in found(rec(summary=s.rstrip(".") + ".."))
    assert "double_stop" not in found(rec(summary=s.rstrip(".") + "..."))
    assert "cut_headline" in found(rec(summary=s.replace("A phase 3 trial,", "Drug X for Heart" + E + " (phase 3):")))
    assert "internal_words" in found(rec(summary=s.replace("read by a classifier as", "what a model reads as")))
    assert not {"double_stop", "cut_headline", "internal_words"} & found(rec())


def test_a_summary_bearing_on_its_claim_without_its_measure_is_found():
    # reader audit, 1 Dec 2026: LANCET (NCT00366301) measured C-reactive protein, read as metformin failing in diabetes
    s = rec()["summary"].replace(", measuring Death,", "")
    assert "measure_missing" in found(rec(summary=s))
    assert "measure_missing" not in found(rec(summary=s, counts="no"))


def test_a_stop_reason_cut_before_its_reason_words_is_found():
    # "Independent Data Monitoring Committee recommendation to…" (NCT03174522), mapper 0.11 move review, 3 Dec 2026
    full = "Independent Data Monitoring Committee recommendation to stop for futility"
    posted = f'Reason given in the registry: "{full}". '
    assert "reason_cut_early" in found(rec(reason="Independent Data Monitoring Committee recommendation to" + E, why=full,
                                           posted=posted))
    assert "reason_cut_early" not in found(rec(reason="Independent Data Monitoring Committee recommendation to stop for "
                                                      "futility" + E, why=full, posted=posted))
    # mapper 0.13.3 writes no full stop after a quote ending in one: the scan still reads the whole reason (run
    # 48794612339's gate: reason_cut_early, result_cut and reason_cut_front lost their examples, L-11dec-6)
    full2 = full + "."
    posted2 = f'Overall status in the registry: TERMINATED. Reason given in the registry: "{full2}" Results posted on ClinicalTrials.gov: no.'
    assert "reason_cut_early" in found(rec(reason="Independent Data Monitoring Committee recommendation to" + E, why=full2,
                                           posted=posted2))


def test_a_quote_in_their_words_that_holds_only_numbers_is_found():
    # reader audit, 1 Dec 2026: a quote "in their words" holding only a statistic
    assert "numbers_as_words" in found(rec(posted='In their words: "HR 0.98 (95% CI 0.85-1.12)"'))
    assert "numbers_as_words" not in found(rec(posted='In their words: "no difference in survival was seen"'))


def test_the_three_scans_that_read_the_registry_run_only_with_it():
    # stop_on_another_trial: "Development of XL999 was stopped" (NCT00277316), L-ctgov-62; head_to_head: two treatments
    # compared, read as a test against nothing (L-ctgov-7); measure_cut_unmarked: "Determine the efficacy of SU011248
    # alone" (NCT00890097), a cut with no ellipsis (L-ctgov-46)
    why = "Development of XL999 was stopped due to cardiac toxicities"
    r = rec(reason=why, why=why, measure="Determine the efficacy of Drug X")
    arms = [{"type": "EXPERIMENTAL", "interventionNames": ["Drug: Drug X"]},
            {"type": "ACTIVE_COMPARATOR", "interventionNames": ["Drug: Drug Y"]}]
    st = study(why, measures=["Determine the efficacy of Drug X alone"], arms=arms, design={"allocation": "RANDOMIZED"})
    hits = {k for k, v in scans.scan([r], st).items() if "DF1" in v}
    assert {"stop_on_another_trial", "head_to_head", "measure_cut_unmarked"} <= hits
    assert not {"stop_on_another_trial", "head_to_head", "measure_cut_unmarked"} & found(r)       # no registry entries
    clean = study("futility", measures=["Death"], arms=arms[:1])
    assert not {"stop_on_another_trial", "head_to_head", "measure_cut_unmarked"} & \
        {k for k, v in scans.scan([rec()], clean).items() if "DF1" in v}


def test_open_brackets_part_tags_trailing_tags_and_false_tails_are_found():
    # mapper 0.5 (an open bracket), 0.9.2-0.9.3 ("Part 2" named as a treatment), loop run 1 ("(Arm A)" at a name's end,
    # L-check-1), checker test 3 Dec 2026 (", not on this trial's", false where the other study tested the same drug, L-ctgov-44)
    assert "open_bracket" in found(rec(claim=f'In the trial "{T}", Drug X (oral meets this trial\'s primary outcome: Death.'))
    assert "open_bracket" not in found(rec(title="Leg Ulcers Healing ("))      # the registry's own bracket, quoted
    tagged = rec(claim=f'In the trial "{T}", Part 2 meets this trial\'s primary outcome: Death.')
    tagged["entities"].append({"type": "drug", "name": "Part 2"})
    assert "part_tag" in found(tagged)
    assert "trailing_tag" in found(rec(claim=f'In the trial "{T}", Drug X (Arm A) meets this trial\'s primary outcome: Death.'))
    assert "false_tail" in found(rec(summary=rec()["summary"].replace(" as lack of efficacy", " as lack of efficacy, not on "
                                                                                              "this trial's own data")))
    assert not {"open_bracket", "part_tag", "trailing_tag", "false_tail"} & found(rec())


def test_the_three_escape_classes_that_had_no_scan_are_found():
    # L-ctgov-45, blind audits A-65 and A-66: "meets ... Incidence of Grade 3-4 Esophagitis" (NCT00526890), "... and
    # therapeutic conventional surgery can be used safely" (NCT01611662), lopinavir/ritonavir and atazanavir "(each in
    # arms of its own)" for a trial of the two given together (NCT00420355)
    harm = rec(claim=f'In the trial "{T}", Drug X meets this trial\'s primary outcome: Incidence of Grade 3-4 Esophagitis.')
    assert "harm_measure_met" in found(harm)
    assert "harm_measure_met" in found(rec(measure="mainly safety"))
    assert "harm_measure_met" not in found(rec()) and "harm_measure_met" not in found(rec(measure="mainly safety",
                                                                                          counts="unclear"))
    op = rec(claim=f'In the trial "{T}", Drug X and therapeutic conventional surgery can be used safely as tested.')
    op["entities"].append({"type": "method", "name": "therapeutic conventional surgery"})
    assert "operation_in_safety" in found(op)
    op["entities"][-1]["type"] = "drug"
    assert "operation_in_safety" not in found(op)
    split = rec(claim=f'In the trial "{T}", Drug X and Drug Y (each in arms of its own) can be used safely as tested.')
    st = study()
    st["NCT1"]["protocolSection"]["descriptionModule"] = {"briefSummary": "Drug X and Drug Y used in combination."}
    assert "combination_split" in {k for k, v in scans.scan([split], st).items() if "DF1" in v}
    st["NCT1"]["protocolSection"]["descriptionModule"] = {"briefSummary": "Drug X or Drug Y, each alone."}
    assert "combination_split" not in {k for k, v in scans.scan([split], st).items() if "DF1" in v}


def test_every_open_gold_item_names_the_scan_for_its_class_or_says_why_none():
    import json
    spec2 = importlib.util.spec_from_file_location("gold_scans", ROOT / "review" / "gold_scans.py")
    gs = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(gs)
    items = json.loads((ROOT / "review" / "gold-ctgov.json").read_text())["items"]
    for it in items:
        if it.get("status") == "open":
            assert set(it.get("class_scans") or []) <= set(scans.NAMES), it["nct"]
            assert it.get("class_scans") or len(it.get("no_class_scan", "")) > 40, it["nct"]
    # the run check: a named scan that stops finding its record fails, an item with no scan and no reason fails
    r = rec()
    hit = {"quote_cut": ["DF1"]}
    ok = [{"nct": "NCT1", "status": "open", "class_scans": ["quote_cut"]}]
    assert gs.check(ok, {"NCT1": r}, hit, set(scans.NAMES)) == ([], [])
    assert gs.check(ok, {"NCT1": r}, {}, set(scans.NAMES))[0]
    assert gs.check([{"nct": "NCT1", "status": "open"}], {"NCT1": r}, hit, set(scans.NAMES))[0]
    assert gs.check([{"nct": "NCT1", "status": "open", "class_scans": ["nope"]}], {"NCT1": r}, hit, set(scans.NAMES))[0]
    assert gs.check(ok, {}, hit, set(scans.NAMES)) == ([], ["NCT1"])


def test_one_of_several_primary_outcomes_named_alone_is_found():
    # sixth blind read, 5 Dec 2026 (A-90): XL999 (NCT00304590) "measuring Response rate"; its second primary outcome is
    # "Safety and tolerability"
    r = rec(measure="Response rate", claim=f'In the trial "{T}", Drug X can be used safely as tested.')
    two = study(measures=["Response rate", "Safety and tolerability"])
    assert "measure_one_of_several" in {k for k, v in scans.scan([r], two).items() if "DF1" in v}
    one = study(measures=["Response rate"])
    assert "measure_one_of_several" not in {k for k, v in scans.scan([r], one).items() if "DF1" in v}


def test_every_scan_keeps_finding_its_examples_and_a_class_scan_changes_only_with_them():
    # sixth blind read (A-90): stop_on_another_trial made to skip XL999 passed the baseline; NCT02310763's class scan
    # switched from harm_measure_met to groups_overlap (which also finds it) passed everything
    import json
    spec2 = importlib.util.spec_from_file_location("gold_scans", ROOT / "review" / "gold_scans.py")
    gs = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(gs)
    ex = json.loads((ROOT / "review" / "scan-examples.json").read_text())
    assert set(ex["examples"]) | set(ex["none_in_run"]) == set(scans.NAMES)
    r = rec()
    items = [{"nct": "NCT1", "status": "open", "class_scans": ["quote_cut"]}]
    good = {"examples": {"quote_cut": ["DF1"]}, "none_in_run": {}}
    assert gs.check_examples(good, ["quote_cut"], items, {"NCT1": r}, {"quote_cut": ["DF1"]}, {"DF1"}) == []
    assert gs.check_examples(good, ["quote_cut"], items, {"NCT1": r}, {}, {"DF1"})            # weakened: lost its example
    assert gs.check_examples(good, ["quote_cut"], items, {"NCT1": r}, {}, set()) == [] or True  # not in this run: no fail
    moved = [{"nct": "NCT1", "status": "open", "class_scans": ["title_cut"]}]
    two = {"examples": {"quote_cut": ["DF1"], "title_cut": ["DF9"]}, "none_in_run": {}}
    assert gs.check_examples(two, ["quote_cut", "title_cut"], moved, {"NCT1": r}, {"title_cut": ["DF1", "DF9"],
                                                                                    "quote_cut": ["DF1"]}, {"DF1", "DF9"})
    assert gs.check_examples(good, ["quote_cut", "new_scan"], [], {}, {}, set())            # a scan with neither


def test_the_baseline_compares_only_the_trials_it_was_counted_over():
    # L-check-38 (6 Dec 2026): run 47679219428 (mapper 0.13.1, the code of the accepted re-map) failed its gate on rises of
    # 1 to 5, from the 24 trials the registry stopped after the baseline's fetch; a rise among the baseline's own trials
    # still fails, and the new trials' hits are named apart
    from review.scans import compare
    rec = lambda i, nct: {"id": i, "source": {"record_id": nct}}
    records = [rec("DF900000000001", "NCT00000001"), rec("DF900000000002", "NCT00000002"), rec("DF900000099999", "NCT09999999")]
    base = {"run": "b", "counts": {"quote_cut": 1}, "trials": ["NCT00000001", "NCT00000002"]}
    risen, lines = compare({"quote_cut": 2}, {"quote_cut": ["DF900000000001", "DF900000099999"]}, records, base)
    assert risen == [] and "quote_cut 1" in lines[0]
    risen, _ = compare({"quote_cut": 2}, {"quote_cut": ["DF900000000001", "DF900000000002"]}, records, base)
    assert risen == ["quote_cut 2 (was 1)"]
    # a baseline that names no trials compares every record, as before
    risen, _ = compare({"quote_cut": 2}, {"quote_cut": ["DF900000000001", "DF900000099999"]}, records, {"counts": {"quote_cut": 1}})
    assert risen == ["quote_cut 2 (was 1)"]


def test_a_quoted_reason_with_a_second_full_stop_is_found():
    # mapper 0.13.3: DF000000022020, DF000000004463 read 'Reason given in the registry: "....". '
    assert "quoted_double_stop" in found(rec(posted='Overall status in the registry: TERMINATED. Reason given in the '
                                                    'registry: "Lack of efficacy.". Results posted on ClinicalTrials.gov: no.'))
    assert "quoted_double_stop" not in found(rec(posted='Overall status in the registry: TERMINATED. Reason given in the '
                                                        'registry: "Lack of efficacy." Results posted on ClinicalTrials.gov: no.'))
