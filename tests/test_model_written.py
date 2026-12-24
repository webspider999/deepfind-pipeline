"""The scans and packets on records a model writes from the registry entry (23 Dec 2026, L-writer-1, -6 and -9). The
mapper's wording was all they knew: they blocked 18 of the first 23, every one falsely. The texts are the real cases'."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "review" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, m)
    spec.loader.exec_module(m)
    return m


known_problems = load("known_problems")
scans, packets = load("scans"), load("packets")
WRITER = {"model": "claude-opus-5-6", "prompt_version": "x", "evidence_location": "x"}


def rec(why="Lack of Efficacy", outcome="", n=219, reasons=("Negative",), written=True, nct="NCT1", counts="yes"):
    r = {"id": "DF1", "counts_against_claim": counts, "stop_reasons": list(reasons),
         "summary": "In a phase 3 trial, drug X was tested against placebo in heart disease; it was stopped.",
         "claim": "Drug X slows heart disease more than placebo.", "outcome": {"description": f'Terminated. Reason given in the registry: "{why}" ' + outcome},
         "entities": [{"type": "condition", "name": "Heart Disease"}, {"type": "drug", "name": "Drug X"}],
         "tested_on": {"description": "People with heart disease.", "sample_size": n},
         "transferability": {"does_not_apply_when": "One dose."},
         "source": {"name": "ClinicalTrials.gov", "record_id": nct,
                    "original_labels": {"whyStopped": why, "hasResults": True, "phases": ["PHASE3"]}}}
    if written:
        r["extraction"] = WRITER
    return r


def found(r, studies=None):
    return {k for k, v in scans.scan([r], studies).items() if r["id"] in v}


def test_a_posted_result_in_the_writers_words_is_shown():
    shown = "Posted primary result, mean change in ADAS-cog+: lornoxicam -0.05 (n=93), placebo -0.89 (n=98)."   # NCT01117948
    assert "results_not_shown" not in found(rec(outcome=shown))
    assert "results_not_shown" in found(rec(outcome="Results are posted on ClinicalTrials.gov."))
    assert "results_not_shown" in found(rec(outcome="Posted primary results favoured neither group (n=93)."))   # no value


def test_two_outcomes_in_one_record_are_not_added_up():
    # NCT01712074 (186 enrolled): the same people in two outcomes
    two = ("Posted primary result, change in ADAS-cog13: PF-05212377 0.111 (n=78), placebo -0.584 (n=86); p=0.4256. "
           "Neuropsychiatric symptoms: PF-05212377 -3.990 (n=78), placebo -6.184 (n=87); p=0.2027. More is worse.")
    assert "groups_overlap" not in found(rec(outcome=two, n=186))
    assert "groups_overlap" in found(rec(outcome="Posted: A 1 (n=80), B 2 (n=78), C 3 (n=76); p=0.5. More is worse.", n=121))
    assert "groups_overlap" in found(rec(outcome="Posted: A 1 (n=1,430), B 2 (n=1,406).", n=2000))              # thousands
    # NCT04237116, a mapper record: "(n=4,2)" is a row's two groups, not a number
    assert "groups_overlap" not in found(rec(outcome='row "Week 12 (n=4,200)"): A (n=7): 0.8; B (n=3): 13.4.', n=10, written=False))


def test_a_stop_said_not_to_rest_on_safety_is_not_unread_harm():
    # NCT02477800; NCT01198002 "Terminated not based on safety concerns, but due to insufficient efficacy."
    assert "harm_unread" not in found(rec(why="Study was discontinued based on futility analysis done and not based on safety concerns."))
    assert "harm_unread" in found(rec(why="Study was discontinued based on safety concerns and futility."))


def test_a_stop_for_an_imbalance_that_names_no_side_is_found():
    # NCT00679627, galantamine: 33 deaths on the drug, 56 on placebo; the old record counted it against the drug
    why = "Due to a pre-specified imbalance of deaths between treatment groups, the DSMB recommended early termination of the trial"
    assert "harm_side_unstated" in found(rec(why=why, reasons=["Safety and Side Effects"]))
    assert "harm_side_unstated" in found(rec(why="Male subjects were terminated due to an imbalance in prostate cancer events",
                                             reasons=["Safety and Side Effects"]))                              # NCT00704847
    assert "harm_side_unstated" not in found(rec(why=why, reasons=["No Context"], counts="unclear"))
    for told in ("Imbalance in the efficacy and safety endpoints between treatment arms in favor of comparator",  # NCT02556203
                 "Imbalance of deaths, with more on the study drug", "An imbalance of deaths in the active group"):
        assert "harm_side_unstated" not in found(rec(why=told, reasons=["Safety and Side Effects"]))


def study(title, summary="", allocation="RANDOMIZED"):
    return {"NCT1": {"protocolSection": {"identificationModule": {"nctId": "NCT1", "officialTitle": title},
                                         "descriptionModule": {"briefSummary": summary},
                                         "designModule": {"designInfo": {"allocation": allocation}}}}}


def test_a_trials_own_extension_phase_is_not_an_extension_of_another_trial():
    own = [("A Placebo-Controlled, Double-Blind 24 Month Study With an Open-Label Extension Phase", ""),           # NCT02956486
           ("A Phase II Placebo-Controlled Study", "An optional 96-week open-label extension period was available to "
            "participants who completed the double-blind treatment period")]                                        # NCT03289143
    for t, s in own:
        assert "stop_on_another_trial" not in found(rec(), study(t, s))
    other = [("Open Label Extension Study of Drug X", "patients who have completed the Phase 3 trial", "NA"),      # NCT02916056
             ("A Blinded Long-term Extension Study in Subjects Who Have Completed the X_301 Study", "", "RANDOMIZED"),
             ("Extension Study of Drug X With an Open-Label Extension Phase", "", "RANDOMIZED"),
             ("Study of Drug X With an Open-Label Extension Phase", "", "NON_RANDOMIZED")]
    for t, s, a in other:
        assert "stop_on_another_trial" in found(rec(), study(t, s, a)), t


def outcome(title, kind, rows):
    return {"type": kind, "title": title, "classes": [{"categories": [{"measurements": [{"value": v} for v in r]}]} for r in rows]}


def test_the_checker_sees_every_result_and_trial_a_written_record_cites():
    # NCT01852110 cites its fourth primary outcome, NCT02477800 its sister trial; the checker saw only the first result
    st = {"protocolSection": {}, "resultsSection": {"outcomeMeasuresModule": {"outcomeMeasures": [
        outcome("ADAS", "PRIMARY", [["0.39", "0.21"]]), outcome("Any event", "PRIMARY", [["83", "71"]]),
        outcome("Stopped the drug", "PRIMARY", [["19", "7"]])]}}}
    sister = {"protocolSection": {"identificationModule": {"nctId": "NCT02484547", "briefTitle": "302"},
                                  "statusModule": {"whyStopped": "futility"}}}
    r = rec(outcome="ADAS: X 0.39 (n=9), placebo 0.21 (n=9). Stopped the drug: X 19 (n=9), placebo 7 (n=9). See NCT02484547.")
    c = packets.cited(r, st, {"NCT02484547": sister})
    assert [o["title"] for o in c["otherResultsTheRecordCites"]] == ["Stopped the drug"]
    assert c["otherTrialsTheRecordNames"]["NCT02484547"]["whyStopped"] == "futility"
    assert packets.cited(rec(outcome="ADAS: X 0.39 (n=9), placebo 0.21 (n=9)."), st, {}) == {}


def test_a_dose_studied_is_not_a_death_and_a_denied_safety_stop_is_not_harm():
    # NCT03289143 "at any of the doses studied" was read as "died"; NCT02477800
    kp = load("known_problems")
    check = kp.CLASSES["harm_read_as_lack_of_efficacy_only"]["check"]
    assert not check(rec(why="did not show any evidence of clinical efficacy at any of the doses studied"), kp.Ctx({}))
    assert not check(rec(why="discontinued based on futility analysis done and not based on safety concerns"), kp.Ctx({}))
    assert check(rec(why="Lack of efficacy, and two patients died"), kp.Ctx({}))
    assert check(rec(why="Futility, and safety concerns"), kp.Ctx({}))


def test_a_written_records_maker_is_its_model_and_instructions():
    issue = load("issue")
    r = rec()
    r["source"]["changes"] = "Written into this format by an AI model (Claude Opus 5.6) for DeepFind."
    assert issue.maker(r) == "written by claude-opus-5-6 for DeepFind, instructions x"
    r["source"]["changes"] = "Rewritten by the DeepFind ClinicalTrials.gov mapper 0.13.4: claim"
    assert issue.maker(r) == "DeepFind ClinicalTrials.gov mapper 0.13.4"
    assert issue.maker(rec(written=False) | {"source": {"changes": "typed by hand"}}) is None


def _sizes(text, n, model="PARALLEL"):
    r = rec(outcome=text, n=n)
    r["source"]["record_id"] = "NCT1"
    st = {"NCT1": {"protocolSection": {"identificationModule": {"nctId": "NCT1"},
                                       "designModule": {"designInfo": {"interventionModel": model}}}}}
    return "groups_overlap" in {k for k, v in scans.scan([r], st).items() if v}


def test_the_same_people_in_several_results_of_a_finished_trial_are_not_added_up():
    # 24 Dec 2026, the 217 finished and stopped Alzheimer's trials: 22 false finds
    assert not _sizes("Posted primary result: grey matter -0.0887 (n=27) against -0.2793 (n=25), p=0.1695; frontal lobe "
                      "-0.1131 (n=27) against -0.3087 (n=25), p=0.1833.", 80)                                  # NCT00265148
    assert not _sizes("Posted primary result: 10 mg 0.35 (n=20), 25 mg 0.20 (n=19), 50 mg 0.26 (n=16), 25 mg twice daily "
                      "0.32 (n=18), all BI 409306 doses together 0.29 (n=73), placebo 0.27 (n=39).", 128)      # NCT02240693
    assert not _sizes("Posted primary result: levetiracetam -0.06 (n=22), placebo -0.14 (n=22).", 34, "CROSSOVER")   # NCT02002819


def test_more_people_analysed_than_the_record_says_took_part_is_still_found():
    # NCT05074498 (TB006): the record gave part 2's 129, the analysis also took in 12 people of part 1
    assert _sizes("Posted primary efficacy result: TB006 1000 mg 0.01 (n=67), placebo 0.35 (n=72).", 129)


def test_a_finished_trials_result_given_as_counts_or_an_effect_is_shown():
    for t in ("Posted primary result, number of people with agitation: valproate 25 of 153, placebo 29 of 160.",   # NCT00071721
              "Posted primary result, change in iADRS: 0.75 mg 1.68 (95% credible interval -0.375 to 3.771).",      # NCT05063539
              "The published paper reports the two primary outcomes over 18 months: 7.98 points with DHA."):        # NCT00440050
        assert known_problems.shows_results(t), t
    assert not known_problems.shows_results("Completed. The entry holds posted results; this record does not show them.")


def test_a_stop_that_names_this_trials_own_code_is_its_own_evidence():
    # NCT03444870 (GRADUATE I): the reason names "Graduate I&II (WN29922/WN39658)", and WN29922 is this trial
    w = "Decision to terminate development following results of a pre-planned analysis in Graduate I&II (WN29922/WN39658)."
    r = rec(why=w)
    r["source"]["record_id"] = "NCT1"
    st = {"NCT1": {"protocolSection": {
        "identificationModule": {"nctId": "NCT1", "orgStudyIdInfo": {"id": "WN29922"}, "briefTitle": "Study of X"},
        "descriptionModule": {"briefSummary": "Participants who completed the double-blind part may enter an open-label extension study."}}}}
    assert known_problems.outside_evidence(r, known_problems.Ctx(st)) is None
    st["NCT1"]["protocolSection"]["identificationModule"]["orgStudyIdInfo"]["id"] = "OTHER-1"
    assert known_problems.outside_evidence(r, known_problems.Ctx(st)) is not None


def test_the_checker_sees_the_harm_table_the_paper_and_what_only_the_full_text_holds():
    # 24 Dec 2026, the 217: varenicline NCT00744978 "Nausea was recorded in 17 of 60 people"; NCT02585934 cites p 0.2096
    st = {"protocolSection": {"identificationModule": {"nctId": "NCT1"}}, "resultsSection": {
        "outcomeMeasuresModule": {"outcomeMeasures": [
            outcome("ADAS-Cog", "PRIMARY", [["18.07", "18.49"]]),
            {**outcome("ADCS-ADL", "SECONDARY", [["1.1", "1.2"]]), "analyses": [{"pValue": "0.2096"}]}]},
        "adverseEventsModule": {"eventGroups": [{"id": "E0", "title": "Drug"}, {"id": "E1", "title": "Placebo"}],
                                "otherEvents": [{"term": "Nausea", "stats": [{"groupId": "E0", "numAffected": 17}, {"groupId": "E1", "numAffected": 2}]},
                                                {"term": "Fall", "stats": [{"groupId": "E0", "numAffected": 17}, {"groupId": "E1", "numAffected": 2}]}]}}}
    r = rec(outcome="ADAS-Cog 18.07 (n=53) against 18.49 (n=55). ADCS-ADL p=0.2096. Nausea in 17 of 60 and 2 of 59; the paper gives 0.777.")
    r["links"] = {"report": "https://pubmed.ncbi.nlm.nih.gov/123/"}
    b = packets.beyond_results(r, st, {"123": {"title": "T", "abstract": "No difference.", "notices": [{"citation": "Corr 2010"}]}})
    assert [e["term"] for e in b["adverseEvents"]["eventsTheRecordNames"]] == ["Nausea"]
    assert [o["title"] for o in b["otherAnalysesTheRecordCites"]] == ["ADCS-ADL"]
    assert b["publishedPaper"]["abstract"] == "No difference." and b["publishedPaper"]["notices"] == ["Corr 2010"]
    assert "0.777" in packets.not_visible(r, {**b, "firstPrimaryResult": st["resultsSection"]["outcomeMeasuresModule"]["outcomeMeasures"][0]})


def test_the_checker_sees_where_the_entry_says_quoted_words_and_who_could_join():
    # 24 Dec 2026, run 51589351773: two records were held for words that stand in the entry where the packet did not look:
    # NCT00762411 (the notes of another outcome) and NCT02569398 (the participant flow names the second trial)
    note = "LY450139 dosing stopped due to evidence of dose-dependent cognitive/functional worsening."
    st = {"protocolSection": {"identificationModule": {"nctId": "NCT1"}, "eligibilityModule": {"eligibilityCriteria": "Mild AD, MMSE 16 to 26"}},
          "resultsSection": {"outcomeMeasuresModule": {"outcomeMeasures": [{**outcome("ADAS-Cog", "PRIMARY", [["1", "2"]]), "description": note}]},
                             "participantFlowModule": {"preAssignmentDetails": "Stopped for liver enzymes in this study and NCT2."}}}
    r = rec(outcome='Dosing was stopped after "dose-dependent cognitive/functional worsening"; also "words the entry never uses".')
    b = packets.beyond_results(r, st, {})
    assert list(b["whereTheEntrySaysTheQuotedWords"]) == ["dose-dependent cognitive/functional worsening"]
    assert b["participantFlow"]["preAssignmentDetails"].endswith("NCT2.") and "MMSE" in b["whoCouldJoin"]
