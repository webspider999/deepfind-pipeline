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


def test_a_stop_is_listed_on_what_its_own_reason_names_never_on_other_trials_stopped_alike():
    # A-93 (6 Dec 2026, a blind read with the registry entries open) overrode A-91 and A-92: trials of one drug stopped
    # alike (ancrod NCT00141011/NCT00300196 "Futility"; TAK-559 "Hepatic Safety Signal Identified."; XL999) were each
    # stopped on their own data among the rest, and reading the other as the evidence left it counting nowhere; matches
    # through a background drug (cyclophosphamide, docetaxel) or another disease's trial were wrong. Made-up names.
    ctx = kp.Ctx({"NCT1": study("NCT1", "Futility", ["drugx"], org="Neuro Co", ended="2008-12"),
                  "NCT2": study("NCT2", "Futility", ["drugx"], org="Neuro Co", ended="2008-11")})
    claim = 'In the trial "T", {} shows a benefit.'
    assert not kp.c_programme(rec("NCT1", "Futility", claim=claim.format("drugx")), ctx)
    assert not kp.c_programme(rec("NCT1", "Hepatic Safety Signal Identified.", claim=claim.format("drugx")), ctx)
    # what the reason itself names beyond the trial is listed
    for words in ("The programme was stopped", "Development of drugx was discontinued",
                  "LTS15823 was stopped after protocol specified interim analysis for futility of the parent EFC15392 study",
                  "Sponsor decision based on results of other studies",
                  "Company decision taken in light of demands by certain national health authorities"):
        assert kp.c_programme(rec("NCT9", words), kp.Ctx({})), words
    # who stopped it is not on what (A-93: IACS-010759, CorNeat KPro, BAT8003), and the trial's own committee, analysis,
    # data or part are its own (ravulizumab's IDMC, SABRE's "data collected", AFFINITY's Part 1); its people alone no longer
    # make a named development stop its own (Web, 6 Dec 2026: XL999's "subjects", see the test below)
    for words in ("The study was terminated by the Sponsor for apparent lack of effectiveness.",
                  "Considering the safety risk, it is decided to terminate the test voluntarily",
                  "The study was voluntarily terminated by the sponsor following emerging safety findings",
                  "The IDMC recommended the study be discontinued due to lack of efficacy",
                  "Based on data collected, the combination appeared to be poorly tolerated",
                  "Part 1 of the study did not meet its primary endpoint; the programme was stopped"):
        assert not kp.c_programme(rec("NCT9", words), kp.Ctx({})), words
    # the trial's own acronym or study code is the trial itself (A-93: PASSPORT, 251PP301)
    own = study("NCT9", "x", ["drugx"])
    own["protocolSection"]["identificationModule"].update(acronym="PASTEST", orgStudyIdInfo={"id": "251TT301"})
    assert not kp.c_programme(rec("NCT9", "251TT301 (PASTEST) primary endpoint was not met; development stopped"),
                              kp.Ctx({"NCT9": own}))
    assert not kp.c_programme(rec("NCT9", "The programme was stopped", counts="unclear"), kp.Ctx({}))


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
    for key, (lesson, ids, says, found_by, answer) in kp.NAMED.items():
        assert lesson.startswith("L-") and ids and all(i.startswith("DF0") for i in ids) and says, key
        # the store's vocabulary (tools/check_store.py FOUND_BY); an answer only with the store's words for it
        assert found_by in ("read by a person or a blind read", "read by the model check"), key
        assert answer in (None, "unclear") and (answer is None or "the record's answer is unclear, not yes" in says), key


def test_an_extension_stopped_for_lack_of_efficacy_is_listed_unless_its_reason_names_its_own_part():
    # A-92: DF000000009507 (NCT01061996, basiliximab maintenance "in subjects who completed previous basiliximab studies");
    # A-93: AFFINITY's "Part 1 did not meet" is the trial's own randomised part. Made-up names.
    ext = {"protocolSection": {"identificationModule": {"nctId": "NCT20", "organization": {"fullName": "C"},
                                                        "briefTitle": "Drug B maintenance in subjects who completed "
                                                                      "previous drug B studies"},
                               "statusModule": {"whyStopped": "lack of efficacy", "overallStatus": "TERMINATED"},
                               "armsInterventionsModule": {"interventions": [{"name": "drugb"}]}, "designModule": {},
                               "outcomesModule": {}}}
    claim = 'In the trial "T", {} shows a benefit.'
    r = rec("NCT20", "lack of efficacy", claim=claim.format("drugb"))
    r["stop_reasons"] = ["Negative"]
    assert kp.c_programme(r, kp.Ctx({"NCT20": ext}))
    r2 = rec("NCT20", "Part 1 did not meet its primary endpoint", claim=claim.format("drugb"))
    r2["stop_reasons"] = ["Negative"]
    assert not kp.c_programme(r2, kp.Ctx({"NCT20": ext}))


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


