"""review/known_problems.py: the classes listed in the store's known-problems.json (5 Dec 2026). Made-up records shaped
like issued ones; the real cases are in comments."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "review"))
import known_problems as kp  # noqa: E402


def study(nct, why, names=(), arms=None, org="Org", ended="2008-12", status="TERMINATED", outcomes=None):
    ai = {"interventions": [{"name": n} for n in names]}
    if arms:
        ai["armGroups"] = arms
    return {"protocolSection": {"identificationModule": {"nctId": nct, "organization": {"fullName": org}},
                                "statusModule": {"whyStopped": why, "overallStatus": status,
                                                 "completionDateStruct": {"date": ended}},
                                "armsInterventionsModule": ai, "designModule": {}, "outcomesModule": outcomes or {}}}


def rec(nct, why, summary='A trial, "T", was terminated; reason given: "x", read by a classifier as lack of efficacy.',
        claim='In the trial "T", D shows a benefit.', counts="yes", outcome="", labels=None):
    ol = {"whyStopped": why}
    ol.update(labels or {})
    return {"id": "DF000000000389", "summary": summary, "claim": claim, "counts_against_claim": counts,
            "stop_reasons": ["Safety and Side Effects"], "outcome": {"description": outcome},
            "source": {"record_id": nct, "original_labels": ol}}


def test_a_programme_stop_shared_by_trials_of_one_drug_is_flagged_and_a_common_reason_is_not():
    # TAK-559 (NCT00762957, "TAK-559 and metformin"; NCT00762112, TAK-559): one hepatic signal stopped the programme
    text = "Hepatic Safety Signal Identified."
    ctx = kp.Ctx({"NCT1": study("NCT1", text, ["TAK-559 and metformin"]), "NCT2": study("NCT2", text, ["TAK-559"]),
                  "NCT3": study("NCT3", "Lack of efficacy", ["drugA"]), "NCT4": study("NCT4", "Lack of efficacy", ["drugA"])})
    # the claim names the drug tested, as the real records' claims do (A-92: the match reads the treatment the claim names)
    assert kp.c_programme(rec("NCT1", text, claim='In the trial "T", TAK-559 added to metformin can be used safely.'), ctx)
    assert not kp.c_programme(rec("NCT3", "Lack of efficacy"), ctx)          # 122 trials say it: says nothing about whose
    assert not kp.c_programme(rec("NCT1", text, counts="unclear"), ctx)       # only records that count against are listed
    # "Development of XL999 was stopped" (NCT00277316) names the programme itself
    assert kp.c_programme(rec("NCT9", "Development of XL999 was stopped due to cardiac toxicities"), kp.Ctx({}))


def test_one_sponsors_drug_stopped_twice_in_months_is_one_decision_whatever_the_words():
    # seventh blind read (A-91): ancrod (NCT00141011, NCT00300196), both "Futility", one sponsor, both ended 2008-12; left
    # out because "Futility" alone is common. Made-up names and dates.
    ctx = kp.Ctx({"NCT1": study("NCT1", "Futility", ["drugx"], org="Neuro Co", ended="2008-12"),
                  "NCT2": study("NCT2", "Futility", ["drugx"], org="Neuro Co", ended="2008-11"),
                  # a common drug at a big centre, the other trial stopped for accrual: no shared decision (A-91 follow-up)
                  "NCT3": study("NCT3", "Toxicity", ["cisplatin", "drugy"], org="Big Centre", ended="2014-02"),
                  "NCT4": study("NCT4", "Slow accrual", ["cisplatin"], org="Big Centre", ended="2013-12"),
                  "NCT5": study("NCT5", "x", ["cisplatin"], org="A"), "NCT6": study("NCT6", "x", ["cisplatin"], org="B"),
                  "NCT7": study("NCT7", "x", ["cisplatin"], org="C"),
                  # the same drug's other trial stopped for running reasons: no shared decision
                  "NCT8": study("NCT8", "Lack of efficacy", ["drugz"], org="Z Co", ended="2010-01"),
                  "NCT9": study("NCT9", "Funding withdrawn", ["drugz"], org="Z Co", ended="2010-02"),
                  # rimonabant (NCT00603109, 2009-01): another organisation's trial stopped on health authorities' demands
                  "NCT10": study("NCT10", "Drug side effects", ["drugr"], org="Univ", ended="2009-01"),
                  "NCT11": study("NCT11", "Company decision taken in light of demands by certain national health "
                                 "authorities", ["drugr"], org="Pharma", ended="2009-04"),
                  # more than six months apart: not one decision
                  "NCT12": study("NCT12", "Futility", ["drugw"], org="W Co", ended="2008-01"),
                  "NCT13": study("NCT13", "Futility", ["drugw"], org="W Co", ended="2009-01")})
    claim = 'In the trial "T", {} shows a benefit.'
    assert kp.c_programme(rec("NCT1", "Futility", claim=claim.format("drugx")), ctx)
    assert not kp.c_programme(rec("NCT3", "Toxicity", claim=claim.format("drugy added to cisplatin")), ctx)
    assert not kp.c_programme(rec("NCT8", "Lack of efficacy", claim=claim.format("drugz")), ctx)
    assert kp.c_programme(rec("NCT10", "Drug side effects", claim=claim.format("drugr")), ctx)
    assert not kp.c_programme(rec("NCT12", "Futility", claim=claim.format("drugw")), ctx)


def test_the_two_classes_that_change_the_answer_say_so():
    # seventh blind read (A-91): dropping answer="unclear" passed every test
    for key in ("stop_may_rest_on_another_trial", "efficacy_claim_on_a_safety_only_trial"):
        assert kp.CLASSES[key]["answer"] == "unclear" and "answer is unclear, not yes" in kp.CLASSES[key]["says"]


def test_the_safety_only_class_matches_every_phrase_the_mapper_writes_and_only_trials_with_no_efficacy_measure():
    # seventh blind read (A-91): narrowing the class's phrase to "only safety)" passed every test; the phrases are the
    # mapper's own (`_claim`). A-91 follow-up: 12 of the first 15 registered efficacy as a secondary outcome (NCT00671112
    # "Response rate", NCT01103583 "efficacy of hydroxyurea"), so their stop may rest on their own result.
    from ctgov import mapper
    safety, pk = "Number of participants with adverse events", "Maximum plasma concentration (Cmax)"
    for primaries in ([safety], [safety, pk], [pk]):
        claim = mapper._claim("T", "drugx", primaries, ["Negative"], "yes")
        assert kp.SAFETY_ONLY_NOTE.search(claim), claim
        none = kp.Ctx({"NCT1": study("NCT1", "x", outcomes={"primaryOutcomes": [{"measure": m} for m in primaries]})})
        assert kp.c_safety_only(rec("NCT1", "x", claim=claim), none)
        some = kp.Ctx({"NCT1": study("NCT1", "x", outcomes={"primaryOutcomes": [{"measure": m} for m in primaries],
                                                             "secondaryOutcomes": [{"measure": "Overall response rate"}]})})
        assert not kp.c_safety_only(rec("NCT1", "x", claim=claim), some)


def test_mechanical_classes():
    r = rec("NCT1", "Interim analysis demonstrated the treatment was not effective",
            summary='A trial, "T", measuring Time to …, was terminated; reason given: "…the treatment was not effective", '
                    'read by a classifier as lack of efficacy.',
            claim="In the trial \"T\", D shows a benefit (this trial's primary outcomes measure only safety).")
    ctx = kp.Ctx({})
    assert kp.c_quote_cut(r, ctx) and kp.c_measure_cut(r, ctx) and kp.c_safety_only(r, ctx)
    # "(See Detailed)…" for "(See Detailed Description)" (NCT01549964): a character added inside the quotation marks
    alt = rec("NCT2", "Due to potential concerns about liver safety (See Detailed Description)",
              summary='A trial, "T", was terminated; reason given: "Due to potential concerns about liver safety (See Detailed)…", x.')
    assert kp.c_not_verbatim(alt, ctx) and not kp.c_not_verbatim(r, ctx)


def test_every_class_says_what_a_reader_may_get_wrong_and_where_it_comes_from():
    for key, c in kp.CLASSES.items():
        assert c["lesson"].startswith("L-") and c["kind"] in ("exact", "flagged") and len(c["says"]) > 40, key
    for key, (lesson, ids, says) in kp.NAMED.items():
        assert lesson.startswith("L-") and ids and all(i.startswith("DF0") for i in ids) and says, key


def test_the_eighth_reads_programme_cases():
    # A-92: stops naming the sponsor's decision in other words were missed (DF000000016976 NCT02882321, DF000000020468
    # NCT03884517, DF000000023378 NCT05694247); a short common reason matched trials of other drugs years apart
    # (DF000000006791 NCT00679029, "drug toxicity", through paclitaxel); trials giving no reason counted as matches
    # (DF000000021341, DF000000003008); an extension of earlier trials stopped for lack of efficacy was missed
    # (DF000000009507 NCT01061996, basiliximab maintenance). Made-up names and dates.
    for words in ("The study was terminated by the Sponsor for apparent lack of effectiveness.",
                  "Considering the safety risk, it is decided to terminate the test voluntarily",
                  "The study was voluntarily terminated by the sponsor following emerging safety findings",
                  "The programme was stopped"):
        assert kp.OUTSIDE.search(words), words
    ctx = kp.Ctx({
        "NCT1": study("NCT1", "drug toxicity", ["paclitaxel", "drugq"], org="Univ", ended="2010-11"),
        "NCT2": study("NCT2", "Drug toxicity", ["paclitaxel", "drugp"], org="Pharma", ended="2013-02"),
        **{f"NCT{9 + i}": study(f"NCT{9 + i}", "x", ["paclitaxel"], org=f"O{i}") for i in range(4)},
        "NCT3": study("NCT3", "Futility", ["drugs"], org="S Co", ended="2015-03"),
        "NCT4": study("NCT4", "", ["drugs"], org="S Co", ended="2015-02"),
        # a drug exactly three organisations test is still one sponsor's (A-92: SINGLE_SPONSOR 3 -> 1 passed every test)
        "NCT5": study("NCT5", "Lack of efficacy", ["drugt"], org="T Co", ended="2016-05"),
        "NCT6": study("NCT6", "Adverse events seen", ["drugt"], org="T Co", ended="2016-03"),
        "NCT7": study("NCT7", "x", ["drugt"], org="U"), "NCT8": study("NCT8", "x", ["drugt"], org="V")})
    claim = 'In the trial "T", {} shows a benefit.'
    assert not kp.c_programme(rec("NCT1", "drug toxicity", claim=claim.format("drugq added to paclitaxel")), ctx)
    assert not kp.c_programme(rec("NCT3", "Futility", claim=claim.format("drugs")), ctx)
    assert kp.c_programme(rec("NCT5", "Lack of efficacy", claim=claim.format("drugt")), ctx)
    ext = {"protocolSection": {"identificationModule": {"nctId": "NCT20", "organization": {"fullName": "C"},
                                                        "briefTitle": "Drug B maintenance in subjects who completed "
                                                                      "previous drug B studies"},
                               "statusModule": {"whyStopped": "lack of efficacy", "overallStatus": "TERMINATED"},
                               "armsInterventionsModule": {"interventions": [{"name": "drugb"}]}, "designModule": {},
                               "outcomesModule": {}}}
    r = rec("NCT20", "lack of efficacy", claim=claim.format("drugb"))
    r["stop_reasons"] = ["Negative"]
    assert kp.c_programme(r, kp.Ctx({"NCT20": ext}))


def test_the_operation_class_needs_a_drug_beside_the_operation_and_a_stop_that_does_not_name_it():
    # A-92: DF000000002038 (NCT00297193) tests a transplant alone; DF000000003687 (NCT00402883) stopped on
    # "bevacizumab and chemoradiotherapy toxicity". Made-up names.
    claim = 'In the trial "T", {} can be used safely.'
    def r_(front, why, ents):
        x = rec("NCT1", why, claim=claim.format(front))
        x["entities"] = ents
        return x
    surg = {"type": "method", "name": "conventional surgery"}
    drug = {"type": "drug", "name": "drugx"}
    assert kp.c_operation(r_("drugx and conventional surgery", "Toxicity of drugx", [surg, drug]), kp.Ctx({}))
    assert not kp.c_operation(r_("conventional surgery", "Toxicity", [surg]), kp.Ctx({}))
    assert not kp.c_operation(r_("drugx and conventional surgery", "drugx and radiotherapy toxicity", [surg, drug]),
                              kp.Ctx({}))


def test_no_class_quotes_another_trials_words():
    # A-92: "Incidence of Grade 3-4 Esophagitis" and "gemcitabine, cisplatin and therapeutic conventional surgery" showed on
    # the pages of other trials, where a model may take them for that trial's
    for key, c in kp.CLASSES.items():
        assert not re.search(r"NCT\d{8}|Esophagitis|gemcitabine|lopinavir", c["says"]), key


def test_every_open_gold_item_stays_until_it_is_closed():
    # A-92: deleting an open gold item (NCT00420355) passed every test and gold_scans; an item leaves the open list only by
    # being closed (status changed), never by being deleted
    import json, os
    g = json.load(open(os.path.join(os.path.dirname(__file__), "..", "review", "gold-ctgov.json"), encoding="utf-8"))
    ncts = {i["nct"] for i in g["items"]}
    for n in ("NCT00082212 NCT00102791 NCT00120289 NCT00277316 NCT00300885 NCT00420355 NCT00526890 NCT00550498 "
              "NCT00562016 NCT00762684 NCT00762957 NCT00890097 NCT00900549 NCT00905398 NCT00930020 NCT00991887 "
              "NCT01032915 NCT01230827 NCT01319539 NCT01416181 NCT01601873 NCT01611662 NCT01640249 NCT02310763 "
              "NCT02510911 NCT02952586 NCT03030131 NCT03387267").split():
        assert n in ncts, n
