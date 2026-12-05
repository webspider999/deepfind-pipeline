"""review/known_problems.py: the classes listed in the store's known-problems.json (5 Dec 2026). Made-up records shaped
like issued ones; the real cases are in comments."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "review"))
import known_problems as kp  # noqa: E402


def study(nct, why, names=(), arms=None):
    ai = {"interventions": [{"name": n} for n in names]}
    if arms:
        ai["armGroups"] = arms
    return {"protocolSection": {"identificationModule": {"nctId": nct}, "statusModule": {"whyStopped": why},
                                "armsInterventionsModule": ai, "designModule": {}, "outcomesModule": {}}}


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
    assert kp.c_programme(rec("NCT1", text), ctx)
    assert not kp.c_programme(rec("NCT3", "Lack of efficacy"), ctx)          # 122 trials say it: says nothing about whose
    assert not kp.c_programme(rec("NCT1", text, counts="unclear"), ctx)       # only records that count against are listed
    # "Development of XL999 was stopped" (NCT00277316) names the programme itself
    assert kp.c_programme(rec("NCT9", "Development of XL999 was stopped due to cardiac toxicities"), kp.Ctx({}))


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