def test_a_development_stop_is_outside_unless_the_trials_own_committee_or_data_is_named():
    # Web, 6 Dec 2026 ("Trial's own unless it says otherwise"); NCT00277316 (DF000000001747): "Development of XL999 was
    # stopped due to cardiac toxicities in the subjects" names the drug's development stopped; "the subjects" does not show
    # whose data the decision rested on. The same trial's own stop with its own people stays its own.
    rec = lambda w: {"counts_against_claim": "yes", "source": {"original_labels": {"whyStopped": w}}}
    assert kp.stated_outside(rec("Development of XL999 was stopped due to cardiac toxicities in the subjects"))
    assert not kp.stated_outside(rec("Study was terminated due to cardiac toxicities in the subjects"))
    assert not kp.stated_outside(rec("The DSMB recommended stopping; development of X was halted"))


def test_the_plural_class_reads_every_singular_verb_the_claims_use():
    # A-95, 6 Dec 2026: the class says "a singular verb" but its scan read only " meets this trial", so DF000000006597
    # (NCT00671112, "Everolimus and Bortezomib shows a benefit") and four more went unlisted
    ctx = kp.Ctx({})
    for verb in ("shows a benefit (this trial's primary outcomes measure only safety).",
                 "meets this trial's primary outcome: Response."):
        assert kp.c_plural(rec("NCT1", "x", claim=f'In the trial "T", Everolimus and Bortezomib {verb}'), ctx), verb
        assert kp.c_plural(rec("NCT1", "x", claim=f'In the trial "T", A, B and C {verb}'), ctx), verb
        assert not kp.c_plural(rec("NCT1", "x", claim=f'In the trial "T", Everolimus {verb}'), ctx), verb
        assert not kp.c_plural(rec("NCT1", "x", claim=f'In the trial "T", the combination of A and B {verb}'), ctx), verb
    # a plural verb is not this class's: "can be used safely" reads for one treatment or several alike
    assert not kp.c_plural(rec("NCT1", "x", claim='In the trial "T", A and B can be used safely as tested.'), ctx)
    # every singular verb the issued claims use is one the class reads (the claims' templates: meets, shows)
    assert kp.SINGULAR.pattern == r" (meets this|shows a benefit)"


def test_what_a_check_held_stays_listed_when_a_later_run_passed_it():
    # L-ctgov-74: the gate under brief v5.1 held DF000000014454 (NCT02125266) and DF000000014842 (NCT02361814) on grounds
    # brief v5.2 did not change, and v5.2 passed them; A-94 and A-95 read DF000000012514, 6791 and 15230 (L-ctgov-75)
    named = {i for (_, ids, _, _, _) in kp.NAMED.values() for i in ids}
    assert {"DF000000014454", "DF000000014842", "DF000000012514", "DF000000006791", "DF000000015230"} <= named


def test_a114_development_stop_and_fixed_backbones_are_listed_by_name():
    # A-114 (8 Dec 2026), read again against the registry on 11 Dec 2026: the fasiglifam (TAK-875) records' stop reasons
    # send the reader to the Detailed Description, which says Takeda ended the drug's development (NCT01549964,
    # NCT01609582, NCT01647542); four claims name a fixed-dose backbone as tested
    lesson, ids, says, found_by, answer = kp.NAMED["stop_points_to_the_drugs_development_ended"]
    assert ids == ["DF000000011835", "DF000000012223", "DF000000012320"] and answer == "unclear"
    assert "so the record's answer is unclear, not yes" in says
    assert kp.NAMED["dose_escalated_for_one_of_the_drugs_named"][1] == ["DF000000007858", "DF000000010671", "DF000000015909",
                                                                   "DF000000019304"]


def test_a_stop_reason_pointing_to_the_detailed_description_is_read_with_it():
    # A-114 (8 Dec 2026), NCT01609582 and its two fasiglifam siblings: "Due to potential concerns about liver safety (See
    # Detailed Description)", whose Detailed Description ends with the sponsor ending the drug's development. Test text.
    rec = {"counts_against_claim": "yes", "source": {"original_labels": {"whyStopped": "Safety concerns (See Detailed Description)"}}}
    study = lambda dd: {"protocolSection": {"identificationModule": {}, "descriptionModule": {"detailedDescription": dd}}}
    plan = "The drug being tested in this study is Drug Q.\n\nParticipants take one tablet a day."
    ended = plan + ("\n\nDue to safety concerns, the benefits of Drug Q do not outweigh its risks.\n\nFor this reason, the "
                    "sponsor has decided to terminate the development of Drug Q.")
    got = kp.stated_outside(rec, study(ended))
    assert got and "sends the reader to the registry's Detailed Description" in got
    # the protocol paragraphs ("in this study") are not read as the trial's own evidence: only the stop's paragraphs are
    assert "in this study" not in kp.described_stop(study(ended))
    # no pointer: the description is not read; a description naming the trial's own committee keeps the stop its own
    assert kp.stated_outside({**rec, "source": {"original_labels": {"whyStopped": "Safety concerns"}}}, study(ended)) is None
    own = plan + "\n\nThe DSMB recommended stopping the study; the sponsor terminated the development of Drug Q."
    assert kp.stated_outside(rec, study(own)) is None


def test_a_named_record_whose_new_version_gives_the_answer_leaves_the_class():
    # 11 Dec 2026: a named class lists by ID; a record whose current version already carries the class's answer is not
    # listed again (main() keeps the move in left_with_a_new_version)
    import inspect
    src = inspect.getsource(kp.main)
    assert 'current.get(i, {}).get("counts_against_claim") == answer' in src


def test_the_cut_outcome_class_says_only_what_holds_for_every_record_it_lists():
    # L-day19-6 (19 Dec 2026, Web: "You know it's false?"): measure_cut said "the claim and the registry give it whole",
    # false for 10 of its 69 records (e.g. DF000000003202, DF000000020953): a safety-only record's claim names no
    # outcome at all. The sentence now names only the registry entry, which gives the outcome whole for every listing.
    says = kp.CLASSES["measure_cut"]["says"]
    assert "the claim" not in says
    assert "registry entry gives it whole" in says


def test_no_class_sentence_needs_deepfinds_internal_field_names():
    # 20 Dec 2026, blind test of the Claude Code plugin: stop_reason_quote_cut sent readers to
    # "source.original_labels.whyStopped", a field name the connector never shows; the full reason is in the outcome
    import re
    for name, c in kp.CLASSES.items():
        assert not re.search(r"\b[a-z]+\.[a-z_]+\.[A-Za-z_]+\b|original_labels|whyStopped", c["says"]), name


def test_a_record_of_another_source_is_counted_as_issued_and_checked_by_no_trial_class(tmp_path):
    # 20 Dec 2026, step 3 (L-store-null-1): the first Null Registry issue stopped here, "the run holds no registry entry
    # for 30 issued records"; and the file must not let "not listed" read as "no problem" for records no class checks
    import gzip
    import json
    import subprocess
    root = Path(__file__).resolve().parents[1]
    fmt = root.parent / "negative-result-record"
    nr = json.loads((fmt / "examples" / "software-dead-end.json").read_text()) if fmt.is_dir() else {
        "id": "DF000000045591", "source": {"name": "Null Registry", "record_id": "nr:sha256:" + "a" * 64},
        "claim": "It is possible to x.", "counts_against_claim": "yes", "version": 1}
    nr["id"], nr["version"] = "DF000000045591", 1
    (tmp_path / "store" / "records" / "0000000").mkdir(parents=True)
    (tmp_path / "store" / "records" / "0000000" / "DF000000045591.json").write_text(json.dumps(nr))
    (tmp_path / "run" / "ctgov").mkdir(parents=True)
    with gzip.open(tmp_path / "run" / "ctgov" / "studies.jsonl.gz", "wt") as fh:
        fh.write("")
    out = tmp_path / "kp.json"
    p = subprocess.run([sys.executable, "-I", str(root / "review" / "known_problems.py"), "--store", str(tmp_path / "store"),
                        "--run", str(tmp_path / "run"), "--out", str(out)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    doc = json.loads(out.read_text())
    assert doc["issued"] == 1 and not any("DF000000045591" in c["ids"] for c in doc["classes"].values())
    assert "1 issued records of other sources (Null Registry) are checked by none of them" in doc["about"]
