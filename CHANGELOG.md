# Changelog

Every fix is logged here: the issue, the evidence, the change, the test that guards it, and the effect on a real run.

## 2027-01-02: a disputed answer can be issued as `unclear`, with the gate's objection on record (Web, 2 Jan 2027)

Three Alzheimer's papers (H04, H12 and PMC9957843 in `claude/loop/fix-the-69-held-1jan.md`) have a text the gate passed; it only
asks for `yes` where a separate reader says `unclear`. `issue.py --gate-settled` lets such a record through only when it says
`unclear`, the gate's one objection to exactly that text is the answer, and the file names who decided and why. The ledger's gate
line then says `settled` and keeps the objection. It can never turn an answer into `yes`, and it does not apply to corrections.
`gate.py` now keeps whether the answer was the only objection.
Guarded by `test_a_disputed_answer_is_issued_only_as_unclear_with_who_decided_and_the_gates_objection_kept`.

## 2026-12-29: a draft number is never given twice (L-store-2)

The connector numbered a deposit by the length of its queue. The queue of 19 to 26 Dec was lost with its workspace, so an empty
one would have given old numbers to new findings, and a queue with a gap gave a number twice. Numbering now follows the highest
number held, and starts after the 99 kept for the lost queue. Guarded by `test_a_draft_number_is_never_given_twice`.

## 2026-12-28: no Alzheimer's trial is left out for its topic (Web's rule; L-scope-1, L-scope-2)

On 24 Dec, 630 trials were left out as "not a treatment of Alzheimer's" (scans, carers, care, lab work); 555 of them are about
Alzheimer's or dementia, the other 75 are noise from the registry's search, which reads "App" as amyloid precursor protein.
- `review/scope/alzheimers.json`: one state and one reason for each of 2,718 trials. No allowed reason means "wrong topic".
- `review/scope_check.py`: fails on any other reason, on a trial in the registry that is in no list, on "not Alzheimer's" when
  the entry names it, and on a draft listed as Alzheimer's whose entry never does.
- `review/issue.py` refuses such a draft. No live record would be refused.
- `.github/workflows/scope.yml`: the same check against the registry every Monday.
Guarded by `tests/test_scope_check.py`, each rule tested on a case that breaks it.

## 2026-12-24, Day 24: the same tools read records of finished trials and their papers (L-fin-1 to -4)

217 drafts of Alzheimer's trials (78 finished with posted results, 139 from the rest of the registry). The scans flagged 44
things; 43 were read as false, 1 was real.
- `groups_overlap`: a written record also ends a result at a semicolon; pooled doses are not added to each dose (NCT02240693);
  a crossover trial has the same people in both groups (NCT02002819). It still finds NCT05074498 (TB006), which gave part 2's
  129 people for an analysis that also took in part 1: the real one, fixed in the draft.
- `results_not_shown` and its class: a primary result given as counts, an effect or the paper's figures is shown (NCT00071721).
- `stop_may_rest_on_another_trial`: a stop that names this trial's own code is its own evidence, also when the trial has an
  extension part (NCT03443973, NCT03444870, GRADUATE).
- `packets.py --papers`: the checker also sees the paper's abstract and corrections, the harm table, participant flow and
  results cited by a p-value; numbers that stand only in the paper's full text are named as such. After the paid check (run
  51589351773) it also shows who could join, the participant flow's own notes, and where the entry says words a record
  quotes: 2 of its 10 holds were for words the entry holds and the packet did not show (NCT00762411, NCT02569398).
- Tests: `tests/test_model_written.py` (7 new). Effect on run 48827860566 (30,369 records): no scan rose above its baseline.

## 2026-12-23, Day 23: the scans, the packets and the issue step read records a model writes (L-writer-1, -6, -9)

The first 23 records a model wrote from the registry entry (Claude Opus 5.6, Alzheimer's trials) passed the gate and a
blind read, and 18 were blocked by scans that knew only the mapper's wording; each block was read and none was right.
- `results_not_shown` and its class: a group's size beside its value is a shown result, not only "Posted result".
- `groups_overlap`: adds up one result at a time (NCT01712074 shows two outcomes in the same 186 people).
- `harm_unread` and `harm_read_as_lack_of_efficacy_only`: "not based on safety concerns" denies harm (NCT02477800); "died"
  is a whole word (NCT03289143: "at any of the doses studied" was read as a death).
- `stop_on_another_trial`: a randomised trial's own later extension phase is not an extension of another trial
  (NCT02956486, NCT03289143). An extension study of a trial people completed still is (NCT02916056).
- New scan `harm_side_unstated`: a stop counted as harm for an "imbalance" that does not say which group had more
  (NCT00679627, galantamine: 33 deaths on the drug, 56 on placebo). Finds 2 in run 48827860566, neither issued.
- `packets.py`: a record with `extraction` gets every posted result and sister trial it cites in its packet. Mapper
  packets are unchanged.
- `issue.py`: the ledger names a written record's maker by its model and its instructions' version.
Tests: `tests/test_model_written.py` (8). Effect on run 48827860566 (30,369 records), every changed record read:
harm_unread 40 to 32, stop_on_another_trial 51 to 42, harm_read_as_lack_of_efficacy_only 26 to 17, harm_side_unstated 0 to
2, no other scan changed; the 18 open gold items that have a scan are still found by it.

## 2026-12-20, Day 20: Null Registry mapper 0.7 (release gate C1 to C4, D1 to D3)

From the second page read and the strict blind read of 20 Dec 2026 (L-nullreg-12 to -17):
- First line: "In <setup>, trying to <goal>: “<the source's point, whole>” (<how sure>)." The setup leads unless the goal
  already names it (L-nullreg-14: "use CPython threads" with no GIL; L-nullreg-17: JavaScript, PyTorch). The point is
  quoted whole or without its bracketed aside, never spliced from first and last clauses (L-nullreg-12, 5 of 13 misled)
  and never cut short of the point (L-nullreg-13). When nothing fits 300 characters, the first line says the reason is
  in the record. On the 31 entries: 29 such first lines, 2 with the point quoted whole.
- transferability.notes by sentence: exceptions stay under does_not_apply_when; a fix becomes the source's `advice`
  (recommended_alternative, by source, from transferability.notes); a remark or caution is the author's note at the end
  of the outcome; where it applies goes with what it was tested on (C1: "avoids it", "Fix (utf8mb4) is universal",
  "may hide the bug without fixing it" were shown as exceptions). A part that refers back to the part before its ";"
  stays with it (C3, L-nullreg-15: "models without them are unaffected").
- Re-map of the 31 entries (run 50638611643's source): summary 30, transferability 21, advice 15, outcome 6, tested_on 3.
Tests: `tests/test_nullreg_mapper.py` test_v07_* and the 0.4 to 0.6 tests moved to 0.7's rules.

Read 1 of 0.7 (blind, 35 packets with 4 plants, all 4 caught: 2 wrong, 2 misleading): of the 31 real records 24 ok,
2 misleading, 5 unclear, every one in how the notes were split. Fixed in the same version before any issue: a part after
";" stands alone only when one side is a fix and it does not refer back ("plain useState/useReducer require new
references" stays with its contrast); a caution is the author's note, never an exception or advice ("not to rely on
it", "re-verify", "temporary"; "check your runtime" and "engine-specific" are no advice); an exception's "can require()"
is read; a common word opening the setup is lowercased ("In current evergreen browsers"). Tests
`test_v07_read1_*`.

## 2026-12-20, Day 20: FORRT mapper 0.8.2, named as issue.py reads a mapper (release gate F1)

"Rewritten into this format by the FORRT mapper 0.8.1" did not match issue.py's "DeepFind … mapper N", so issue.py would
have refused every FORRT run (L-forrt-issue-1, found 20 Dec while issuing the first Null Registry records). MAPPER is now
"DeepFind FORRT mapper 0.8.2"; nothing else in the output changes. No FORRT record is issued yet. Test:
`tests/test_forrt_mapper.py::test_the_mapper_names_itself_as_issue_py_reads_a_mapper`.

## 2026-12-20, Day 20: agent-eval, the routing and answer tests of the connector

Live tests in Web's claude.ai, 20 Dec 2026: Claude chose web search, PubMed and Clinical Trials over DeepFind for "Has
ancrod been tried for stroke?" and a sorafenib trial plan; named, it answered well but once said "a drug that worked
would never show up there", which no record supports. Web: no hallucinations, ever, and every question an autoresearcher
would ask should reach DeepFind where it holds the answer. New: `review/agent_eval.py` and the `agent-eval` workflow
(route: which tool a model picks, every tool loaded or only names shown; answer: answers from DeepFind's tools called for
real; grade: a separate grader lists every claim about DeepFind's records, with four planted fabrications it must catch;
cited IDs not in the tool results, and draft IDs, fail by code). 37 questions in `review/eval/questions.json`; the
competing tools' own descriptions in `review/eval/competitors.json`. Tests: `tests/test_agent_eval.py`.

## 2026-12-20, Day 20: known_problems.py reads only ClinicalTrials.gov records with its trial classes

Issuing the first Null Registry records into a scratch copy of the store stopped known_problems.py: "the run holds no
registry entry for 30 issued records" (L-store-null-1). Every class is a check on a trial and its registry entry, so the
classes now run on ClinicalTrials.gov records only; the other sources' records count as issued, and the file's `about`
says they are checked by none of the classes, so not being listed says nothing about them. The current store's file is
unchanged byte for byte. Test: `test_a_record_of_another_source_is_counted_as_issued_and_checked_by_no_trial_class`.

## 2026-12-20, Day 20: Null Registry mapper 0.6, from the strict blind read of step 3

The strict blind read of run 50633755262 (mapper 0.5; 2 agents, 4 plants, all caught) held 6 of 31 and the gate 2 more
(project doc claude/loop/audits/2026-12-20-nullreg-step3.md). Changes, each with a test from its real record:

- **The record names its mapper** (`source.changes` begins "Rewritten into this format by the DeepFind Null Registry
  mapper 0.6"). `review/issue.py` refused the run as "not one run of one mapper". Test:
  `test_v06_the_record_names_the_mapper_that_made_it`.
- **L-nullreg-10, quotes cut at a fixed length.** A sentence ends at a full stop only (0.5 also ended it at ";", so
  DF930526715629 stopped at "retained in history permanently"). A quote that will not fit drops a bracketed aside, then
  its middle clauses, keeping the last, then keeps its leading clauses; never a cut inside brackets or a call
  (DF933104301964's "[1, 10, 2, 21]", DF933222423714's "hash(key)"). The word cut of 0.5 stays only as the last resort
  before the failure mode's wording. Tests: `test_v06_a_quote_is_the_sources_characters_and_keeps_its_last_clause`,
  `test_v06_no_quote_is_cut_inside_brackets_or_inside_a_call`.
- **L-nullreg-11, quotes not verbatim and claims without their setup.** The source's double quotes stay (the first line
  quotes in curly quotes; DF936059782063 had 'type': 'module'). A failure the author binds to its setup is claimed in it,
  "In the setup it was tested on, it is possible to …" (9 of 31). Test:
  `test_v06_a_failure_bound_to_its_setup_is_claimed_in_that_setup`.
- **L-nullreg-9, the first line built from the approach.** The problem's words come first for each quote length; the
  approach's only when they do not fit (DF937129493795 now names "a scaler, imputer, or feature selector";
  DF931630859645 names GitHub). Test: `test_v06_the_first_line_states_the_problem_before_the_approach_when_both_fit`.
  DF930253410466 still fits only with the approach's words; its quote now ends at "none of the minority class". Left to
  the re-read.
- A last, shorter source wording "(Null Registry, not yet checked by anyone else)", used where it lets the quote keep
  its last clause (10 of 31).

Effect on run 50633755262's entries, re-mapped: 31 records, every summary changed (curly quotes), 30 beyond the quote
marks; 9 claims gain the setup; all scans 0; all validate.

## 2026-12-20, Day 20: no known-problem sentence names an internal field

`stop_reason_quote_cut` (89 records) sent readers to "source.original_labels.whyStopped", a field name the connector never
shows (found by a blind agent testing the Claude Code plugin). It now says the full reason is in the record's outcome and
on its page, which holds for all 89 (checked). Test: `test_no_class_sentence_needs_deepfinds_internal_field_names`. The
store's known-problems.json differs in that one sentence only.

## 2026-12-19, Day 19: the cut-outcome known problem says only what holds for every record it lists

`measure_cut` in `review/known_problems.py` said "the claim and the registry give it whole". Web asked "You know it's
false?": for 10 of its 69 records (e.g. DF000000003202, DF000000006112, DF000000020953) the claim is a safety claim that
names no outcome at all (L-day19-6). It now says "the registry entry gives it whole", true for all 69. Test:
`test_the_cut_outcome_class_says_only_what_holds_for_every_record_it_lists`. Effect: the store's known-problems.json
regenerated from run 48827860566 differs in that one sentence only (records ac4d844); the same 217 of 423 records listed.

## 2026-12-19, Day 19: gate and reader brief v5.3, what a verdict is

`review/checker-brief.md` now states the classes that make a verdict `misleading` (they were the strict addendum of the
read of 19 Dec) and the comparator rule Web chose: a placebo, sham or no-treatment control may go unnamed, an active or
standard-care comparator may not, and an add-on design names its background treatment. Evidence: under v5.2 the gate
passed 69 of 253 records the strict read held (L-day13-24); readers split 7 to 1 on placebo (L-day13-25). Effect: the
gate's `ok` under v5.2 is not an `ok` under v5.3 (review/gate.py re-checks on a new version); records gated under v5.2
are issued with `--brief v5.2`, which their ledger line says.

## 2026-12-19, Day 19: issue.py says which allowed scans find a record, and blocks drafts in a known-problem class

Found in the dry run of the first issue under allowed scans (183 records, run 48827860566), before anything was pushed:
- L-day13-22: each ledger line said "none of 44 find it", but for all 183 an allowed scan does (measure_missing 93,
  no_condition 56, quote_cut 53, measure_cut 37, no_treatment 26, phase_missing 24, title_cut 9). The ledger is never
  edited. The line now says "none of 44 block it", then names each allowed scan that finds the record and when it was
  allowed. Test: `test_the_ledger_names_allowed_scans_that_find_a_record_never_none_find_it`.
- L-day13-23: DF900285836258 (NCT02858362) was in `stop_of_one_cohort_read_as_the_trial`, a known-problem class still to
  be read, which is not a blocking scan, so issue.py issued it. issue.py now runs every known-problem class on the drafts
  and blocks any draft in a class that no allowed scan covers, until a read takes it out. Test:
  `test_a_draft_in_a_known_problem_class_is_blocked_unless_an_allowed_scan_covers_it`. Effect: of the 184 the strict
  blind read passed, 183 issue and that one is refused.

## 2026-12-19, Day 19: four scans that block any cut or a missing phase stop blocking first IDs (Web, 11:30)

`quote_cut`, `measure_cut`, `title_cut` and `phase_missing` join `review/issue-allow.json` ("yes for the other one").
Sample read of 19 Dec (one agent, 40 of the 248 records they blocked): 42 of 43 blocks read ok; the one misleading record
(NCT03263091, roxadustat) misled for another reason. The gate and the blind read judge whether a cut misleads; the scans
still run and are counted. Effect on the 388: 287 now clear every blocking scan (140 + 147), 101 still blocked
(efficacy_on_safety_only 25, measure_one_of_several 21, qualifier_dropped 20, sentence_dropped 18, and smaller). None
issued yet: they need the gate on the 0.13.4 text. Test: `test_issue_allow_holds_only_the_four_wording_scans_web_cancelled`.

## 2026-12-19, Day 19: four wording scans stop blocking first IDs (Web)

Web, 19 Dec: "yeah they are unnecessary, do a read and free those 388 records." `measure_missing`, `no_condition`,
`no_treatment` and `measure_cut_silent` match words of four letters or more between the first line and the registry's index
terms. Blind check of 18 Dec (a separate agent, 30 sampled blocks): 4 right, 26 true records blocked ("Pancreatic Neoplasms"
against "Pancreas Cancer"; brand and code names such as Fycompa, ZIO 101). The Opus gate holds the same problems by meaning
(15 of 15 sampled holds right). `review/issue-allow.json` lists the four with agreed_by, date and the reason; they still run
and are counted on every run. Lessons L-day13-18 and L-day13-19 (records DF900000010626, DF900000010723).

Effect on run 48827860566 (mapper 0.13.4), the 388 gate passes these four alone had blocked on 3 Dec: 140 pass every scan and
the gold set; 248 are blocked by other scans (quote_cut 141, measure_cut 70, phase_missing 55, title_cut 27,
efficacy_on_safety_only 25, measure_one_of_several 21, qualifier_dropped 20, sentence_dropped 18, and smaller), which were added
on 5 and 6 Dec and had never run on them. None has a gate verdict for its 0.13.4 text, so none is issued yet.
Test: `tests/test_issuable.py::test_issue_allow_holds_only_the_four_wording_scans_web_cancelled`.

## 2026-12-15, Day 17: a checker for FReD and FLoRA records

0.8.1 failed its blind read (A-131 to A-133), and the classes left need judgement record by record, so the checker reads FORRT
records too. `review/checker-brief-forrt.md` v1 is written from the audit procedure (v6) and the two blind reads' classes:
original nulls, "mixed" against this finding's own figures, scope, population, one-sided or cut quotes, coders' words,
reproduction categories, source errors, labels. `checker.yml` takes the brief as an input (default unchanged).
`review/score_checker_audit.py` scores a checker run against an audit's verdicts.

Test (checker-test run 49461356206, Claude Opus 5.5, $8.39): the 176 records the two blind reads judged. Misleading or wrong
passed: 0 of 65 (all 65 flagged misleading or wrong). Passes: 38, of which 36 the auditors judged ok and 2 unclear. The
checker flagged 23 of the auditors' 66 ok as misleading or wrong; spot-read, most are real (reproductions counted as failures
though they reproduced, FLORA-001538, FLORA-002749; a "mixed" effect that replicated, fe03469; success in the original's
language counted as partial failure, FLORA-001229). New gap L-forrt-37: `effect()` does not read "t(1041) = -3.44", so the
0.8.1 mixed-but-replicated rule missed fe03469 (one row in FReD; no other is affected).

## 2026-12-15, Day 15: FORRT mapper 0.8.1, the reader audit's fix round

The reader audit of 0.8 (A-128 to A-130: 93 records blind, calibration 3 of 3) failed the gate: 32 ok, 30 unclear, 25
misleading, 6 wrong; 16 counting against and misleading or wrong. One fix round, cuts before patches. Lessons L-forrt-26 to 33.
(Commit e90becd's message calls the auditors A-127 to A-129; A-127 was already the records round's blind read of 11 Dec.)

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | A failed effect the original did not find (its own p above .05) said "did not hold" (L-forrt-26) | fe01678 (p = 0.12), fe02862 (p ≤ .25); 38 records | Held for a person, with the whole attempt; a claim of no effect stays when the replication found one | `test_v081_a_failed_effect_the_original_did_not_find_is_held` |
| 2 | "Mixed" on an effect whose own figures replicated in direction (L-forrt-27) | fe01781 (β .47, p < .001; original .65) | Held for a person, any size (0.6.1 took only as large or larger) | `test_v061_a_mixed_code_whose_own_figures_replicate_the_effect_is_held` |
| 3 | The original paper's words quoted for a different result, and 0.8 edited them: "(F[1,234] = 0.002, p = .97)" cut to read "was significant" (L-forrt-28, wrong) | fe02862, fe01022 (a manipulation check), fe04019 (a null) | Quoted in the claim only as they stand and only when they state one effect; never in the first line; a failed label without such words is held | `test_v08_a_fred_label_is_named_as_a_label_and_a_label_with_no_original_words_is_held`, `test_v08_the_original_papers_words_lead_only_when_they_are_one_whole_statement_of_an_effect` |
| 4 | "Computational issues" said as "did not give the reported results"; a coder's summary as the authors' words (L-forrt-29) | FLORA-001445 ("30 of 32 claims reproduced"), FLORA-001454 | "met computational issues"; a source listing statements or tables is "FLoRA's own summary of the report" | `test_v081_a_reproductions_computational_issues_are_named_as_floras_category_and_a_coders_summary_as_floras` |
| 5 | A conceptual or partial replication, or one of one experiment, read as of the whole paper (L-forrt-30) | FLORA-001113, FLORA-002439, "(Experiment 1)" | The first line and the method say which, from the report's own title (73 first lines) | `test_v081_a_conceptual_or_partial_replication_or_one_of_one_experiment_says_so` |
| 6 | A quote FReD gives for many findings read as this effect's (L-forrt-31) | DF910000141333 | Said to be the report's words for N findings | `test_v081_a_quote_fred_gives_for_three_findings_is_the_reports_not_this_effects` |
| 7 | A mixed result's quote cut to one side (L-forrt-32) | FLORA-000739 Rothstein | Whole or not at all (320 mixed first lines say "had a mixed result" without a quote) | `test_v081_a_mixed_result_is_quoted_whole_or_not_at_all` |
| 8 | Author names read wrong from a leading comma or a "Jr." (L-forrt-33) | FLORA-002439 "Barlow and Back"; "McKelvie and Brattström" for three | Fixed | `test_v081_author_names_from_a_reference_with_a_leading_comma_or_a_jr` |

Gold set: 26 items; 0.8.1 holds 26, 0.8 holds 13, 0.7 holds fewer. Effect on the stored fetch (re-map against 0.8): 1,900 →
1,698 records (59 FReD rows held for an original p above .05, 34 for mixed but replicated, 147 for a label with no words that
state it, 10 more with their attempt; counted in rows), 967 count against their claim, 729 `unclear`, 2 `no`; cut_headline 44
→ 38; every other scan 0. Against the 0.7 run: 1,914 → 1,698, `yes` 1,211 → 967. Left to the checker before any ID: FReD labels
in first lines of mixed records, first lines with no replicators, effect sizes on different scales, failure quotes cut short,
and populations a replication changed without its title saying so. Run on GitHub on the push (run 49451374298): exactly the
re-map's 1,698 records but for six fields OpenAlex classified differently at its fetch; gold 26 of 26; the FORRT scan baseline
is that run's (cut_headline 38).

## 2026-12-15, Day 15: FORRT mapper 0.8, the open lessons of loop run 1

Every open FORRT lesson (L-forrt-4 to 9, 16 to 20) adopted or rejected against the 0.7 run (47190072516), re-mapped in the
workspace on the same FReD and FLoRA 2026.11.2 files (the local 0.7 re-map matches the run but for `dates.added`). Lessons:
the Deepfind.com project, `claude/loop/forrt-mapper.md` (Day 15 section, L-forrt-21 to 25, P-forrt-3).

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | FLoRA's first line led with the paper's title, "its central finding did not hold", where only one study or measure was retested or the finding ran the other way (L-forrt-8, 16) | DF920000241582 Kleck (the replication found the association); DF920000103745 (only the behavioural study) | The replication's own words lead the line; the title whole, its main part, or left to the claim, never cut; claim "The original study's finding that the replication retested holds (…)" | `test_v08_a_flora_first_line_leads_with_the_replications_words_and_never_cuts_the_title` |
| 2 | A FLoRA failure with none of the replication's words could only name the title | 13 records | Held for a person | `test_v08_a_flora_failure_with_none_of_the_replications_words_is_held` |
| 3 | A project's conclusion or coding quoted as one study's result (L-forrt-21) | FLORA-000557 (Murphy et al. 2025, 25 studies); "Replication significant but effect sizes incompatible (z=2.71, p=0.003)" | Words FLoRA gives for 3 or more original papers, an abstract heading in a report on 3 or more, and a project's coding marks are not this study's words | `test_v08_words_given_for_three_original_studies_are_a_projects_not_this_studys`, `test_v08_a_projects_binary_indicator_is_a_note_not_anyones_words` |
| 4 | The note filter dropped the authors' own words with "dataset", "coding" or a coder's bracket in them (L-forrt-22) | FLORA-002685, VAL-000386, REPL-001679, FLORA-001159 | Words FLoRA says are the report's own are kept unless a note's own marks are in them; a coder's bracket is cut off | `test_v08_words_from_the_report_are_the_authors_even_with_dataset_or_coding_in_them` |
| 5 | "its conclusions did not hold up under robustness checks", counted `yes`, for FLoRA's "robustness challenges" (L-forrt-19); "as its authors report" for FLoRA's coding (L-forrt-17) | FLORA-002775 ("the results in the original paper are robust") | `unclear`, `unstable`: "robustness checks challenged its results, in a reproduction by …, as the FLoRA replication database codes it" (53 records) | `test_v08_robustness_challenges_is_unclear_and_named_as_floras_category` |
| 6 | A FReD label led the first line as if it were the finding (L-forrt-9) | fe03198 "Stroop Task"; fe04574 "Google effects on memory" | "The finding FReD labels \"…\"", or the original paper's words when they are one whole statement of an effect; a failed label with none of the original paper's words is held | `test_v08_a_fred_label_is_named_as_a_label_and_a_label_with_no_original_words_is_held`, `test_v08_the_original_papers_words_lead_only_when_they_are_one_whole_statement_of_an_effect` |
| 7 | FReD's own description names the wrong manipulation (L-forrt-20) | fe04720, fe04721 (the font study, described as the scrambled-sentence task) | Held by ID with the evidence (`SOURCE_ERRORS`) | `test_v08_a_fred_row_a_reader_found_misdescribed_is_held_with_the_evidence` |
| 8 | A long FReD finding was cut before a shorter tail was tried (L-forrt-4) | cut_headline 76 | "as FReD codes it" with the names before the finding is cut | `test_v08_a_long_finding_keeps_who_did_the_work_with_a_shorter_tail_before_it_is_cut` |
| 9 | The quote cutter did not know "unable to" (L-forrt-24) | "we were unable to replicate previous results, …" cut to its second clause | In `RESULT_WORDS` | `test_v08_the_title_stays_before_the_words_are_cut_below_140_characters` |
| 10 | Names from a reference with no authors or a stray brace (L-forrt-25) | FLORA-000996 "(2010). Genome-wide …"; fe01115 "Thinking} 2024" | No name from a reference that starts with its year; a brace marks a broken name | `test_v08_a_reference_with_no_authors_names_no_one`, `test_v08_a_name_with_a_stray_brace_is_not_used` |

Rejected as already fixed: L-forrt-5 (0.6), 6 (0.6), 7 (0.6), 18 (0.7); each has a gold item now.

New: `review/gold-forrt.json` (16 items: 0.8 holds 16, 0.7 holds 5) and `review/remap_forrt.py`, which writes the re-map
`review/gold.py` reads.

Effect on the stored fetch (re-map against 0.7): 1,914 → 1,900 records (14 held: 13 FLoRA failures with none of the
replication's words, 1 FReD source error), 1,144 count against their claim (was 1,211), 754 `unclear` (was 701), 2 `no`;
1,200 first lines, 1,243 claims and 155 outcomes change; cut_headline 76 → 44; every other scan 0. Not run on its own:
0.8.1 followed the same day.

## 2026-12-11, afternoon: ClinicalTrials.gov mapper 0.13.4, a stop reason that points to the Detailed Description

| Issue | Evidence | Change | Test | Effect |
|---|---|---|---|---|
| A stop reason that sends the reader to the Detailed Description ("(See Detailed Description)") was read without it, so a stop the description puts beyond the trial counted yes | A-114 (8 Dec): the fasiglifam three (NCT01549964, NCT01609582, NCT01647542), whose Detailed Description ends with Takeda ending the drug's development; 83 trials point there in the 6 Dec run | the fetch keeps `detailedDescription`; `known_problems.stated_outside` (which the mapper's outside-evidence reading uses) reads the reason with the description's paragraphs that give the stop, and the one before a "For this reason" paragraph; the record says the reason sent the reader there. `RULES` 0.13.4 | `test_a_stop_reason_pointing_to_the_detailed_description_is_read_with_it`, `test_v0134_the_fetch_keeps_the_detailed_description`; gold items for the three | run 48827860566 (its gate passed; 52,060 trials fetched, 30,369 records): exactly 6 trials move, all yes to unclear, all fasiglifam (NCT01481116, NCT01549964, NCT01609582, NCT01647542, NCT01829477, NCT01982253); nothing else changes but the mapper's name. The three issued ones' new versions are not issuable yet: the longer reading cuts the quoted reason ("(See Detailed…"), which `quote_cut` blocks; their pages already say the answer is unclear |
| A named known-problem record whose new version already gives the class's answer stayed listed | the fasiglifam three once a version says unclear | `main()` drops it from the named class; the move is kept in `left_with_a_new_version` | `test_a_named_record_whose_new_version_gives_the_answer_leaves_the_class` | none yet |

## 2026-12-11: ClinicalTrials.gov mapper 0.13.3, the quoted reason's full stop; A-114's two record classes listed

| Issue | Evidence | Change | Test | Effect |
|---|---|---|---|---|
| A full stop after a quoted stop reason that already ends in one (`"Lack of efficacy.". `) | the site's sweep of 10 Dec 2026: 61 issued records, 66 places (DF000000022020, DF000000004463); 10,175 records of run 47687318381 | `outcome.description` adds no full stop after a quote ending in . ! or ?; scan `quoted_double_stop`, held at zero by the run's gate | `test_v0133_no_full_stop_after_a_quoted_reason_that_ends_in_one`, `test_a_quoted_reason_with_a_second_full_stop_is_found` | re-map of run 47687318381 (its 52k trials, 0.13.2 at ddb2a6c against 0.13.3): 10,175 records lose the second stop, nothing else changes but the mapper's name; of the 61 issued, 28 differ from their issued text by the stop alone, 33 also by 0.13.x changes still held |
| The fasiglifam (TAK-875) records count yes on a stop whose Detailed Description says Takeda ended the drug's development | A-114 (8 Dec); read again on 11 Dec against NCT01549964, NCT01609582, NCT01647542 | `known_problems.NAMED["stop_points_to_the_drugs_development_ended"]`, answer `unclear` (Web, 10 Dec: as recommended) | `test_a114_development_stop_and_fixed_backbones_are_listed_by_name` | 3 listed; the run's fetch holds no Detailed Description, so the mapper cannot read it yet |
| A claim naming together drugs of which the trial escalated only one (a fixed-dose backbone, A-114; reworded after A-126) | A-114: DF000000007858, 010671, 015909, 019304 | `NAMED["dose_escalated_for_one_of_the_drugs_named"]` | the same test | 4 listed |

Run 48786620029's gate failed on `plural_meets` alone: A-95 had widened the scan (143e97a) after the baseline was counted, so the unchanged 0.13.1 records count 1606, not 1505; the baseline says so (`raised_at_0_13_3`, L-11dec-5). Run 48794612339's gate then failed on three scans' examples: `reason_cut_early` read the full reason from `outcome.description` by the old `"…". ` and lost every record whose reason ends in a stop; it reads `"…"` with or without the stop now (L-11dec-6: a change to a written form is searched for in every reader of it, scans first).

Known problems: 118 of 240, was 117; 10 whose answer is or may be `unclear`, was 7. `RULES` stays 0.13.2: no rule changed.

## 2026-12-06, evening: known problems after the ninth blind read (A-95)

| Issue | Evidence | Change | Test | Effect |
|---|---|---|---|---|
| `two_treatments_read_as_one` says "a singular verb" but read only " meets this trial" | A-95: DF000000006597 (NCT00671112) "Everolimus and Bortezomib shows a benefit", 009798, 010671, 015909, 022020 unlisted | `SINGULAR`: " meets this" and " shows a benefit", every singular verb the claim templates use | `test_the_plural_class_reads_every_singular_verb_the_claims_use` | 8 listed, was 3 |
| A hold by the gate under brief v5.1, on grounds v5.2 did not change, dropped when v5.2 passed the record | DF000000014454 (NCT02125266, how the methotrexate was given), DF000000014842 (NCT02361814, a pilot with no bar, answer unclear) | listed by name, "read by the model check" (L-ctgov-74: a hold stands over a pass) | `test_what_a_check_held_stays_listed_when_a_later_run_passed_it` | 2 listed; 7 records' answer may be `unclear`, was 6 |
| What the version-2 candidates were held for, in records the scans miss | A-94, A-95: DF000000012514 (BEZ235 escalated on fixed abiraterone and prednisone), DF000000006791 (pegfilgrastim named as tested; a sequence called a combination), DF000000015230 (phase I zero DLTs beside a toxicity stop) | listed by name (L-ctgov-75); a class for background and supportive drugs waits for mapper 0.13.3 | the same test | 3 listed |
| The file's `about` said no version 2 says unclear | Web, 6 Dec 2026, about 17:45: a listed record whose answer a reading confirms is unclear gets a version 2 that says so | `about` follows | the store's approved docs | none |

Known problems: 117 of 240, was 109.

## 2026-12-06, round 5: ClinicalTrials.gov mapper 0.13.2 and the first version 2s

- **Issued:** 66 version 2s from run 47687318381 (mapper 0.13.1; the gate passed: the 12 records of the 24 trials stopped
  since the baseline's fetch named apart, no scan rose; the run equals the re-map but for 3 registry entries updated on
  4 Dec). Each passed the gate (Opus 5.5, brief v5.2), every scan and gold item, and blind read A-94; each reason it
  publishes was read blind too (6 rewritten from A-94's notes). 10 of the 76 clean candidates stay at version 1: A-94 or
  the gate found them misleading (L-ctgov-73), and DF000000012611 because the gate holds its first version for a posted
  group named by its starting dose, which version 2 keeps.
- **Mapper 0.13.2 (Web, 6 Dec: "Trial's own unless it says otherwise"):** a stop that names the drug's development, the
  programme, every trial or a regulator is outside evidence unless it names this trial's own committee, analysis, data or
  part; its people alone ("cardiac toxicities in the subjects") do not show whose data the decision rested on. Re-map of
  run 47687318381 (its 46,323 trials with a stop reason, mapper 0.13.1 at 78912ec against 0.13.2; repeated on 6 Dec,
  evening, after A-95 found it unchecked): exactly one record changes, NCT00277316 (DF000000001747), `yes` to `unclear`;
  gold 82 of 82, no scan rose. Its gold item now expects `unclear`.
- **Known problems:** a record leaves a class with a new version the class no longer finds, kept in
  `left_with_a_new_version` (the store's history check holds that it came in the same push); the file's about text no
  longer says version 2 records `unclear` answers; `posted_group_named_by_its_starting_dose` lists DF000000012611 (the
  gate, L-ctgov-74).
- **Tests:** `test_a_development_stop_is_outside_unless_the_trials_own_committee_or_data_is_named`; the A-93 test's XL999
  case follows Web's rule.

## 2026-12-06, round 5: gate brief v5.2, whose evidence a stop rests on (Web, 14:xx Toronto: "Trial's own unless it says otherwise")

- **Found:** the gate under brief v5.1 held 61 of the 240 live records; 44 of those holds were the one sign v5.1 still
  taught, "the same stop reason on several trials of one drug" or a small or short trial, which blind read A-93 (registry
  entries open) had found wrong or circular; 13 of the 44 carried no known-problem note. On the version-2 batch it held 9
  more on the same sign.
- **Decision (Web):** a stop reason is the trial's own evidence unless it names evidence or a decision beyond the trial
  (another or a parent trial, the programme or development stopped, every trial of the drug, a regulator, a market
  withdrawal; or an extension stopped for lack of efficacy naming nothing of its own): mapper 0.13.1's rule.
- **Change:** `review/checker-brief.md` v5.2 says so; the version change re-checks every record.
- **Tests:** `test_the_gate_brief_reads_whose_evidence_from_what_the_stop_names`.

## 2026-12-06, round 5: the gate reads its brief's point version (L-check-39)

- **Found:** `review/gate.py` refused `review/checker-brief.md`, titled "(v5.1)" since f195d0d: `brief_version` read
  whole numbers only. No gate had run since, so nothing saw it; `review/issue.py` still defaulted to "v5".
- **Change:** a point version is read ("v5.1"); `issue.py` takes the brief's version from `checker-brief.md` unless told.
- **Tests:** `test_the_brief_in_use_has_a_version_the_gate_reads`; the issue tests write their gate ledgers with the brief
  in use.

## 2026-12-06, round 5, the run's gate: scans compared over the baseline's own trials (L-check-38)

- **Found:** run 47679219428 (mapper 0.13.1, commit 78912ec, the code of the accepted re-map) failed its gate on rises of 1
  to 5 in eight scans (no_condition 9,983 against 9,978; stop_on_another_trial 51 against 50). Of the trials it fetched,
  46,323 gave a stop reason, and it made 30,331 records; the re-map the baseline was counted on had 46,299 and 30,319,
  fetched 3 Dec. Same code, so the
  rises came with the 24 trials the registry stopped since. The gate then threw the run away unencrypted, so it could not
  be read.
- **Change:** `review/scan-baseline-ctgov.json` names the 30,319 trials it was counted over; `scans.compare()` compares
  only records of those trials and names the records of new trials, with the scans that find them, apart (every scan
  still blocks their first ID in `issuable.py`). The run's gate no longer stops before encryption: `gate.json` in the
  encrypted output says whether it passed, the commit message says so, the last step fails the job, and
  `review/issue.py` refuses every record of a run whose gate failed.
- **Tests:** `test_the_baseline_compares_only_the_trials_it_was_counted_over`,
  `test_no_record_of_a_run_whose_gate_failed_is_issued`; the workflow parsed, the gate's shell tried both ways.
- **Effect:** the re-map against the new baseline: 0 records of new trials, no scan rose. The run is dispatched again.

## 2026-12-06, round 5, later: mapper 0.13.1, after the blind read A-93 (Web, 11:46: "only 91. Fix the 79 and check")

A-93 read all 175 version-2 candidates of 0.13 and 90 sampled records against their registry entries (seed 20261206).
Its main finding stopped the issue: 0.13 turned the known-problem class `stop_may_rest_on_another_trial` (a flag to be
read) into a rule, and of the 47 issued records it moved from `yes` to `unclear`, 14 rested on their own data (PASSPORT
by its own acronym, ravulizumab's own IDMC, SABRE's "data collected", BIIB023, LY3541860, visilizumab), 21 named each
other so the evidence counted nowhere (ancrod, XL999, 851B, TAK-559, plasmin), and matches ran through a background drug
or a laboratory procedure. Nothing was issued.

- **Outside evidence is what the stop's own reason names** (`stated_outside`): another or a parent study, the programme
  or the drug's development stopped, every trial of the drug, a regulator's demand or a market withdrawal; never when it
  names the trial's own committee, analysis, data, part, people, acronym or study code. "Terminated by the Sponsor",
  "decided to terminate" and "voluntarily" say who, not on what. The registry's other entries are no longer read as the
  evidence: the same-reason, same-organisation and regulator-by-drug paths are gone (A-91 and A-92 had asked for them;
  A-93 read the entries). 312 → 3 moves to `unclear` in the run; none issued. The class keeps the stated cues and the
  extension flag (to be read): 47 → 3 issued records. Gold: TAK-559, XL999 back to `yes`, with why.
- **Compared with** only where one comparator arm gives it and neither the title nor the tested arm gives it with the
  treatment (trabectedin plus doxorubicin, docetaxel + Mw, magrolimab's physician's choice). **The combination** never for
  "cisplatin/ carboplatin" or "or".
- **Measures**: dropouts, dose delays or reductions and withdrawals for harm are tolerability, not whether it works
  (Nabilone, GSK2820151); blood or urine levels of the drug are drug levels (varespladib, JCAR017).
- **A safety claim's posted result** reads "the first primary outcome about safety", not "the primary outcome the claim
  names" (a safety claim names none). The adverse-event table is shown only where the fetch keeps it, and it does not yet
  (0 of 12,098 entries with results): 0.13's entry and the format's table promised it; both are corrected.
- **The quote keeps whose finding it is** ("The IDMC recommended …", "Based on data collected, …") where that costs
  nothing more needed (the title, the measure, the phase, the one-of-N note).
- **The whole measure first** where it fits (0.13 began at a head of 90 characters).
- **Twins** are told apart only in the part they share, and stay so at the second level (SABRE-L's line lost its title's
  end to an enrolment that told nothing apart; two secukinumab and two efgartigimod twins shared their line again).
- **Gold**: 10 open items from A-93's reading of unissued drafts (a reversed blastocyst result, a 3-patient futility, a
  phase 1's statement about the drug, an 8-person pilot, a count on the comparator, two `no` that over-read, three
  add-on claims). Scan baseline and examples rewritten from the 0.13.1 re-map (`raised_at_0_13` gives each rise's reason).
- My own slip, caught before any run: the re-map that measured this round crashed on a comparison of `None`, and the
  script reading it piped the error away, so one measurement read the previous output (L-check-37).

Measured on the 240 issued records: 101 have a known problem (0.12: 156); the classes that may change an answer: 3
stated-or-extension listings, 3 efficacy counts on safety-only trials, 1 futility count on a mostly-safety trial.
Version-2 candidates: 154 changed, 76 found by no scan, all `yes`.

## 2026-12-06, round 5: ClinicalTrials.gov mapper 0.13, every known-problem class it can fix (Web, 10:22: "finish everything")

Measured on the 240 issued records re-mapped from run 47190096579's own registry entries (0.12 re-maps them exactly):
records with a known problem 156 → 98; the classes that may make an answer wrong 49 → 3 (2 efficacy counts on trials
that registered no efficacy outcome, 1 futility count on a trial that measured mainly safety: both kinds need a reading,
not a rule). Every other class still listed is a cut or a choice in the 300-character first line (format 0.1 freezes
the length): the stop reason's later words (42), the measure's detail (46), the title (3), the phase (26), the one-of-N
note (16).

- **Outside evidence read across the registry** (`ctgov/outside.py`, the class's own `outside_evidence`, one definition
  for the mapper and the class): a stop counting against its claim that names a decision beyond the trial, or that other
  entries show may be one decision about the drug (same reason, same organisation within six months, a regulator's
  demand, an extension stopped for lack of efficacy), is read by DeepFind's named rules as Another Study, `unclear`,
  with the evidence named in the outcome; the claim stays the one the stop speaks to. A reason naming this trial's own
  data is never outside (gold NCT00994214, BIM 23A760). Re-map: 312 counts move yes → unclear, 47 of them issued (the
  whole class). Tests: `test_one_drugs_trials_stopped_alike_read_as_one_decision_across_trials` (ancrod,
  NCT00141011/NCT00300196), `test_a_safety_stop_read_as_resting_on_outside_evidence_keeps_its_safety_claim` (XL999).
- **Harm with a lack of effect keeps both** (L-ctgov-55): "Poor tolerability … and no preliminary efficacy"
  (DF000000022408) and 15 more; `signals` reads poor or unacceptable tolerability as harm. Test: `test_poor_tolerability_is_harm`.
- **Every treatment named** (L-ctgov-20, 1,118 claims; 10 issued): no "(and N more interventions)" where the claim reads
  in 300 characters. **"the combination of"** (L-ctgov-61) where one arm gives every claimed treatment, or a single-group
  entry lists no arms (DF000000002717). Tests: `test_treatments_one_arm_gives_together_are_named_as_a_combination`,
  `test_fix6_one_more_is_singular`.
- **What a head-to-head trial compared with** (L-ctgov-7, 2,257 claims; 5 issued): ", compared with <what only the other
  arms give>," where a randomised trial has no placebo, sham or untreated arm (DF000000016685 against sterile strips);
  never a named control, a measuring arm or a study procedure. Test: `test_fix1_comparator_is_not_the_treatment`.
- **An operation given with the drugs** (L-ctgov-45, 20 claims; 5 issued): a safety stop of the drugs names the
  operation or radiation as given with them (DF000000002814).
- **A cohort's stop scoped to its arm**: "Lack of efficacy in Cohort 2" scopes the claim, 'in its arm "Cohort 2:
  Refractory Disease",' (DF000000010477; a person's finding, now a scan). Test: `test_a_stop_in_one_cohort_scopes_the_claim_to_its_arm`.
- **Twins** (L-ctgov-61): two entries with one title and treatment are told apart by the enrolment and the official title,
  and only where those are the same too by the registry number; claims are compared as well as first lines (851B gel,
  DF000000000777/DF000000002329). Test: `test_twins_are_told_apart_by_enrolment_and_official_title_before_their_number`.
- **Posted results** (L-ctgov-65, L-ctgov-19, L-ctgov-51): the result shown is for the outcome the claim names, and says
  so, or says it is not (253 records showed another outcome's result unlabelled); a safety claim with no posted safety
  outcome shows the adverse-event table (DF000000010380); up to 8 groups and 10 rows; "Baseline to Day 2" and "change from
  baseline" rows are results, not the baseline (DF000000021923). Tests: `test_a_safety_claim_without_a_posted_safety_outcome_shows_the_adverse_event_table`,
  `test_a_change_from_baseline_row_is_a_result`.
- **The first line** (L-ctgov-61, L-ctgov-64, L-ctgov-46, L-ctgov-59): the phase is named (phase_not_named 43 → 26
  issued; 5,279 → 4,589 in the run); "(one of N primary outcomes)" after a measure that is one of several; a measure's
  head is marked as cut (measure_cut_silent 254 → 5); a quote is cut without adding a bracket (quote_not_verbatim 129 →
  0) and never ends on a word that only leads into the next (reason_dangling 3,691 → 647); "(registry entry NCT…)" only
  for twins. The fit gives back what it gave up most-needed first, each tried while everything less needed is still given
  up, then lets the stop reason and the title grow into what room is left (0.12 gave back in a fixed list, so the
  enrolment came back while the quote stayed cut). Order, least needed first: the longer wordings of whose reading it
  is, the enrolment, the quote past 140, the measure's detail, the quote past 90, the one-of-N note, the quote past 60,
  the phase, the measure, then the title. A first version kept the phase before the measure; it dropped 196 measures
  (L-sent-1), so the phase now goes first.
- **Scans and classes follow the wording** (`review/known_problems.py`, `review/scans.py`): plural_meets reads "the
  combination of", "(each in arms of its own)", ", compared with" and quoted names (5,926 → 1,401); the measure checks
  leave out the one-of-N note; posted_result_not_shown asks whether the registry holds numbers to show; the cohort and
  shared-claim classes are scans now, not named lists. Baseline raised for 8 scans, each with its reason
  (`raised_at_0_13` in `review/scan-baseline-ctgov.json`); examples rewritten from the 0.13 re-map, with the class each
  lost example left for. Gold: 82 of 82 hold; 3 items reworded to 0.13's claim (each says why), 7 open items fixed, 6 open
  items re-pointed to the scan that now covers them or say why none does.
- **Version 2** (`review/issue.py --correct why.json`): a cleared draft of an issued source record becomes its next
  version under the same checks; the version it replaces is kept byte for byte under `versions/`; the ledger line says
  "corrected", why, which fields changed and whether any is one a reader concludes from. Test:
  `test_a_correction_issues_the_next_version_keeps_the_first_and_says_what_changed`.

## 2026-12-06, later: the eighth blind read's pipeline items (A-92; Web, 00:58 Toronto: "go ahead")

- **DF000000009507 relisted** (my mistake): the seventh-read withdrawal said it had moved to
  `stop_may_rest_on_another_trial`; the tightened rule had dropped it (basiliximab is tested by ten organisations), so it
  showed no known problem anywhere. A new path in the class lists extensions of earlier trials stopped for lack of
  efficacy (`extension_stopped_for_efficacy`: "in subjects who completed previous basiliximab studies"), which also
  lists DF000000016491. A corrected withdrawal now replaces its published words instead of standing beside them, and
  the store checks every "listed under … instead".
- **`stop_may_rest_on_another_trial` against its own words**: stops naming the sponsor's or company's decision in other
  words ("terminated by the Sponsor", "decided to terminate", "voluntarily terminated") are listed (DF000000016976,
  020468, 023378); the same-reason path reads a drug few organisations test, word for word the same reason, or a
  shortened copy within six months (`same_reason`), so "drug toxicity" no longer joins two trials that share only
  paclitaxel years apart (DF000000006791 withdrawn); common openings ("the study was terminated due to") are never a
  matching key; a trial that gives no stop reason is never a match (DF000000003008, 021341 withdrawn). 45 → 47.
- **`operation_named_in_a_safety_claim`** needs a drug beside the operation and a stop that does not name the operation
  itself (DF000000002038, 003687 withdrawn). 7 → 5.
- **No class quotes another trial**: the examples ("Incidence of Grade 3-4 Esophagitis", "gemcitabine, cisplatin and
  therapeutic conventional surgery", "lopinavir/ritonavir with atazanavir, NCT00420355") showed on other trials' pages.
- 156 of 240 listed; 49 whose answer may be wrong (47 + 3, one in both); 6 withdrawals in 5 entries.
- The format checkout moved to v0.1.4 (4ba0775) in all four workflows (the validator enforces the spec's named-rules
  form; no issued record changes).
- Tests the eighth read showed missing: `test_the_eighth_reads_programme_cases` (sponsor wordings, a common drug years
  apart, empty reasons, a drug three organisations test, an extension), `test_the_operation_class_needs_…`,
  `test_no_class_quotes_another_trials_words`, `test_every_open_gold_item_stays_until_it_is_closed` (deleting one
  passed), and "rows" in the groups scan's test.

## 2026-12-06: the seventh blind read's pipeline items (A-91; Web, 21:46: "go")

- **`stop_may_rest_on_another_trial` widened to its own definition** (`review/known_problems.py`, `same_programme`): the
  ancrod trials (NCT00141011, NCT00300196, both "Futility", one sponsor, both ended 2008-12), 851B gel, plasmin, TAC-101 and
  GTX-102 were left out because a common stop reason never matched. Now also: within six months, the same organisation
  stopped another trial of the same drug, one at most three organisations test, for a reason not about running the trial
  (accrual, funding, supply); or anyone stopped a trial of it naming a market withdrawal or health authorities' demands
  (rimonabant, NCT00603109, beside Sanofi's trials stopped on such demands in 2009). Measured on run 47190096579 and read
  match by match before keeping: 23 → 45 issued records. A first version (any shared treatment, same organisation)
  flagged 36 more; reading them showed common drugs given beside the tested one (cisplatin, rituximab, cyclophosphamide)
  at large centres, so only a treatment few organisations test matches, and a regulator's procedural notes do not.
  Test: `test_one_sponsors_drug_stopped_twice_in_months_is_one_decision_whatever_the_words`.
- **`efficacy_claim_on_a_safety_only_trial` narrowed**: reading the 15 listed entries showed 12 registered an efficacy
  outcome as a secondary outcome (response rate, PFS, DAS28, "efficacy of hydroxyurea"), so their stop may rest on
  their own result and `yes` can stand; the class now holds only trials with no efficacy outcome at all (3), by the
  mapper's own outcome tests, and is flagged, to be read, not exact (an investigator's own observation is not outside
  evidence). The 12 leave the class through `review/known-problems-withdrawn.json`, carried into the store's
  `withdrawn_listings` with the reason; the tool refuses any listing that would leave silently. Test:
  `test_the_safety_only_class_matches_every_phrase_the_mapper_writes_and_only_trials_with_no_efficacy_measure`.
- **The answer field says what it is**: `answer_if_confirmed` (was `answer_by_the_format`): the answer the format gives
  if a reading confirms the stop rests on outside evidence. The format's validator works the record's answer out from
  the classifier's stop reasons and gave `yes`, so "by the format's own rule" was not true of the validator (A-91's
  first finding); version 2 records a confirmed reading by DeepFind's named rules (format 0.1.3). 48 records.
  Test: `test_the_two_classes_that_change_the_answer_say_so` (dropping the answer passed every test).
- **The format checkout moved to v0.1.3 (ce6ba93)** in all four workflows; 0.1.3 changed no field (id-check reads as the
  lookup does; the spec's path for outside evidence).
- **Same-day registration** is registered in advance ("on or before", as the format says): a test holds it (A-91: `<`
  for `<=` passed every test).

## 2026-12-05, late night: format v0.1.2

- The format checkout moved to v0.1.2 (9baa6de) in all four workflows that check records with it. 0.1.2 changed no field:
  `id-check` reads one pasted ID as DeepFind's lookup does (quotes, brackets, punctuation after it, fullwidth or
  other-script digits, invisible characters), found by the sixth blind read. The pipeline does not call `id-check`, so no
  run output changes.

## 2026-12-05, night: the sixth blind read's pipeline items

The sixth blind read (A-90) of the fix round found that a scan weakened to miss some records passed the baseline (which
fails only on rises), that a gold item's class scan could be switched to another scan that also found its record, and that
issued records two scans find were listed under no known-problem class.

- `review/scan-examples.json`: for every scan, records of the accepted run it found (and every open gold item's record
  under each scan it names); `review/gold_scans.py` fails if a scan stops finding one the run holds, if a scan has neither
  examples nor a reason it found none, or if an open gold item names a scan it is not an example of. Tried both ways on run
  47190096579: as it is, it passes; with stop_on_another_trial made to skip XL999 and NCT02310763 switched to
  groups_overlap, it fails on both. Test: `test_every_scan_keeps_finding_its_examples_and_a_class_scan_changes_only_with_them`.
- `review/known_problems.py`: three classes (`two_treatments_read_as_one` 10, `registry_entry_named_in_the_sentence` 2,
  `one_measure_of_several_named_alone` 26); classes with no issued record are left out; the two classes that make a
  record's `yes` wrong say the format's answer (`answer_by_the_format`: unclear; 38 records). 154 of 240 listed.
- Scan `measure_one_of_several` (with the registry entries): one of several primary outcomes named alone (XL999,
  NCT00304590, "measuring Response rate" beside "Safety and tolerability"); 287 on run 47190096579, its baseline. Test:
  `test_one_of_several_primary_outcomes_named_alone_is_found`.
- The format checkout moved to v0.1.1 (67abc39) in all four workflows (4532fa1); README figures corrected (468 tests, 103
  gold items, the selection as runs.json gives it).

## 2026-12-05: the lesson audit's fix round, part 1: every check runs, and the issuing step checks again

The lesson audit (`claude/loop/lesson-audit.md` in the Deepfind.com project) found that 14 of 23 scans ran in no workflow,
ten scans had no test, the issuing step trusted a file made by hand, five open gold items' classes had no scan, nothing
was pinned, and the checker's brief allowed a programme's stop to count against one trial.

- **Checker brief v5.1** (f195d0d, b99f6d6): the format's own rule, quoted from SPEC: a parent, extension, sibling or
  same-programme study is another study, and a record counting it against its claim is `wrong` unless the source shows
  this trial's own data were the evidence. Gold items for TAK-559 (NCT00762957, NCT00762684) and XL999 (NCT00277316),
  open; `review/gold.py` refuses expectations it does not check. Tests: `test_an_expectation_gold_py_does_not_check_fails_the_run`
  and the SPEC-sentence test in `tests/test_gold.py`. Lesson L-audit-13 (a question asked of Web that SPEC already settled).
- **Known problems** (43b1ec4): `review/known_problems.py` measures every class found so far on the issued records and
  writes the store's `known-problems.json` (142 of 240 then; 145 with the three classes below).
- **Every scan runs on every run**: the three run workflows run all scans and fail if any count rises above the last
  accepted run (`review/scan-baseline-ctgov.json`, `-forrt`, `-nullreg`); the ClinicalTrials.gov run gives the scans its
  registry entries. 13 record scans and 3 registry scans added (listed in `review/scans.py`); on run 47190096579 they find
  between 53 (a registry entry's number in the sentence) and 5,926 (a plural subject with a singular verb) records. (This
  entry first said "between 5 (phase)" and that none of these was issued without being listed as a known problem; the
  sixth blind read found both false: the phase scan finds 5,279, and 12 issued records two of these scans find were listed
  under no class. Corrected the same night, below.)
- **Three escape classes get scans** (L-ctgov-45): `harm_measure_met` (34; NCT00526890 "Grade 3-4 Esophagitis"),
  `operation_in_safety` (26; NCT01611662), `combination_split` (152, read before mapper 0.13; NCT00420355). Every open gold
  item now names its class's scan (`class_scans`), or says why none can exist (`no_class_scan`: NCT01230827); the run checks
  each still finds its record (`review/gold_scans.py`).
- **The issuing step runs every scan and the open gold items itself**, with the registry entries, and refuses a draft any
  scan finds, a ClinicalTrials.gov draft whose entry it was not given, or any draft when the scans were not run;
  `review/issuable.py` needs the entries too. Tests: `test_the_scans_and_open_gold_items_run_again_at_issue_and_refuse_on_their_own`,
  `test_main_runs_the_scans_with_the_registry_entries_and_refuses_a_draft_a_scan_finds`,
  `test_clinicaltrials_records_are_not_cleared_without_their_registry_entries`.
- **Every scan has a test** (`tests/test_scans_cuts.py`, 21 tests), and a test fails if a scan in `NAMES` is named by none.
- **Pins**: actions by commit (checkout v5.1.0, setup-python v6.3.0), the format checkout by commit (b3f2bbd), libraries by
  the versions the last runs installed (`requirements.txt`; torch 2.15.0, transformers 5.25.1, huggingface_hub 2.5.0,
  pytest 9.2.0).

- **The run's figures are written by the issuing step** (`review/issue.py`, A-89: runs.json's figures were typed and
  could be raised unseen): trials read from `--studies`, records and how many count against their claim from
  `--records`; a run already in the store's `ledger/runs.json` must have exactly these figures or nothing is written.
  Recomputed for run 47190096579 from its files: 51,970, 30,321, 1,764 / 1,073 / 27,484, as the store has them. Tests:
  `test_figures_for_a_run_that_differ_from_its_files_are_refused_before_anything_is_written`, and the figures in
  `test_main_writes_sharded_files_and_the_ledger_and_never_writes_an_id_twice`. The mapper's name no longer takes a full
  stop after its number.

No record changes: these are checks. The next run's counts are measured against run 47190096579's.

## 2026-12-05: the worked examples' IDs are never issued

Web, 5 Dec, after DeepFind's third blind read of its site: `DF000000000195` and `DF000000000292` were kept for DeepFind's
records of the two worked examples' studies, but such a record would hold what the mapper writes, not the example in the
format's spec that a model may have learned. `review/issue.py` now never issues numbers 1 and 2; those studies take
ordinary numbers. Test: `test_the_examples_ids_are_never_issued_even_to_their_own_studies`. No issued record changes
(neither number had been issued). Format 0.1.1 (4181eef) and the store say the same.

## Day 8 (2026-12-03): the first permanent IDs

`review/issue.py` is the only step that turns a draft into an issued record. It checks everything again, whatever earlier
steps said: `review/issuable.py` cleared the draft; the gate's ledger holds `ok` for exactly what a reader sees in it now;
a separate agent read it blind as `ok`; its source record has no ID yet; the issued record validates against format 0.1
with the same content hash as the draft and no draft ID left in its text. Numbers run in order from the store's ledger,
in source order within a batch; 1 and 2 stay reserved for the format's two worked examples (`DF000000000195`,
`DF000000000292`) and go only to exactly those records. Tests `tests/test_issue.py` (5).

First issue, from run 47190096579 (mapper 0.12) at pipeline 6b85ce0: 240 trial records, numbers 3 to 242,
`DF000000000389` to `DF000000024251`, written to the record store `webspider999/deepfind-records` (c4709b9) with one
ledger line each (draft ID, run, checks, the blind reader). The store's own check (`tools/check_store.py`) runs on every
push: every record validates and sits at `records/<number // 1000>/<ID>.json`, matches its last ledger line, and no
number or source record is used twice.

## Loop run 1, rounds 2 to 4 (2026-12-01 to 2026-12-03): ClinicalTrials.gov mapper 0.10.1, 0.11 and 0.12, FORRT mapper 0.6.2 and 0.7, Null Registry mapper 0.4, the gate

Round 2 read the 0.10 run and fixed it (0.10.1, FORRT 0.6.2); its reader audit of 247 records found 50 of 102 trial records
counting against their claim misleading or wrong. Web chose to build the trial records on the registry's own words (0.11,
round 3); its audit of 291 records still failed the gate (42 of 115). For round 4 Web chose a model to check every record that
counts against its claim or is unclear before any ID, and, after a test of Claude Haiku, Sonnet and Opus 5.5 against the
session's audit agents on 60 records with known answers, Opus 5.5 to run it. 0.10.1 and 0.11 were re-mapped, not run.
Lessons: the Deepfind.com project, `claude/loop/` (L-ctgov-32 to 44, L-word-11 to 16, L-forrt-15 to 20, L-nullreg-6 and 7).

### ClinicalTrials.gov mapper 0.10.1 (round 2)

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | The own-ID rule cleared outside evidence on the first phrase it found (9 trials moved `unclear` to `yes`) | NCT00848107 TDE-DU-201; NCT03642132 B9991010 | One function reads every phrase, with the trial's own IDs set aside, on every path | gold NCT00848107, NCT03642132 |
| 2 | Factorial trials skipped the head-to-head and background holds (53 published) | NCT00147355, NCT00217217 | A factorial design skips only the background rule for the other factor's placebo | |
| 3 | "added to" a treatment itself (63 claims) | NCT05551117, NCT00450333 | The added part is diffed against the base | |
| 4 | Fit order cut names first (6,376 cut summaries) | NCT00031798 | Phase, enrolment and wording go before a name is cut | |

### ClinicalTrials.gov mapper 0.11 (round 3, Web: "lets do B")

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | Rebuilding the trial from registry fields lost the title's population, the main treatment and the comparison (round 2: 71 of 212 audited lost the population) | L-ctgov-38 | The first line quotes the registry's title and stop reason and says whose reading it is; the claim names the trial by its title | `test_v011_*` |
| 2 | The round-2 regressions: title order, settings, variants, the measure dropped, "people with" | L-ctgov-35 to 37, L-word-12, 13 | Gone with the rebuilt line | gold items |
| 3 | 0.11's own-ID rule took drug codes, other trials' numbers and parent studies for the trial's own (9 of 19 moves wrong, found before commit) | NCT06029439, NCT03909295, NCT00853762 | The end of an ID only; a title's bracketed name only when letters only and not a condition, treatment or parent study | `test_v011_a_drug_code_or_a_parent_study_is_not_the_trials_own_id` |
| 4 | Outside phrases on the trial's own drug, on what a stop covered and on a comparison | NCT04931862, NCT02588261, NCT05085366 | Not outside evidence | `test_v011_the_trials_own_drug_and_what_a_stop_covered_are_not_another_study` |
| 5 | Quotes cut before the words their reading rests on (237 counts-against records) | NCT03174522 "recommendation to…" | The quote starts at the sentence or clause that holds them | `test_v011_a_cut_stop_reason_keeps_the_words_its_reading_rests_on` |
| 6 | A cut dropped the word it ended on | NCT00086684 "continuation was" | The word is kept | `test_v011_a_cut_keeps_the_word_it_ends_on` |

Effect on all 46,259 classified trials (re-map): 30,300 records, 1,764 count against their claim, 1,074 `unclear`, 4,131 held.
Round 3's reader audit: misleading or wrong in a random 30 counting against fell from 18 to 7; not clean.

### ClinicalTrials.gov mapper 0.12 (round 4)

Found by the checker test (Claude Opus 5.5 found four records the main session had verified as clean) and round 3's audit
of 0.11's own rules. The rules' judge is `rules:deepfind-ctgov@0.12`.

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | A result in several rows showed only the first, as if it were the whole result | NCT00603408 "Complete response: 2" of 5 (rows 2, 3, 0, 0); NCT01055067, NCT01931462 | Every row, by group (up to six rows and four groups, the rest counted) | `test_v012_a_result_in_several_rows_shows_every_row` |
| 2 | Two primary outcomes with one title counted as one | NCT03889704 "(and 1 more)" of three | Every outcome but the one named is counted | `test_v012_two_outcomes_with_one_title_are_both_counted` |
| 3 | ", not on this trial's" and ", not showing whether it worked" were false where the other study tested the same treatment (1,074 records) | NCT05439941 parent EDP1815 trial; NCT01251354 NCT00910091, BN83495 in the same disease | Both tails dropped | `test_v012_another_study_of_the_same_drug_keeps_what_it_found_and_no_false_tail` |
| 4 | Quotes cut before what a study found (38) | NCT05439941 "did not meet the…"; NCT03263091 | The key grows to what was not met; the title is cut before the quote goes below its key; a quote ends at a full stop rather than on a next sentence's first word | same |
| 5 | A cohort's stop read as the trial's | NCT00979134 "Termination of study enrolment to Part C, Cohort 3" | The quote keeps the part, cohort or arm a stop covered | `test_v012_a_stop_of_one_cohort_keeps_those_words` |
| 6 | The trial itself or a study not yet run read as another study | NCT04594681 "this Phase 1 study", NCT02372240 "Study put on full clinical hold", NCT04836117 "the larger study" | Not outside evidence; a "lead study" is | `test_v012_the_trial_itself_or_a_study_not_yet_run_is_not_another_study` |
| 7 | Harm in the placebo arm or in one group counted against the treatment; an efficacy failure read as harm alone | NCT00387348, NCT00589693, NCT01813643 | Held; "lower cure rates" and "effects ... not obvious" are efficacy failures | `test_v012_harm_in_one_group_or_the_placebo_arm_is_not_counted_against_the_treatment` |

Effect on all 46,259 classified trials (re-map against 0.11): 7 trials move, each read beside its registry entry and right
(3 more held, NCT02372240 counts against its safety claim, NCT04476797 becomes `unclear`); 30,295 records, 1,762 count against
their claim, 1,071 `unclear`, 4,136 held; scans: false_tail 1,074 to 0, result_cut 38 to 4, reason_cut_early 183 to 109,
measure_missing 1,250 to 1,033. Gold: 71 of 71 (18 new items, 5 of them must-not items for 0.11's widened rules, L-check-12).

### FORRT mapper 0.6.2 and 0.7, Null Registry mapper 0.4 and 0.5

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| F1 | A hold applied per row split one attempt into a held and a published part (0.6.2) | 3 records | The whole attempt is held | `test_v062_when_one_effect_of_an_attempt_is_held_the_whole_attempt_is` |
| F2 | FLoRA quotes cut before what the replication found (101) (0.7) | DF920000047194, DF921000029991 | The cut keeps the result words (`fit_words`, `cut_at_word`) | `test_v07_a_cut_quote_keeps_what_the_replication_found` |
| N1 | An applies-sentence ending in ";" quoted with ";." (0.4) | DF933315429157 | The sentence ends there | `test_v04_a_sentence_ending_in_a_semicolon_ends_there` |

| N2 | The gate's first run (Opus 5.5, `unclear`) and its blind audit found four first lines a reader could not use (0.5) | DF933120796038 "(e.g" cut as a sentence; DF936120528992 "Trying to on error, retry"; DF931630859645 "blocked by an outside constraint" and no reason; DF937129493795 cut inside an aside | An abbreviation ends no sentence; "Trying to" only before a verb; the record's own words in a shorter quote before the mode's wording, with a shorter source label; an aside in brackets goes first, marked "…" | `test_v05_*` (3) |
| N3 | A sentence saying where it applies stayed under does_not_apply_when when it was not first (0.5) | DF931013926162 "Fully applies to standard CPython pure-Python workloads." | Every applies-sentence goes with what it was tested on; the whole note is kept in `original_labels` | same |

Effect of Null Registry 0.5 on the 31 records: 5 summaries and 1 does_not_apply_when change; no claim changes.

Open from round 3: FReD findings cut mid-phrase (scan cut_headline 76), FLoRA's "robustness challenges", FReD's own description naming the wrong manipulation; the gate holds them meanwhile.

### The gate (round 4)

| # | What | Change | Test |
|---|---|---|---|
| G1 | A model checks every record that counts or is unclear (Web: Opus 5.5) | `review/checker.py --batch`: the Message Batches API at half price; both batches' worst case must fit under the cap, at most $100; cache reads and writes priced as billed; write-ups up to 4,000 tokens (2 of 60 at 2,500 came back cut) | `test_the_gate_*`, `test_a_run_may_not_ask_for_more_than_the_workspace_limit` |
| G2 | A record is checked once | `review/gate.py`: fingerprint of the record, its source entry, the model and the brief's version | `test_checked_records_are_not_sent_again_until_the_record_source_model_or_brief_changes` |
| G3 | Brief v5 | Four checks the agents missed: another study of the same treatment, what a stop covered, posted results with several rows, counts; short write-ups for `ok` | |
| G4 | No issue any check has caught may ship again (Web, 3 Dec) | The run workflows stop before writing records if a gold item or a zero-held scan fails (`review/gold.py --quiet --allow-missing`, `review/scans.py --zero`); gold items say what a record must and must not say | |

| G5 | A finding confirmed before its fix had nowhere to live but a bank, and could be forgotten (Web, 3 Dec: "all the loops are never forgotten") | the gate's holds and the blind audits of round 4 | Every confirmed finding goes into the gold set at once; still to fix, it is `"status": "open"`: checked and reported on every run, never failing it; the commit that fixes it marks it fixed, and from then on a break fails the run. 9 open items from round 4 | `test_an_open_finding_*` (2) |

| G6 | The gate passed 2 misleading records in 100 (blind audit of the gate's passes, 3 Dec: 4 agents, brief v5, seed 20261204; calibration 4 of 4 caught): first lines that read complete but are not. AIM-HIGH NCT00120289 "measuring Composite End Point of CHD Death," for a five-part composite; NCT02510911 "Caffeine added to Radiopaque marker", a marker every arm swallowed for an X-ray. 4 more unclear: NCT00905398 "toxicity and low…", NCT01601873 "Propaten…" (no condition, result cut), NCT00300885 "(BAY)" for "(BAY 43-9006)", NCT01416181 "…With Secondary…" | blind audit (A-67 to A-70) | Seven scans (`measure_cut_silent`, `title_altered`, `procedure_as_base`, `reason_dangling`, `no_condition`, `groups_hidden`, `groups_overlap`) and `result_cut` widened to "did not meet the study criteria"; 6 open gold items (15 open). `review/issuable.py`: a record takes a first ID only if the gate passed it, no scan finds it and no open gold item names it; every scan blocks by default, including any added later, unless `review/issue-allow.json` lists it as a known limit with who agreed, when and why. On run 47190096579: 752 passes, 322 issuable, 430 blocked (measure_missing 279, no_condition 160, measure_cut_silent 29, groups_hidden 15, reason_cut_early 13, groups_overlap 10, open gold 7, reason_dangling 6, result_cut 3, title_altered 1, procedure_as_base 1; a record can be in several) | `tests/test_issuable.py` (11) |
| G7 | Every record cleared for a first ID read blind before issue (Web, 3 Dec 17:02: "go with the reccomendation"): 46 read in the earlier samples, 276 by 11 agents (A-71 to A-81, seed 20261205; calibration 11 of 11 caught). Of the 322: 312 `ok`, 3 misleading (NCT00550498 retinal detachment read only as lack of efficacy; NCT00930020 ischaemic stroke shown as stroke; NCT00900549 EARTH's narrow-QRS population shown as heart failure), 7 `unclear` (stop quotes cut mid-phrase or at the front: NCT00991887, NCT01032915, NCT03030131; first lines naming no treatment: NCT00890097, NCT00102791, NCT00082212; unexplained posted rows: NCT01319539) | blind full read (A-71 to A-81) | `measure_cut_silent` without its qualifier exemption (any cut without "…"); `reason_dangling` widened to words that need the next; new `reason_cut_front`, `no_treatment`, `harm_unread`; `result_cut` reads "did not show"; 10 open gold items (25 open). On run 47190096579: 240 issuable, every one read blind and `ok`; 512 blocked (measure_missing 279, no_condition 160, no_treatment 88, reason_dangling 58, measure_cut_silent 56, reason_cut_front 19, open gold 17, groups_hidden 15, reason_cut_early 13, harm_unread 13, groups_overlap 10, result_cut 5, title_altered 1, procedure_as_base 1) | `tests/test_issuable.py` (15) |
The gate's test on the 60 records (workflow `checker`, run 47187230305, brief v5): every bad record held (34 flagged, 2 write-ups cut at the token limit and held as unparsed), $1.46 at batch price, about $0.024 a record, 4 minutes.

## Loop run 1 (2026-12-01): ClinicalTrials.gov mapper 0.10, FORRT mapper 0.6, Null Registry mapper 0.3

Found by Web's question on NCT00366301 ("Is it saying that metformin doesn't work in type 2 diabetes?"), the design track's check of prototype v153, and the first reader audit: three agents read 112 records blind as a newcomer, an AI model and a specialist would (12 wrong, 33 misleading, 16 unclear on checking). Every class was counted on the whole run before fixing; the lessons are in the project's `claude/loop/` banks. The rules' judge is `rules:deepfind-ctgov@0.10`. New gate: `review/gold.py` with `review/gold-ctgov.json` (22 trials whose right reading is known); every escape adds an item.

### ClinicalTrials.gov mapper 0.10

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | The sentence never said what the trial measured (26,048 records), so "a trial of metformin in diabetes was terminated for lack of efficacy" read as "metformin does not work" | NCT00366301 measured C-reactive protein | ", measuring <the first outcome about whether it works>," in every sentence, its qualifiers cut first, never mid-word or inside a bracket; "measuring only safety" / "mainly safety" | `test_v010_the_sentence_says_what_was_measured_and_whose_reading` |
| 2 | "for what a model reads as" meant nothing to a newcomer (every summary) | reader audit, all three batches | "; an automatic classifier read its stop reason as …", "; DeepFind's fixed rules read its stop reason as …" | same |
| 3 | An add-on trial's claim named only the added drug, so it read as the drug tried alone (136 counts-against records) | NCT01911325 "Buparlisib meets … PFS" (added to docetaxel) | What every arm gets beside a comparison arm is named: "Buparlisib added to Docetaxel" | `test_v010_what_every_arm_gets_is_what_the_treatment_was_added_to` |
| 4 | A drug every arm got was credited as tested (30 counts-against records); "is metformin safe" listed a TAK-559 safety stop | NCT00762957 "TAK-559 and metformin"; NCT00080119 TMP/SMX in every arm; NCT00249899 lapaquistat and statins | A joined name is split into what the comparison arm lacks and what it also gets; a placebo of a drug does not give the drug | same; `test_v010_a_placebo_of_a_drug_does_not_give_the_drug` |
| 5 | Factorial trials lost a factor or read as one combination (231 records) | NCT00366301 insulin glargine dropped (its "plus placebo pill" arm read as a control); NCT00721110 | Every factor named, "(each tested on its own)"; held when it counts against its claim | `test_v010_a_factorial_trial_names_every_factor_and_is_held_when_it_counts` |
| 6 | A toxicity stop was put on the drug added to the trial's own subject | NCT05930951 balstilimab after OBT076 | Held when every arm gets the trial's subject and the stop names no drug (not for "X with or without Y" titles) | `test_v010_harm_in_a_trial_of_the_main_drug_with_or_without_another_is_held` |
| 7 | A comparison of doses, routes or schedules of one treatment counted against the treatment | NCT00343096 buccal lorazepam worse than IV; NCT00136591 two bortezomib schedules | Held when every arm of a randomised trial gets it and an arm is the active comparator or the title compares (not "noncomparative" dose trials, NCT00994214) | `test_v010_a_comparison_of_one_treatment_is_held` |
| 8 | A treatment the title names was missing from the claim | NCT00558922 carboplatin and paclitaxel; NCT03791398 nivolumab | Held when it counts or is unclear; the registry's own intervention indexing and abbreviations are read first; an other name that extends the name ("ONC201 + Nivolumab") is used | `test_v010_a_treatment_the_title_names_and_the_interventions_do_not_is_held`; `test_v010_names_without_trailing_tags_and_dose_levels_with_their_fuller_name` |
| 9 | Stop reasons read against their meaning | NCT03100409 less toxicity counted as harm; NCT04610879 a pilot's stop/go criteria; NCT03285646 and NCT04052204 the trial's own protocol code read as another study; NCT00597649 "The 001 trial" | Benefit stops held as success; pilot criteria held; the trial's own IDs are never another study; "the 001 trial" is outside evidence | `test_v010_stop_reasons_read_for_their_direction`; `test_v010_the_trials_own_code_is_not_another_study` |
| 10 | The registry's automatic MeSH indexing carried as conditions | NCT00721110 a hysterectomy trial tagged "Agnosia" | A term is kept only where it shares a word with a listed condition or keyword | `test_v010_condition_entities_keep_only_terms_that_match_a_listed_condition` |
| 11 | Names with trailing tags, dose levels, doses of one drug, codes | "… (Arm A)" (11 records), "Dose level 1 ONC201 625mg", "Atropine 0.1% … and Atropine 0.01% …", DS102 | Tags and dose levels off; doses of one drug are one name; a code reads with the registry's drug name | same |
| 12 | A comparator named in the arm's own text was claimed as tested | NCT01386008 "comparator senofilcon A worn in the other eye" | Left out; held when the stop counts or is unclear | `test_v010_a_comparator_named_in_the_arm_is_not_tested` |
| 13 | Supportive-care and prevention drugs read as tried on the disease | 140 counts-against records | "a supportive-care trial … In people with <condition>" | `test_v010_supportive_care_is_tried_in_people_with_the_condition` |
| 14 | Posted results and the registry's own summary were left out (8,851 records said results were posted) | reader audit | The first primary outcome's posted values in the outcome; `briefSummary` and `officialTitle` in `original_labels`, for readers and Kelp, as the aim, never a finding; the fetch asks for both | `test_v010_posted_results_and_the_registry_summary_are_carried` |
| 15 | Outside evidence read as telling nothing | 1,174 `unclear` records | "resting on another study's result, a finding of that study, not of this one" | updated outside-evidence tests |

Tried and reverted: withdrawn trials as `abandoned`. Format 0.1 allows `stop_reasons` only on `stopped_early`, so 698 fetched trials fell invalid; the sentence already says "withdrawn before enrolling anyone", and format 0.2 is asked to fix it.

Effect on the 4,560 fetched trials (every trial that counted against its claim in the 0.9.3 run is among them): 97 that counted against their claim are held (47 comparisons of one treatment, 23 title names a missing treatment, 15 factorial, 8 harm on an added drug, 2 pilot criteria, 1 a comparator in the arm, 1 a benefit stop) and 1 becomes `unclear`; 8 `unclear` are held; 1,416 claims and every summary change. Gold set 22 of 22. Known limits: about 11% of sentences still cannot fit the measure in 300 characters (the claim names it); about 5 of the 23 title holds are brand or code names the registry does not index (held, not misstated).

### FORRT mapper 0.6

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | A mixed result counted against its claim (734 records) | FLORA-000018 replicated four of five findings | `counts_against_claim` "unclear" with `failure_degree` "partial" | `test_mixed_is_partial_judged_by_the_source` |
| 2 | A finding of no effect said "did not hold" when the replication found none either (0.4's B9 wording assumed it had) | fe02176, p = .679; 11 records | Held for a person | `test_v06_a_null_finding_whose_replication_also_found_none_is_held` |
| 3 | FLoRA's own record of the outcome dropped (332 records) | FLORA-000018 | "As FLoRA records the replication's outcome: …" | |
| 4 | A statistic quoted as the authors' words (27) | "In their words (p. 2): \"P value: .667\"" | "The statistic the replication's authors report (p. 2): …" | `test_v06_a_statistic_is_not_quoted_as_words` |
| 5 | A title that argues against something used as "its central finding holds" | DF920000143709 "A Cautionary Tale"; 28 records | Held for a person | |
| 6 | Headlines cut mid-phrase (300) | check of v153, item 3 | The whole finding before the authors' names | |
| 7 | "DV" unexplained | DF910000545823 | "dependent variable" | `test_v06_dv_is_spelled_out` |

Effect on the 0.5 run's sources: 2,037 records (was 2,078; 28 and 13 held), 1,277 count against their claim (was 2,036), 758 `unclear`; cut headlines 300 to 190.

### Null Registry mapper 0.3

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | The claim said the approach twice (check of v153, item 4) | DF936133866007 | When the goal already holds the approach, it is said once: "It is possible to <goal> (the approach the deposit tried)." (4 of 31) | `test_the_claim_is_one_statement_not_a_form` |
| 2 | Code shown with its backticks | DF936133866007 | Marks dropped in DeepFind's sentences | same |
| 3 | "Null Registry deposit" meant nothing to a newcomer | reader audit | "one entry in the Null Registry, a public log of failed approaches" | `test_fields_map_as_the_format_table_says` |

Effect: 31 records, 4 claims change, none left out.

## ClinicalTrials.gov mapper 0.9.3 (2026-12-01)

Found by scanning every treatment name in the 0.9.2 run's claims for a part, group or arm tag left on it. The rules' judge is `rules:deepfind-ctgov@0.9.3`.

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | A tag before a semicolon stayed on the name | NCT04099667 and NCT04815967: "Phase 2; Low Dose MYOBLOC (15,000 Units)" and "Phase 2; High Dose MYOBLOC (20,000 Units)" | A semicolon after the tag is taken off like a colon | `test_v092_part_tags_without_a_colon_leave_the_names` (a tenth case) |

The only name the scan still finds with a tag on is "Group 1 or Orencia treated group" (NCT01717846), kept as written on purpose: what follows the tag joins two names. Effect on the 4,534 fetched trials (registry entries of the two: run 46711720328): those 2 claims change and nothing else. Effect on the full run (GitHub run 46712075332, commit f881614): exactly those 2 claims change, as re-mapped; 30,476 records, 1,859 counting against their claim, 1,174 `unclear`, 27,443 `no`, 3,955 held, 230 read by the rules (`rules:deepfind-ctgov@0.9.3`); no two records share a sentence; the tag scan finds no name with a tag left on but the one kept on purpose. This is the run Day 8 issues IDs from.

## ClinicalTrials.gov mapper 0.9.2 (2026-12-01)

Found by reading the 0.9.1 run (GitHub run 46697534188) against the 0.9 run, with the registry entries of the 1,007 trials not fetched before (run 46697593481), so that every trial with an intervention on the procedure list was read beside its arms; and by scanning every name the 0.9 run's claims give for a part, group or arm tag left on it (registry entries of the 56 such trials not yet fetched: run 46698789052). The rules' judge is `rules:deepfind-ctgov@0.9.2`.

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | 0.9.1 named a study procedure given in its own arm beside the arm under test | NCT00873886 "Oseltamivir (Tamiflu) and Blood Draws" (the blood draws are an "Esterase" arm filed as other); NCT04354025 the donor's leukapheresis beside the recipient's chemotherapy and NK cells; NCT03694548 a survey beside the yoga programme it asks about | A procedure in its own arm is what that arm tests only when the treatment is not given in an arm filed as experimental, or the procedure's own arm is filed as experimental too (two examinations compared, NCT00755599, stay) | `test_v092_a_procedure_in_an_arm_beside_the_experimental_arm_stays_out` |
| 2 | An arm that only measures before and after another arm's treatment was read as an arm under test | NCT03895658 claimed "MRI and MagPro TMS stimulator and coil (and 1 more)" can be used safely; its "MRI" and "TMS" arms, filed as experimental, are "neuroimaging pre and post ECT treatment" and "measurements of cortical excitability pre and post ECT treatment" (0.9 named the TMS too) | An arm whose description says it measures before and after another arm's treatment, naming that arm, is not under test when anything else is named; it was the only such trial among the 4,532 fetched | `test_v092_an_arm_that_measures_before_and_after_another_is_not_under_test` |
| 3 | Claims named treatments with the registry's part, group or arm tag still on | 60 records of the 0.9 run, all but 4 `no` or `unclear`: "Part 1 OMS302 and Part 2 OMS302" (NCT02093689), "Stage 1 Active Methylenedioxymethamphetamine and Stage 2 Active Methylenedioxymethamphetamine" (NCT00252174), "Arm B-Ipilimumab …" (NCT01984255), "Phase Ib - nivolumab" (NCT03307603), "Part B, Cohort 1- VS-4718, …" (NCT02651727), "Arm A Double-blind Phase: TMC207" (NCT01600963): 0.9's rule took a tag off only before a colon or a spaced dash | A tag is taken off with no colon after it, before a dash with or without spaces, with a bracket after it, or several in a row ("Part B, Cohort 1-"), and a design word before the name ("Double-blind Phase:"); the same treatment is then named once. Not when what follows joins two names ("Group 1 or …") or is a bacterium's group ("Group B Streptococcus") | `test_v092_part_tags_without_a_colon_leave_the_names` (9 cases) |
| 4 | A control behind a part tag was named as the treatment | NCT05449665 "Control and High Fibre (and 1 more)" from "Phase 1 - Control" | The control, group and procedure checks also read the name without its tag | `test_v092_a_control_behind_a_part_tag_is_a_control` |

Effect on the 4,532 fetched trials, re-mapped with the 0.9 run's labels: 26 claims change, no count changes and nothing moves between held, skipped and mapped. Effect on the full run (GitHub run 46704772281, commit 84c8acd): exactly the same 26 claims change, word for word as re-mapped; 30,476 records, 1,859 counting against their claim, 1,174 `unclear`, 27,443 `no`, as in 0.9.1; no two records share a sentence. Reading it found two more names with the tag left on, before a semicolon, fixed in 0.9.3.

Known limit: NCT04450212 still names "Buccal Swab Collection for DNA Isolation" beside the vitamin K it tests: the registry files the swab, a screening step, as an experimental arm of its own, and nothing in the arms tells it from a procedure under comparison. It is a `no` record, and 0.9 named it the same way.

## ClinicalTrials.gov mapper 0.9.1 (2026-12-01)

Found by reading the full 0.9 run (GitHub run 46687534298) against the 0.8 run trial by trial. The rules' judge is `rules:deepfind-ctgov@0.9.1`.

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | 0.9's wider list of study procedures took a compared procedure out of a comparison | NCT00755599 compares "no-stirrup vaginal examination" with "Vaginal speculum examination done with stirrups": 0.9 left the first out as an examination, the trial was no longer read as head to head, and its claim named only the second; NCT04180566 "Ultrasound Examination" against antenatal testing likewise; on the fetched trials, NCT00511160 (two biopsy techniques) and NCT04770714 (breast MRI against contrast mammography) | A procedure given only in arms that give no treatment is what those arms test, and stays; a procedure every arm gets beside the treatment is still left out (NCT02710422's EPIC 26) | `test_v091_a_procedure_an_arm_gives_on_its_own_is_what_it_tests` |

Effect on the 3,469 fetched trials, re-mapped with the 0.9 run's labels: NCT00511160 and NCT04770714 are held as head to head again; 3 claims change (NCT02744651 names both biopsy methods it compares; NCT04007640 names both MRI protocols; NCT03694548 also names its Part A survey, given in its own arms). Effect on the full run (GitHub run 46697534188, the same 51,914 trials): 30,476 records (30,483 in 0.9); 1,859 count against their claim, as before; the 7 trials whose compared procedures 0.9 had taken out (NCT00511160, NCT00755599, NCT01544452, NCT02655068, NCT02860078, NCT04180566, NCT04770714) are held as head to head again (1,462 such holds); 6 claims change, exactly as re-mapped locally on the 4,476 fetched trials. Three of those six named a study procedure given in a reference arm, fixed in 0.9.2 above.

## ClinicalTrials.gov mapper 0.9 (2026-12-01)

Found by reading the full 0.8 run (GitHub run 46679383581) before any ID is issued: every one of its 30,477 records compared with the 0.7 run trial by trial; all 1,287 claims that changed sorted by what changed; the registry entries of 1,448 trials fetched (runs 46683864413 and 46685474323: every counts-against trial, every changed claim, every move between held, skipped and mapped) and the changes read beside their arms; the Day 7 scans run again on all 1,861 counts-against records; the 4 trials that newly count against their claim read in full. The rules' judge is now `rules:deepfind-ctgov@0.9`.

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | 0.8's shared-treatment fix overcorrected: the backbone named first, the drug tested out of sight | NCT06571708 "Gemcitabine and Cisplatin (and 2 more interventions)" for "Gemcitabine/Cisplatin Plus Cemiplimab With or Without Fianlimab" (0.7 had claimed fianlimab); NCT00113386 "filgrastim and pegfilgrastim (and 6 more)" for "Cisplatin and Docetaxel With or Without Radiation Therapy"; the arm without the added treatment filed as experimental or other. Two rules tried on the 3,469 fetched trials fail: randomisation (it would claim fulvestrant for NCT03289039 "Neratinib +/- Fulvestrant", pembrolizumab for NCT06984328 acasunlimab) and the size of the shared set (it would drop tusamitamab in NCT04524689, magrolimab in NCT02953509). The registry cannot say which treatment is new | The claim says what the arms gave, as these trials' own titles do: "<shared> with or without <added>" ("rhuMAB-VEGF with or without docetaxel", NCT00066677; "LM-061 with or without Toripalimab", NCT04737122); "… with or without A or B" when each arm adds a different one ("INCB057643 with or without Gemcitabine or Paclitaxel"); not in a crossover, where every participant gets every arm; not when the added one is the same drug in another form (NCT02058407 capsule and solution). An arm filed as a comparator that gives the shared treatments alone still makes them the background (AIM-HIGH claims niacin) | `test_v09_a_regimen_with_or_without_an_added_drug_names_both`, `test_day7_a_treatment_every_arm_gives_is_background`, `test_v08_new_drug_alone_and_with_a_backbone_is_the_new_drug` |
| 2 | A name with a comma hid where it ends | NCT03063203 (counts against) "In Acute Myeloid Leukemia and Acute Myeloid Leukemia, Relapsed, Adult, Decitabine meets …"; NCT00434993 "In Respiratory Distress Syndrome, Adult, Albuterol Sulfate meets …"; NCT04393103 "Intralipid, 20% Intravenous Emulsion and …" | A condition or treatment name with a comma is quoted in the claim and the sentence ("In "Respiratory Distress Syndrome, Adult", Albuterol Sulfate meets …"); the registry's list stays as listed in `tested_on`; a phase or part tag before a condition leaves the sentence (NCT01898156 "Phase 2 Portion : Small Cell Lung Cancer(SCLC)") | `test_v09_a_name_with_a_comma_is_quoted` |
| 3 | Part and group tags at the start of names | NCT04374136 (counts against) "Part 1 Blinded - AL001 and Part 2 (OLE Treatment) - AL001"; NCT00787852 "Group 1: Radiation, Paclitaxel,Carbo, Dasatinib days 1-47 and Group 2: …" | A part, group or phase tag before a colon or dash leaves the claim's names ("AL001") | `test_v09_part_tags_and_group_names` |
| 4 | A cohort or phase named as the treatment | Counting against their claims: NCT03938337 "Cohort 1 Not Previously Treated and Cohort 2 Treated Previously can be used safely" (abemaciclib and pembrolizumab, stopped for pulmonary toxicity), NCT01499251 "Phase 1 Dose Escalation and Phase 1b (and 1 more intervention)" (macitentan); NCT04393948 "Phase 1 and Phase 2" | A tag followed only by words about the design or the participants, and "Ancillary Study", name no treatment; a trial left with none is skipped, never claimed for a cohort or guessed from its title | same test |
| 5 | Trials lost whose group label names the treatment in brackets | 0.8 skipped NCT04540848 "Group A (Exparel plus supraclavicular block)", NCT05519527 "Part 1 (STI-6129)", NCT02484937 "Group 2 (PCP Treatment)" | The brackets are the name; brackets that only describe the group ("Cohort 1 (triple-drug group)", NCT07000344) still name none | same test |
| 6 | Questionnaires, measurements and procedures named beside the treatment | NCT02710422 "Amniotic Membrane Placement and EPIC 26 (and 2 more)" (PSA Measurement, Sexual History Inventory for Men); NCT00608595 "celecoxib and protein expression analysis"; NCT04516538 "Mini Mental State Examination and 6 Minutes Walk Test"; NCT03276819 "Samples collection and Psychological and Sociological evaluation"; NCT06400264 "Echocardiography and Nivolumab"; NCT02419846 "digital rectal examination" | Measurements, inventories, EPIC scores, examinations, walk tests, test administration, evaluations, sample collection and sampling, echocardiography, MUGA scans, leukapheresis, sequencing, bone-marrow tests, protein-expression analysis and follow-up are left out when anything else is named (named alone, they stay) | `test_v09_procedures_and_questionnaires_beside_a_treatment` |
| 7 | The challenge named as the treatment | NCT02918266 "TAK-071 Scopolamine-Induced Cognitive Impairment Study" claimed "Scopolamine and TAK-071"; NCT00895245 (counts against) named cisplatin in an antiemetic trial "Preventing Nausea and Vomiting Caused by Cisplatin" | A drug the title names only as inducing or causing what is studied ("<drug>-induced", "caused by <drug>", "<drug> challenge") is left out when anything else is named; a drug the title also names in its own right stays (NCT01809340 "The Effect of Minocycline on Relapse After … Ketamine/Minocycline-induced Symptoms Response") | `test_v09_a_challenge_agent_is_not_the_treatment` |
| 8 | 0.8's menu hold held trials with no menu | NCT04577963 "enrolled to one of the following expansion cohorts"; NCT02367690 "randomized to one of the following treatment groups"; NCT04882072 "glucocorticoid taper at the investigator's discretion" | "One of the following" that lists cohorts, groups or doses, or follows "randomised to", is no choice of treatment; discretion holds only where the sentence offers an alternative (NCT04971187 "carboplatin or cisplatin at physician's discretion") | `test_v09_a_choice_must_be_between_treatments` |

Effect on the 3,469 fetched trials, re-mapped locally with the 0.8 run's classifier labels: 2 that counted against their claim are skipped (NCT03938337, NCT01499251: no treatment named); 7 held and 3 skipped trials become records that do not count (#5, #8); 1 is skipped (NCT04393948); 1,025 claims change, 247 of them counting against their claim: 725 to "with or without", the rest quoting names with commas and leaving out part tags, procedures and challenges. Every record validates; no summary exceeds 300 characters.

Effect on the full run (GitHub run 46687534298, 51,930 trials read, 1 Dec 2026): 30,483 records (30,477 in 0.8). 1,859 count against their claim (1,861): the 2 that named a cohort or a phase are skipped, as the local re-map said. 1,174 are `unclear`, 27,450 `no`. 10 held trials are now records (the menu holds that were no menu; head-to-head comparisons of procedures, see 0.9.1), 3 skipped trials are records (the treatment in a group label's brackets), and 5 `no` records are skipped (interventions named only "Cohort 1: Dose Escalation", "cohort 1 0.225g", "Pilot study", "Cohort 1 in Part A" or "Phase 1"). 3,859 claims change: 730 to "with or without" (49 of them counting against their claim) and 3,075 quote a name with a comma. The run matches the local re-map on every fetched trial but NCT05964413, whose registry entry changed between the two fetches. No two records share a sentence. The read of this run found the issue fixed in 0.9.1 above.

## ClinicalTrials.gov mapper 0.8 (2026-12-01)

Found by reading the full 0.7 run (GitHub run 46601718740) before any ID is issued: the Day 7 scans run again on all 1,878 counts-against records beside their registry entries (arms, claims, outside evidence), every claim checked against its measures and named treatments, and a fresh random 100 counts-against records (seed 20261201) read in full. The rules' judge is now `rules:deepfind-ctgov@0.8`.

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | The new drug was dropped and the backbone named | 0.7's shared-treatment rule took a drug every arm under test gives as the background, also when one arm gives it alone: NCT03323398 claimed durvalumab for mRNA-2416 alone or with durvalumab; NCT04157517 pembrolizumab for modakafusp alfa; NCT03135028 daunorubicin and cytarabine for entospletinib; NCT01034657 epoetin alfa for LBH589 (stopped for "lack of efficacy of single agent LBH589"); NCT01425970 daclatasvir for INX-08189; about 40 more in the counts-against set | A treatment every arm under test gives stays in the claim when an experimental arm gives it alone (the new treatment, tested alone and with something added); an arm filed as a comparator that gives it alone still makes it the background (NCT01464671 bivalirudin against heparin) | `test_v08_new_drug_alone_and_with_a_backbone_is_the_new_drug`, `test_day7_a_treatment_every_arm_gives_is_background` |
| 2 | The background named as the treatment | NCT00430677 (abatacept in lupus nephritis) claimed "Corticosteroids and Mycophenolate mofetil": its "Placebo+Corticosteroids+MMF" arm was filed as experimental | What a placebo arm or an arm labelled as a control also gets is the background when anything else is named (not a placebo-then-drug arm, whose later drug is the one tested); 0.8 also names abatacept-like add-ons in NCT00818389 (lithium, not riluzole), NCT01012297 (bevacizumab), NCT02699385 (domperidone) | `test_v08_background_of_a_placebo_arm_filed_as_experimental` |
| 3 | A dose comparison counted against the standard regimen | NCT01450696 (trastuzumab 10 against 6 mg/kg, both with capecitabine and cisplatin) counted against "Capecitabine and Cisplatin (and 1 more)": the comparator arm's "loading dose … followed by 6 mg/kg" was read as a placebo-then-drug design | "then", "followed by" and "after week" explain a control arm only beside a placebo, a sham or a wait; not in a single-group design, whose "comparator" arms are cohorts (NCT04287894) | `test_v08_dose_text_followed_by_does_not_explain_a_control_arm` |
| 4 | Continuing a drug against stopping it read as one treatment | NCT01867047 "ACE-I Continuation group and ACE-I Cessation group meets …" | Held as head to head when the names differ by a strategy word (continuing, stopping, early, late, restrictive, liberal …), not only by their first word | `test_v08_continuing_and_stopping_a_drug_is_head_to_head` |
| 5 | A menu of drugs claimed as a combination | NCT04531176: "one of the following listed 4 drugs" claimed as "Phentermine/Topiramate and naltrexone/bupropion (and 2 more)" counting against weight loss | Held: the arm under test gives one of several treatments, chosen for each participant ("one of the following", or a physician's choice in a sentence naming two of them). Conditioning-regimen menus too (NCT01044745, NCT02750254) | `test_v08_one_of_several_treatments_is_held` |
| 6 | Harm in another treatment counted against the claimed one | NCT00967226 "Serious adverse events with prednisolone" (the comparator) against propranolol; NCT04341493 "Concerns about safety of Hydroxychloroquine" against nitazoxanide; NCT00005777 "adverse events related to dexamethasone" against a ventilation strategy (a factorial trial); NCT00494338 "celecoxib safety issues" against docetaxel (the registry lists only docetaxel; the title names both) | Held: the stop reason names a treatment of the trial (or a drug its title names) the claim does not, and nothing the claim names; a treatment named as the reference ("no efficacy improvement over aspirin", NCT02313909) or the study drug in words ("the study fiber", NCT02144753) does not hold it | `test_v08_a_stop_naming_another_treatment_is_held` |
| 7 | Harm in the "active control drug" counted against the treatment | NCT01342016 "Due to safety concern of active control drug" against tacrolimus | The control-arm signal reads a control or comparator drug, medication or treatment | `test_v08_harm_from_the_active_control_drug_is_held` |
| 8 | Another study stopping counted against the trial | NCT03107052 "terminated after the episodic cluster study was terminated"; six sitaxsentan trials "new emerging evidence of hepatic injury" (the drug's worldwide withdrawal) | Outside evidence, so `unclear`: another named study having stopped; "emerging evidence" beside the "new evidence" already read so | `test_v08_another_study_stopping_is_outside_evidence` |
| 9 | A failure to work read as a failure of drug levels | NCT02041091 (stopped for lack of efficacy) "meets this trial's primary outcome: Pharmacokinetics (PK): Maximum Concentration" | Stopped for lack of efficacy with no primary outcome about whether it works: "shows a benefit (this trial's primary outcomes measure only drug levels in the body)", or "only safety and drug levels in the body" | `test_v08_claim_measures_and_names` |
| 10 | A response read as drug levels, and a safety measure as efficacy | "2-hour Area Under the Concentration-time Curve (AUC) of C-peptide" (NCT04628481) and "Fecal RNA Virus Clearance" (NCT04858425) taken as pharmacokinetic; "Potentially Clinically Significant Abnormal Laboratory Results" (NCT03107052) as efficacy | An area under the curve of the body's own response (C-peptide, antibody titres, pain) and a clearance that is not a drug's are about whether it works; abnormal laboratory results, clinically significant changes, suicidality, injection-site reactions and anti-drug antibodies are safety | same test |
| 11 | Procedures named as treatments | "biopsies and SU011248" (NCT00408252), "Durvalumab and Cystoscopy with Biopsy" (NCT02901548), "Olaparib and CT CAP" (NCT05286827), "DHEA and FACT-67 validated survey" (NCT02683148), "panobinostat and gene expression analysis" (NCT00723203), "Decitabine and Buccal swab" (NCT03063203) | Biopsies, imaging, surveys, laboratory techniques (PCR, FISH, ELISA, immunoenzyme technique) and swabs or samples are left out when anything else is named | same test |
| 12 | Names that are groups, part tags and role prefixes | "Cohort 1 (triple-drug group)" (NCT07000344), "Open-Label" (NCT00457951, whose drug ODSH is then named), "GLWL-01, Part A and GLWL-01, Part B" (NCT02377362), "Comparator: raltegravir" (NCT00443729), "dexamethasone and Dexamethasone" (NCT00403806), "BSC" named as a treatment (NCT04369469) | A name that is only a group or design names no treatment; part tags and role prefixes leave the claim's names, each named once; "BSC" and "SOC" are controls | same test, `test_v08_names_that_are_groups_and_conditions_that_are_not` |
| 13 | Conditions that are not conditions | "Fluorodeoxyglucose F18" (NCT05023291), "Safety of ASP2151" (NCT00870441), "Pharmacokinetics of ASP7657" (NCT02108548), "CYP3A Inhibitor" (NCT05494866) | Left out of the conditions (a trial left with none is skipped as before) | same test |
| 14 | GitHub Actions warned that Node 20 is deprecated | Annotation on every run | All workflows use `actions/checkout@v5` and `actions/setup-python@v6` (Node 24) | the workflows' own runs |

Effect on the 2,000 trials re-mapped locally from the Day 7 registry entries: 21 that counted against their claim no longer do (4 held for a stop naming another treatment, 3 for a menu, 1 for background, 1 head to head, 1 for harm in the control drug; 7 `unclear` as outside evidence; 3 left without a condition; 1 without a named treatment), and 105 claims change, nearly all to name the treatment actually tested.

Effect on the full run (GitHub run 46679383581, 51,930 trials read, 1 Dec 2026): 30,477 records (30,506 in 0.7). 1,861 count against their claim (1,878): the 21 the local re-map predicted no longer do, and 4 newly do, each read in full against its registry entry and correct (NCT06666621 and NCT06585891, new to the run; NCT05216510 and NCT00473967, held in 0.7 as background, whose comparator arms are cohorts of the same antigens and, in NCT00473967, a registry slip listing the hookworm vaccine under the hepatitis B arm). 1,174 are `unclear`, 27,442 `no`. 3,958 trials are held: 34 for a menu of treatments and 8 for a stop naming another treatment, new in 0.8; 105 records that did not count are now held (68 background, 30 menu, 11 head to head) and 120 held trials are now records. 230 trials are read by the rules. 1,287 claims change: 1,056 name different treatments, 207 change the outcome wording (the safety and drug-level rules), 16 the conditions. No two records share a sentence. The read of this run found the eight issues fixed in 0.9 above, among them that #1 overcorrected.

## FORRT mapper 0.5 (2026-12-01)

Found by reading the full 0.4 run (GitHub run 46602281502).

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | UTF-8 read as Windows-1252 upstream | FLORA-001122 "psi and replication in a testâ€“retest design" | Each such run of characters is decoded back ("test–retest") | `test_v05_mis_decoded_text_is_repaired_and_a_broken_name_left_out` |
| 2 | A broken author name in a sentence | FLORA-000206 "in a replication by ÿepni 2016" (Crossref has the same broken name, so FLoRA copied it faithfully) | A name with a character no name has is not repeated in the summary; the reference keeps the source's text, so the paper can still be found | same test |

Effect on the full run (GitHub run 46679311144, FReD 2026.11.2 and FLoRA 2026.11.2): 2,078 records, identical to the local 0.5 run on the 0.4 run's sources. Against the 0.4 run, 2 records change (the dash in DF920000112281's reference, the broken name out of DF920000020616's sentence) and every record's `source.changes` names mapper 0.5. OpenAlex gave 6 fewer report kinds than at the 0.4 fetch (9,658 against 9,664); no tier changed.

## ClinicalTrials.gov mapper 0.7 (2026-12-01)

Found by the Day 7 review (`claude/day7-review.md` in the DeepFind project): 50 sampled trials read beside fresh registry entries, a second random 100 counts-against stop reasons read in full, and every one of the 2,000 counts-against trials of run 46586276244 checked against a fresh registry entry (run 46595492650, `ctgov-raw` workflow) for its arms, claim and stop reason. The format answers that go with it are in negative-result-record ee437c4.

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | The claim named the wrong kind of outcome | 273 trials stopped for lack of efficacy named a safety measure ("Number of Participants With Adverse Events"), so the record read as "failed its adverse-event outcome"; 340 stopped only for safety named an efficacy measure they may never have measured | The claim follows the stop reason: efficacy, the first primary outcome that is not a safety or pharmacokinetic measure ("… shows a benefit (this trial's primary outcomes measure only safety)." when there is none); safety, "… can be used safely as tested in this trial."; both, joined; any other reason, the first efficacy outcome, else the safety claim | `test_day7_claim_follows_the_stop_reason` |
| 2 | Evidence from another study counted against the trial | 16 missed by the 0.3 rules: HPS2-THRIVE (NCT01274559, NCT01414166, NCT01583647), PARAGON-HF (NCT03909295), SERVE-HF (NCT01953874), DAR-312 (NCT00353574, NCT00389675), AURORA (NCT03059446), ENHANCE (NCT03248479), FLZ3001 (NCT03381196), ADORE (NCT05866926), "another hepatocellular study" (NCT01334710), "in dose ranging study" (NCT03170232), a paediatric Phase 3 (NCT02719990), "study was published" (NCT03383588), "bibliographic evidence" (NCT02033278) | A name in the stop text used as a study's that is not this trial's own (acronym, sponsor or secondary ID, a drug it gives, its title or summary other than as a parent study); an extension trial's parent study; more phrases. Format answer 4: such a trial is no longer held but recorded as stopped for Another Study, judged by `rules:deepfind-ctgov@0.7`, `unclear`, with what the rules read and what the model had said in the outcome. The 0.3 holds for outside evidence become such records too | `test_day7_another_studys_result_is_outside`, `test_day7_the_trials_own_name_is_not_another_study`, the 0.3 outside-evidence tests |
| 3 | Futility in recruiting or running the trial counted against the treatment | "operational futility" (NCT04892680, NCT04641975, NCT04141917, "near zero circulation of influenza"), "futility with regards to recruitment" (NCT02547142), "futility, unable to meet accrual goals" (NCT00782834) | The rules' reading replaces the classifier's: Insufficient Enrolment or Logistics or Resources, which do not count; futility given beside recruitment or feasibility problems with no failure of the treatment stated ("Futility and limited feasibility", NCT01275976) is held | `test_day7_futility_in_running_the_trial_does_not_count`, `test_day7_doubted_harm_and_no_assessment_are_held` |
| 4 | A trial that could not assess the effect counted against it | NCT06659289 "would not allow for a meaningful assessment", NCT00773890 "too low to be able demonstrate an improvement", NCT03587363 "no impact to erdafitinib exposure" | Held: the stop reason says the trial could not assess the effect | same test |
| 5 | Harm the sponsor doubts counted against the treatment | NCT05631431 "later found to be negligible", NCT04390152 "unknown if it represented any safety risk" | Held. Harm that happened and resolved still counts (NCT05992922) | same test, `test_day7_real_harm_resolved_with_caution_still_counts` |
| 6 | A placebo or control was named as the treatment | 16 trials: saline in a placebo arm when the drug arms are filed as active comparators (NCT00403806, NCT00642382, NCT02299271), "Placebos" (NCT03535675), Tris-buffered saline in an arm labelled placebo (NCT05238025), "Diluent" (NCT05216510, NCT01292070), "Standard PIV Dressing" (NCT02725788) | An arm labelled only as placebo is a control whatever its type; with no arm under test, what only placebo arms get is left out and arms labelled as standard care give way; "placebos", "dummy", a diluent, a positive or negative control and standard dressings, drains and procedures are controls by name | `test_day7_a_placebo_by_any_name_or_arm_is_never_the_treatment`, `test_day7_diluents_and_standard_care_by_name_are_controls` |
| 7 | Study procedures were named as treatments, typed as drugs | 43 trials, e.g. "Laboratory Biomarker Analysis" (NCT01239355), "Pharmacological Study", "Quality-of-Life Assessment" | Left out of the treatment when anything else is named; named alone (a biopsy or imaging trial), they are what was tested; the registry's full list stays in the method | `test_day7_study_procedures_are_not_treatments_beside_a_drug` |
| 8 | The wrong treatment was named | Background therapy or a strategy: NCT00423189 (ranibizumab named; photodynamic therapy tested), NCT03630120 (adaptive against standard TKI therapy), NCT05603624 ("Cervical examination to assess labor"; gloves were tested); add-on designs named the shared drug (AIM-HIGH: "Extended release niacin and Simvastatin") | A treatment every arm under test gives is the background and the claim names what the arms differ by; when every treatment named is also given in a control arm that is not a placebo-then-drug arm, the trial is held | `test_day7_background_treatment_is_held`, `test_day7_a_treatment_every_arm_gives_is_background` |
| 9 | One arm failed, every arm blamed | NCT01002339 ("in the Cyclosporin A group"), NCT03838848 ("Cohort D and E"), NCT03881488 (the pembrolizumab combination arm), NCT05567783 ("VIR-2482 1200 mg") | Held when several arms under test give different treatments (or doses, when the stop names a dose) and the stop reason names one arm, cohort, group or dose, not the whole trial; "Part A" and "Part 2" are stages, not arms | `test_day7_a_stop_naming_part_of_the_trial_is_held`, `test_day7_dose_arms_of_one_drug_are_not_head_to_head` |
| 10 | Head-to-head trials read as if both treatments failed | NCT02595840 (afatinib against pemetrexed), NCT03815045, NCT00401895: futility there means no difference found | Held: randomised arms under test that share no named treatment, with no placebo or control arm; dose arms of one drug are not head to head | `test_fix1_head_to_head_is_held` |
| 11 | The sentence stated a model's reading as fact | 3 of 25 sampled "does not count" records: NCT00550849 "Enrollment discontinued after second cohort completed" read as too few participants enrolling | "was terminated for what a model reads as …" (or "what DeepFind's rules read as …"); the tail is "(registry entry)" | `test_futility_trial_maps_to_a_valid_record` |
| 12 | The review could not see what the rules decided | — | `review/read-by-rules.jsonl` lists every trial the rules read in place of the classifier; the report counts holds by reason and judges | `test_run_end_to_end` |

Effect on the full run (GitHub run 46601718740, the same 51,914 trials, 1 Dec 2026): 30,506 records (32,946 in 0.6). 1,878 count against their claim (2,000), 1,168 are `unclear` (none before: Another Study is now `unclear`, 962 of them were `no`; 15 were `yes` and now rest on outside evidence) and 27,460 `no`; 5 `yes` became `no` (futility in recruiting or running the trial). 3,963 trials are held (1,527): the head-to-head (1,483) and background (1,140) holds apply whatever the stop reason, so 2,540 records that did not count against their claim, and 102 that did, are now held rather than published with a claim that misstates the trial; 202 records are new (189 held in 0.6 for outside evidence, now `unclear` records naming it). 222 trials are read by the rules in place of the classifier (`review/read-by-rules.jsonl`). 8,588 claims change (the claim follows the stop reason); every summary changes (whose reading the reason is); no two records share a sentence. The draft IDs stay the NCT numbers. The re-read of this run found the issues fixed in 0.8 above.

## FORRT mapper 0.4 (2026-12-01)

Found by the Day 7 review: 35 sampled records read beside `fred.csv` and `flora.csv`, and all 2,222 records of run 46581334836 checked against them by script.

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | A manipulation check counted as the finding | fe02429 "Experiment 2 Manipulation check Certainty Conditions", fe02244, fe02245, fe00806 | Left out: a manipulation check tests whether the replication's set-up took, not the finding | `test_day7_manipulation_checks_and_codes_are_left_out` |
| 2 | Claims that were project codes | 11: fe05484 to fe05493, fe05495 "SCORE component 944y; individual completed report; direct" | Left out: the claim would have to be guessed | same test |
| 3 | A "failed" code contradicted by FReD's own figures | fe04410 (b −1.36 against −0.45, p .0002), fe04411 (0.44 against 0.17, p .049) | Held for a person: the replication's effect as large or larger, significant and in the same direction | `test_day7_a_failed_code_its_own_figures_contradict_is_held` |
| 4 | One replication counted many times | Many Labs 4: a pooled record (fe01810, 1,550 people) and 17 per-site records (fe01811 to fe01827); O'Donnell et al. 2021 of Lee et al. 2018: 22 records, one per effect row; 938 FReD records from 429 attempts | Rows that differ only by the effect named in a closing bracket are one finding (one record listing the effects and their names); site rows go into the pooled result's record, listed there and not counted | `test_day7_effects_named_in_a_closing_bracket_are_one_attempt`, `test_day7_sites_of_a_multi_site_replication_go_with_the_pooled_result` |
| 5 | A label read as the finding | About 130 of 278 claims "The original finding holds: Stroop Task", "… binge-autonomy" | "The original finding FReD labels "<label>" holds", with the original paper's title after a short label | `test_a_name_becomes_the_claim_that_the_original_finding_holds` |
| 6 | A double negative | 13 claims that are themselves findings of no effect ("There was no effect of valence on reading times", fe00767) read "this finding did not hold" | "this finding of no effect did not hold" | `test_day7_a_claim_of_no_effect_reads_without_a_double_negative` |
| 7 | "This study predicts that" read as the replication | fe02636 to fe02654 | The opening is left out (the original's hypothesis), and `source.changes` says so; "This study explored …" is a label, not a claim | `test_day7_this_study_predicts_is_the_originals_hypothesis` |
| 8 | The tier rested on a DOI alone | About 20 to 36 FLoRA records `published` that are theses (FLORA-001002, FLORA-002414), working papers (FLORA-001006), undergraduate journals (FLORA-002406) or "Unpublished" (FLORA-000308) | Format answer 3: `published` only for a journal article or peer-reviewed proceedings, from OpenAlex's type for the report (now fetched: article, review, letter, conference paper or data paper, in a journal, conference or book series; a journal OpenAlex files as a repository counts when the reference names a journal), the form of its reference (a bracket or parenthesis naming a thesis, a university or an unpublished manuscript, "Unpublished.", a working or discussion paper series, a student research journal; never words in its title, so "… Invariance Thesis" in a journal stays published) and its DOI; FReD also checks OpenAlex and the reference; `source.changes` says how the tier was told. On the run: 26 records move from `published` to `registry` (theses, dissertations, preprints, discussion papers, conference abstracts, book chapters, an editorial, student journals, "Unpublished"), 1 the other way | `test_day7_tier_needs_a_peer_reviewed_paper` |
| 9 | A result in the other direction was not said | FLoRA VAL-000385 "biases were consistently in the opposite direction" | Format answer 1: `failure_degree: contradicted`, judged by the source, when the authors' words say the effect went the other way and not that it was null | `test_day7_opposite_direction_is_contradicted_only_when_not_a_null` |
| 10 | Sentences dropped the original's authors | 38 FReD sentences with a long description (fe01188, fe03627) | A description cut at a word, with the authors and year, comes before the whole description without them | `test_no_two_records_share_a_sentence` |

Effect on the full run (GitHub run 46602281502, FReD 2026.11.2 and FLoRA 2026.11.2): 2,078 records (2,222 in run 46581334836): 794 from FReD, from 417 replication attempts, and 1,284 from FLoRA. Tiers: 361 `registry`, 1,717 `published`; against run 46601669293 (0.4 before the tier refinement of commit 5f2705b) 31 records move from `registry` to `published` (conference and data papers, and Journal of Comments and Replications in Economics, filed by OpenAlex as a repository) and none the other way. Failure degree: 1,289 none, 734 partial, 53 unstable, 2 contradicted. No two records share a sentence. The re-read found the two issues fixed in 0.5 above.

## Null Registry run (2026-12-01)

GitHub run 46601732514 (mapper 0.2, repository commit 22f7eca9de4f): the same 31 records as before, all `deposited`, none left out. Rerun on the push of mapper 0.8 (GitHub run 46679311186): identical.

## ClinicalTrials.gov mapper 0.6 (2026-12-01)

Found by sweeping every record of the full 0.5 run (GitHub run 46581343121: 51,914 trials read, 32,946 records, no shared sentences).

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | A name's closing full stop stopped the sentence midway | About 250 sentences, e.g. "Hematopoietic stem cell transplantation. meets this trial's primary outcome" (NCT00278486), "Glivec in Metastatic Solid Tumors. was withdrawn" (NCT00159016) | In the sentence a name or condition loses a closing full stop, as it already lost a trailing comma or colon; an ellipsis from a cut stays; the registry's own lists in the record stay as written | `test_fix06_a_name_ending_in_a_full_stop_and_entities_escaped_twice` |
| 2 | An entity escaped twice read into the sentence | NCT06561425 "Lymphomas Non-Hodgkin&Amp;Amp;#39;s B-Cell" | Entities escaped more than once, in any case, are undone in full, as fix 7 of 0.3 meant | same test |

Effect on the full run (GitHub run 46586276244, the same 51,914 trials): the same 32,946 records with the same IDs; 2,000 count against their claim and 1,527 are held, as before; no two records share a sentence. 162 claims and 118 summaries change (164 records). After the fix no sentence stops at a name's own full stop (247 did: 133 claims, 114 summaries) and no entity is left escaped (2 records did). What the sweep still flags is the registry's own text, kept as written: spaces before punctuation, mismatched brackets, stray quotes and repeated words ("the the") inside the registry's names, conditions and outcome measures, and ".." inside 11 quoted stop reasons. A condition the registry writes with a capital ("In Vitro Fertilization") gives "In In Vitro Fertilization, …", which is correct as it stands.

## ClinicalTrials.gov mapper 0.5 (2026-12-01)

Found by sweeping every record of the full 0.4 run (GitHub run 46576869393: 51,914 trials read, 32,955 records) for text a reader or a model would trip on. Every flag was checked against the registry's own text: what the registry wrote stays as written (its typos, its mismatched brackets, ".." inside its own stop reasons), what DeepFind wrote is fixed.

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | A control was named as the treatment | About 130 claims, e.g. "Control" (34 trials, NCT00146263), "Control group" (13), "Routine care", "Observation", "None available" (NCT00755989 "A trial of None available in Wounds"), "None, standard chemotherapy only" (NCT02129699), "Wait-list control": fix 1b caught only placebo, sham, vehicle, standard or usual care and no intervention | Names that are only a control group, nothing given, waiting or observing, or care as usual are never the treatment, whatever arm they are filed under; a name that only starts that way ("Controlled-release …", "Standard therapy + physical activity …") stays | `test_fix05_a_control_by_name_is_never_the_treatment`, `test_fix05_a_treatment_whose_name_only_starts_like_a_control_stays` |
| 2 | Records shared a sentence | 124 records in 58 sentences, e.g. two taranabant trials of 1,000 stopped for futility, eight withdrawn "News items without spin" trials | A trial whose sentence would be another's carries its registry number in it: "(registry entry NCT00384605; stop reason classed by a model)". The report counts shared sentences (0) | `test_run_end_to_end` |
| 3 | A cut left a bracket open | 89 summaries and 51 claims, e.g. "CRT devices with ventricular rate regulation [VRR] (CE… in Atrial Fibrillation" (NCT00180414) | A cut closes the bracket it is inside | `test_fix05_a_cut_inside_a_bracket_closes_it` |
| 4 | The registry's open bracket or trailing comma read into the sentence | "Densiron [(F6H8) in Retinal Detachment" (NCT00403702), "eicosapentaenoic acid (EPA), in Coronary Artery Disease" (NCT00578578), "hepatic encephalopathy incidence:." (15 claims) | In the sentence, a name's open bracket is closed and a trailing comma, colon or semicolon dropped; the registry's own lists in the record stay as written; a mismatch in the registry's text ("[CCR)") is left alone | `test_fix05_names_and_measures_end_cleanly_and_open_brackets_close` |

## ClinicalTrials.gov mapper 0.4 (2026-12-01)

Found by the sweep of every prototype record through its page and Kelp's answers after the v146 check (1 Dec 2026).

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | Claims ended in two full stops | 2,417 of the 32,947 claims in the full run (mapper 0.3): a primary outcome measure the registry ends with a full stop, then the claim's own ("… Reporting a Serious Adverse Event..") | The measures in the claim lose their own closing full stop; the claim ends with one | `test_a_measure_ending_in_a_full_stop_gives_one_full_stop` |

The registry's own words quoted in the outcome (`whyStopped`) are left exactly as written, two full stops included where the registry has them (11 records).

## FORRT mapper 0.3 (2026-12-01)

Found by sweeping every record of the 0.2 run (GitHub run 46575595381) for text a reader or a model would trip on, and by reading its review list, before the prototype took its records. Every flag was checked against FReD's and FLoRA's own text: what came from the source stays as the source wrote it (rule 5), what DeepFind wrote is fixed.

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | The review list pointed to a record that was not made | 14 successful FReD effects were listed as "said on the record for the same finding in the same study", but all 9 such groups in FReD 2026.11.2 give no description of the effect, so no record was made for them and none says it | The note is added only when the group's record was made; otherwise the plain reason | `test_the_review_list_never_points_to_a_record_that_was_not_made` |
| 2 | A description of the replication was used as the claim | 8 records, e.g. fe00691 "The replication tested whether money priming increases system justification. It did not replicate: d = -0.02, p = .43 …"; fe02201's claim said "It found a small but statistically significant effect" on a record that says the finding held only in part; fe02206 "… replication confirms object-based rather than spatial memory is implicated" | The claim is the part that names what was tested, in FReD's words ("Money priming increases system justification."); the whole description is quoted in the outcome as FReD's; `source.changes` says so. A description of the replication that names nothing tested would be left out (none in this release) | `test_a_description_of_the_replication_is_not_used_as_the_claim` |
| 3 | Names of effects read as statements | 11 descriptions that only name an effect became claims as they stood because a word inside them matched a verb: "Impact of code variants on code perceived readability.", "Effects of presentation rate […] on total number of […] correctly recalled times." | A description that starts by naming an effect ("the effect of", "impact of", "relationship between" …) is a statement only with a finite verb outside brackets and relative clauses ("… is mediated by …", "… depends on …"); otherwise "The original finding holds: …". 3 names became the statements they are ("The effect of condition on spatial-orientation test performance varies significantly by sex.") | `test_a_name_for_an_effect_is_not_read_as_a_statement` |
| 4 | A quote that ends the description was cut off | fe01884 'Main Effect of Verb Type at Word 15 i.e. "in"' became 'i.e. "in.' | Quote marks are dropped only when they wrap the whole description, or one stands alone at an end (fe05184 '… excellent model fit."') | `test_a_quote_that_ends_the_description_stays_and_brackets_are_closed` |
| 5 | Brackets left open | A cut inside a bracket (fe04764 "… Tagalog speakers (rather than… (Teló et al. 2022)"); leaving out the middle (28 summaries such as "lower brand … salient) (Lee et al. 2018)"); FReD's own open bracket (fe04220 "cleanliness priming effect (scrambled…"), each followed by DeepFind's own bracket | A cut closes the bracket it is inside; a middle cut opens the bracket its end closes; a bracket FReD leaves open is closed in the claim and the summary, and `source.changes` says so | same test, and the middle-cut case in it |
| 6 | FReD's study labels read as a template | "its study Study 1 Survey 2", "its study Experiment 2", "its study birch2007_1"; method lines "Replication (study 4.6 (as labeled in Many Labs 3 supplement).)" | "its study 2", "its Experiment 2", "its Study 1 Survey 2", "its study 4.6, as labeled in Many Labs 3 supplement"; a code is named as FReD's label ("its study, FReD's label \"birch2007_1\""); method: "Replication of the original finding (the original's study 1a) in the replication's study 2" | `test_fred_study_labels_read_as_words` (7 cases) |

Effect on the FORRT run (same releases): the same 2,222 records (counts, tiers and degrees unchanged); 31 claims, 76 summaries, 8 outcomes and 886 method lines change. Sweep after the fix: no summary shared, no bracket or quote left open by DeepFind, no doubled full stop made by DeepFind. What the sweep still flags is the source's own text, kept as written: FReD's own typos ("can led", "and and"), stray closing brackets in five FReD descriptions, a FLoRA title cut short by FLoRA ("(Order No"), and ".." inside two references and one quote.

## FORRT mapper 0.2 and Null Registry mapper 0.2 (2026-12-01)

Found when the search front door prototype (v146) was checked against the system on 30 Nov 2026 (`claude/prototype-check-v146.md` in the DeepFind project, issues 2 and 9, and the design check of v122, issues 7 and 8). Web: "I want every single error fixed not one should remain at all by the end of this."

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | One replication showed as many attempts | FReD holds one row per effect; in the Day 5 run 268 of 2,345 FORRT records shared their summary sentence with another (82 sentences, up to 17 records each), 193 of them identical in summary, claim, outcome and sample. The prototype's answer for "anchoring" counted 29 attempts, 11 of them one sentence | FReD's rows for one finding in one study of one replication report are one record: it lists the effects and their sizes, gives the range of samples when they differ, keeps every effect ID in `source.record_id` and `original_labels`, and says how many effects of the same finding in the same study the authors call successful (9 such studies; those rows are never hidden). An effect size or p-value field only for a single effect | `test_the_effects_of_one_finding_in_one_study_are_one_record`, `test_a_success_in_the_same_study_is_said_not_hidden`, `test_different_samples_give_a_range_not_one_number` |
| 2 | Records still shared a sentence | Long descriptions were replaced by three keywords ("A finding on moral values, fairness, luxury consumption"); one finding tested in several studies of one report, or replicating several studies of one original, gave the same sentence | A long description is cut at a word with an ellipsis (no more keyword sentences); where two sentences still match, the sentence takes what tells them apart: the description's start and end, then the words that differ, then the report's or the original's study; two FLoRA reports on one paper name the report (title or DOI). The run reports the count of shared sentences: 0 | `test_no_two_records_share_a_sentence`, `test_flora_reports_on_one_paper_are_told_apart` |
| 3 | FLoRA records said something FLoRA does not hold | `tested_on`: "The replication's own sample (the report gives its size)"; nobody had checked the report | "The replication's own sample (FLoRA does not give its size)" | `test_flora_does_not_claim_a_sample_size_it_does_not_hold` |
| 4 | FLoRA records had no field | FLoRA has no field column; all 1,284 FLoRA records had none, so the prototype's library showed "No field given" | FReD's discipline for the same original paper when FReD gives it one, else OpenAlex's classification of the original paper (primary topic's subfield, CC0, fetched with the releases); `source.changes` names which. Nothing found, no field | `test_flora_field_comes_from_fred_or_openalex_and_says_so` |
| 5 | One field under two spellings | FReD has "Cognitive psychology" and "Cognitive Psychology", "psychology" and "Psychology" | The first letter of each word is a capital (not "and", "of"…); FReD's own spelling stays in its codes | `test_field_names_have_one_spelling_and_the_source_keeps_its_own` |
| 6 | An excerpt's leading dots started a claim | FReD's description ".....pharmacologically enhancing dopaminergic activity…" | Leading dots dropped | `test_an_excerpts_leading_dots_are_dropped` |
| 7 | Null Registry claims read as a form | "This approach reaches the goal. Goal: … Approach: …" | One statement that can be true or false: "It is possible to <problem.statement>, this way: <approach.summary>." A first word with capitals inside it (CPython, PyTorch) keeps them | `test_the_claim_is_one_statement_not_a_form` |

Effect on the FORRT run (same releases, FReD and FLoRA 2026.11.2): FReD 1,061 records become 938 records holding 1,062 effect rows (fe05461, left out in 0.1 because its sentence would not fit, now fits); FLoRA stays 1,284; 2,222 records in all; sentences shared by two records 268 → 0. Null Registry: 31 records, only the claim (and so the content hash) changes.

## Null Registry mapper 0.1 (2026-11-30, Day 6)

First version. The workspace cannot reach nullregistry.org, so the `nullregistry` workflow fetches on GitHub's runners. Its first run (46479894507) found that the public index (`registry-index.json`, generated 10 Aug 2026, 31 records) carries only a summary of each record; the second (46480418043) looked for the full records on the site and found none, but the site's own landing page links the registry's Git repository; the third (46480671048) fetched it at commit 22f7eca9de4f (10 Aug 2026).

All 31 record files: **31 records**, none left out. All hashes and Ed25519 signatures check; there are no verification records, tombstones or superseded records. Domains: software 21, ml 4, math 3, ops 3. Failure modes: incorrect result 15, outside constraint 6, performance 4, dead-end reasoning 3, instability 2, resource exhaustion 1. Scope: broad 22, setup-bound 9. Tier: all `deposited`. Every record is authored `mixed`: 20 by "claude code (builder) + human executor", 11 by "claude (nullregistry architect) + human executor". 29 set their own confidence to `reproduced_once`, 2 to `single_attempt`. Most give vendor documentation, a standard or a textbook result as their evidence, not a logged run; the record says so in its outcome, in the author's words.

Found by reading the source and the output before accepting them, and fixed before the first commit:

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | The index the format's table pointed to holds no environment, detail, evidence, author or date | `registry-index.json` records have 10 keys; the record schema requires `failure.evidence` and `provenance` | The mapper reads the signed record files from the registry's Git repository, pinned to a commit; each record links to its file at that commit | `test_fields_map_as_the_format_table_says` |
| 2 | A record could be taken in that was changed after signing, or signed by someone else | Content-addressed, signed records are the registry's whole trust model | ID = SHA-256 of the RFC 8785 body, file name = ID, Ed25519 signature verified; tombstoned, superseded and refuted records left out | `test_a_signed_record_checks_and_any_change_breaks_it`, `test_the_run_leaves_out_tampered_superseded_refuted_and_tombstoned_records` |
| 3 | The author's own confidence would read as checked | 29 of 31 say `reproduced_once` with no verification record; the registry's own rule is that authors cannot raise it | Kept in `original_labels`, not used; tier `deposited`; `reproduced` only with a signed confirmation by another identity | `test_only_someone_elses_confirmation_raises_the_tier` |
| 4 | Where the failure does not apply would have been dropped | The format's worked example had `does_not_apply_when: null`; the source says "Does not transfer to multiprocessing, NumPy/C extensions releasing the GIL, PyPy-STM, or CPython free-threaded builds" | `transferability.notes` goes to `does_not_apply_when`; the worked example is now the mapper's output | `test_fields_map_as_the_format_table_says` |
| 5 | `broad` said "failed across several independent settings" | `universal` is the author's judgment on one deposit | Format: `broad` = "not tied to one setup"; the record page says whose judgment it is (format and record-page changelogs) | record page: `test_scope_is_the_sources_judgment_and_its_limits_are_in_its_words` |
| 6 | The authoring date would have read as the date of the result | The registry's DECISIONS.md, item 8: `created` records when the record was written; "several of these dead ends are decades old" | `dates.result` left empty; `created` kept in `original_labels` | `test_fields_map_as_the_format_table_says` |
| 7 | DeepFind's own count of confirmations was listed among the source's codes | `verifications.confirmed: 0` in `original_labels` | Removed; the tier and the summary carry it | `test_fields_map_as_the_format_table_says` |

Known limits: the claim was built mechanically ("This approach reaches the goal. Goal: … Approach: …"), so it read less naturally than a hand-written one (fixed in 0.2); the site's robots.txt carries Cloudflare's managed content signals (`search=yes, ai-train=no, use=reference`) next to the operator's own line welcoming all crawlers and AI agents, while the records are CC0 in the repository, which is where the mapper reads them.

## FORRT mapper 0.1 (2026-11-30, Day 5)

First version. Built against FReD release 2026.11.2 (https://doi.org/10.5281/zenodo.24475962), first from the offline copy that FORRT ship inside their own package (github.com/forrtproject/FReD, `inst/extdata/snapshot/data.RDS`), because this workspace cannot reach Zenodo and the first push of the fetch workflow was refused (HTTP 403). Once the push went through, the workflow fetched FReD and FLoRA 2026.11.2 from Zenodo (run 46478752959) and gave the same 1,061 FReD records, so the offline copy was the release.

FReD, all 2,175 rows: **1,061 records** (717 failed, 344 mixed; 932 published, 129 registry), 1,114 left out (987 successful, 101 with no description of the effect, 12 statistically successful but flawed, 8 descriptive only, 4 uninformative, 1 summary too long, 1 no replication year).

FLoRA, all 2,884 rows, added the same day: **1,284 more records** for pairs FReD does not hold (681 failed and 508 mixed replications; 95 reproductions: 53 whose conclusions did not hold up under robustness checks, 42 with computational issues, of which 2 with robust conclusions count `no` and 40 are `unclear`). Left out: 737 successful replications, 721 pairs FReD already states effect by effect, 124 reproductions with no failure, 6 that could not be run, 12 flawed, descriptive-only or uninformative replications. FLoRA holds no description of the effect, so its claims name the original paper's title. Total: **2,345 records** (2,303 count against the claim, 40 unclear, 2 do not; 1,968 published, 377 registry).

Found by reading the output before accepting it, and fixed before the first commit:

| # | Issue | Evidence | Change | Test |
|---|---|---|---|---|
| 1 | Some descriptions only name the effect, so the claim was not a statement that could be true or false | "Induced-compliance.", "Flanker Task.", "Association between ApaLI allele presence … and schizophrenia." (283 of 1,061) | A description without a verb becomes "The original finding holds: <FReD's words>", with the original paper's title after a short name | `test_a_name_becomes_the_claim_that_the_original_finding_holds` |
| 2 | A coder's note was shown as the replication authors' words | "subjective replication success rating 0.75", "no marked in Replicate column", "0 [… I am coding 0 as …]" | The quote is used only when FReD took it from the replication report (abstract, page, table, appendix, supplement, OSF report) and is not a note | `test_a_coders_note_is_never_shown_as_the_authors_words` |
| 3 | Several links in one cell broke the record | `prereg_r` = "https://osf.io/mhwbe/ https://osf.io/j4rpc/" | The first link is used; the source's cell is unchanged | `test_several_links_in_one_cell_keep_the_first_and_tags_stay_unique` |
| 4 | "replication" twice in the keywords | fe02707 | Keywords are unique, "replication" once, last | same test |
| 5 | A preprint DOI under a journal name would have been tier `published` | 10.31234/osf.io/mtsx8 filed with "Judgment and Decision Making" | Preprint DOIs (PsyArXiv, OSF, SSRN, Zenodo, arXiv, bioRxiv, Research Square) and repository or university names give `registry` | `test_a_preprint_or_a_report_is_registry_not_published` |
| 6 | Descriptions wrapped in quote marks | "\"Critically, L-DOPA also increases …\"" | Outer quote marks and spaces removed | `test_quoted_descriptions_lose_their_quote_marks` |
| 7 | Authors of APA references with three or more names were read as two | "Milyavskaya, M., Smith, A., & Jones, B." read as "Milyavskaya and Jones" | Names are split at "., " and "&" | `test_flora_replication_is_mapped_with_the_title_as_the_claim` |

Known limits: FLoRA codes "failed" also when a failed manipulation check kept the hypothesis from being tested (its FAQ), so a few such records count against a claim that was not reached; a finding replicated several times gives several records, not yet linked to one another (`related`); `reproduced` (the same failure found again by an independent team) is not assigned yet, though 80 records name a replication with authors from the original and the rest are independent.

## ClinicalTrials.gov mapper 0.3 (2026-11-29)

Found by hand-checking the full run with mapper 0.2 (all 51,902 terminated and withdrawn trials, workflow run 46296006154; report in the project as `claude/ctgov-run-all.md`). Reported to Web in one go; he asked for every issue to be fixed ("fixes for everything strong, medium, minor"). The worst: trials stopped because the treatment worked were filed as counting against it.

The core change: **a record counts against its claim only when two independent readers agree.** The classifier must give Negative or Safety at a score of at least 0.7, and fixed rules on the registry's own text (`ctgov/signals.py`) must find a stated failure or harm, no stated success, evidence from this trial, and no sign that the failure came from too few events. Anything else is held for a person (`review/held.jsonl`, with the words that held it) and never published as counting against its claim. The rules were set against the full run's texts; tests quote the real texts that set them.

| # | Issue | Evidence from the full run | Change | Test |
|---|---|---|---|---|
| 1 | Trials stopped because the treatment worked were classed Negative | The classifier never gives Success (top score 0.07 in 46,232 texts), Endpoint Met (0.13), Interim Analysis, Insufficient Data or Ethical Reason, so the "stopped for success" skip never fired. About 45 "counts against" records were success stops, e.g. NCT00820612 "overwhelming benefit of indomethacin", NCT03892889 "met the primary endpoint"; about 5 more were taken in as "does not count" | Any stop reason that states success (with negation read: "showed **no** significant benefit" is not success) holds the trial, whatever the classifier says | `test_fullrun_fix1_*` |
| 2 | Stops that say no direction counted against | "Upon recommendation of DSMB", "stopped … after an ad hoc interim analysis", "Efficacy" were classed Negative; roughly 100 to 200 records. Also futility put down to low event rates (NCT00270257) | "Counts against" needs a failure or harm stated in the registry's text; a failure put down to too few events, too little power, or (for futility alone, or "futility of recruitment") too few participants is held; harm or failure placed in the control arm is held. Denials are set aside up to the next "but", "because" or full stop, so "not due to safety reasons" is no harm while "not due to safety but due to a lack of efficacy" still counts. **Found in the first 0.3 run's check of 100 random "counts against" records and fixed before acceptance:** "Terminated for non-safety reasons" (NCT03466216 and 4 more) and "Not related to safety concerns or lack of efficacy" (NCT04190628) had counted; so had relapse "in the active comparator arm" (NCT04402580) | `test_fullrun_fix2_*`, `test_fullrun_stated_failure_or_harm_still_counts` |
| 3 | Thin classifier margins | 429 of 3,349 "counts against" rested on a score of 0.5 to 0.7, where misreads clustered ("MTD achieved in other study" → Negative) | Negative or Safety must score at least 0.7 (`YES_MIN_SCORE`) for a record to count against its claim; below it, or with no score kept, the trial is held | `test_fullrun_fix3_thin_score_is_held` |
| 4 | Evidence from outside the trial counted against it | At least 15 safety records cite animal data or other studies (NCT00316550 "Animal Safety Data"); Negative records cite other trials (NCT02736149) | Held until the Day 7 review decides whether outside evidence counts | `test_fullrun_fix4_*` |
| 5 | Terminated with nobody enrolled, counted against | NCT00123890, NCT01049932 | Held, as withdrawn trials already are | `test_fullrun_fix5_*` |
| 6 | "Unclear" from an empty reason beside a real one | 9 records, e.g. NCT00000270 "Study never opened; never enrolled participants" | Format change (negative-result-record 6176f3d): Invalid Reason and No Context are ignored beside another reason. The summary no longer names them then; `stop_reasons` keeps the model's labels | `test_fullrun_fix6_*` |
| 7 | The registry's escapes kept as text | 304 records with `\[PI\]`, `\&`; one `Huntington&#39;s` | Registry text is taken as the registry displays it: markdown backslash escapes and HTML entities removed; said in `source.changes` | `test_fullrun_fix7_*` |
| 8 | Conditions that are arm or control names | 6 claims like "In Active tDCS and Sham tDCS, …" (NCT02570763); NCT06140420 lists "Placebo" and "Naltrexone HCl 50 MG Oral Tablet" as conditions | Left out of the claim and listed in `source.changes`: placebo, sham and design words; entries naming an intervention; a dose; entries naming a control arm or an arm labelled active or experimental; "Active X" beside "Sham X". `tested_on` still gives the registry's list; with none left the trial is skipped and the entries listed. **Regression caught in the first 0.3 run and fixed before acceptance:** the first version also dropped any condition equal to an arm label, which skipped 102 real conditions such as "Breast Cancer" (trials often label arms by condition). An arm label alone no longer disqualifies a condition | `test_fullrun_fix8_*` |
| 9 | Skipped and held trials not traceable | Counted, not listed | `review/skipped.jsonl` lists every skipped trial with its reason; `review/held.jsonl` every held trial with its reason, the words that held it, labels and scores | `test_fullrun_fix9_*` |
| 10 | The classifier's 0.976 described as validation accuracy | Model card's "accuracy thresh", a per-label score a model predicting nothing would get about 0.94 on | Corrected in the format's SPEC (6176f3d) and the project docs | (docs) |
| 11 | "A early phase 1 trial" | 625 summaries, found while fixing the above | "An early phase 1 trial" | `test_fullrun_fix11_*` |
| 13 | Denials and other trials, found by reading every record that changed between the 0.3 runs | "not due to **patient** safety", "**not terminated for** safety reasons", "**No** dose-limiting toxicity was observed" were read as harm; "no efficacy **analysis** was conducted" as no efficacy; "results of IBM4809" and "RECOVERY Trial results" (other trials) were not seen as outside; NCT03841448 stopped after a "clinically meaningful … reduction … (study goal)" (a success) | Denials of harm may have up to three words in between; "no efficacy analysis/data/assessment" is not a failure; "not tolerable" and "low probability that/of" are failures; other trials named by code or as "X Trial results" are outside; reaching the study goal is success | `test_fullrun_more_*`, `test_fullrun_clinically_meaningful_goal_is_success`, `test_fullrun_named_other_trials_are_outside` |
| 14 | Found in the acceptance check (every changed record, a random 100, and every Safety-labelled record whose text denies harm) | NCT00577356 "Safety reasons, though no safety issues arose" and NCT06162351 "No signal of significant toxicity" counted as safety stops; NCT05219578 "well-tolerated with no DLTs, no related deaths, SAEs or Gr. 3/4 AEs" read as harm; "Toxicity in an **independent** study", "termination of associated clinical development program", "withdrawn from the market" not seen as outside | A Safety label whose text denies harm is held; one "no" covers a list of harms; independent studies, programme stops and market withdrawals are outside; "larger sample size required" is too few | `test_fullrun_safety_label_with_harm_denied_is_held`, `test_fullrun_one_no_covers_a_list_of_harms`, `test_fullrun_programme_and_independent_study_are_outside`, `test_fullrun_larger_sample_needed_is_too_few` |
| 15 | Found in the next acceptance check (a fresh random 100 and a scan of every "counts against" record for non-inferiority and stopping-rule wording) | NCT03796650 "non-inferiority criterion met" and NCT06369077 "confidence interval for non-inferiority was met" (successes) counted against: "inferiority" inside "non-inferiority" read as failure; "The stopping rule was met" (no direction) counted; "Enrollment futility", "lack of aggravation events" counted; "COX-2 inhibitor class of drug", "the parent EFC15392 study" not seen as outside; "acute rejection in the Cyclosporin A group" (the comparator) counted | Non-inferiority met is success, "not non-inferior" is failure; a stopping rule counts only with a stated harm or futility; recruiting futility and too few events are too few; drug class and named parent studies are outside; harm in a group named after the trial's own comparator (from the registry's arms) is held | `test_fullrun_non_inferiority_*`, `test_fullrun_acceptance_round_three`, `test_fullrun_harm_in_the_comparators_group_is_held` |
| 16 | Found reading 150 more "counts against" records under the round-15 rules | "overall mortality was much lower than expected" and "smaller than expected decline in FEV1" (too few events) counted; "Post-marketing reports of hepatotoxicity", "lack of efficacy in PAI2003", "based on the results of Study CCX114151" (other evidence) counted | Lower-than-expected mortality, incidence or decline is too few events; post-marketing reports, "in"/"from" a trial code, and "results of Study X" are outside. A drug's own code ("efficacy of GSK2798745") is not another trial | `test_fullrun_acceptance_round_four`, `test_fullrun_a_drug_code_is_not_another_trial` |
| 17 | Found reading another 150 | NCT04742920 "superiority of the embolization arm" (a success) counted because "embol…" matched "embolization" as harm; "until disease progression", "halt progression of mefloquine" (development) read as harm; "an interim analysis to rule out futility was positive" read as futility | Harm words need their harm sense: embolism, thrombosis, DVT (not embolization, thrombectomy), progression and relapse only with a rate or as disease progression; "showed superiority" is success; ruling out futility is not futility | `test_fullrun_procedure_and_development_words_are_not_harm`, `test_fullrun_harm_words_with_context_still_count` |
| 18 | Found reading a third 150 (2 errors in 150) | "Limited efficacy demonstrated in the contRAst program" (programme-level) counted; "insufficient data to determine efficacy" read as insufficient efficacy | "in the X program" is outside; not enough data to judge is too few, and "insufficient data" is never "insufficient efficacy" | `test_fullrun_acceptance_round_six`, `test_fullrun_insufficient_efficacy_still_counts` |
| 12 | One trial skipped because its summary would not fit 300 characters | Report counted 1 | Two more shortening steps (no phase, no "(and N more)" count; the full lists stay in the record) | `test_fullrun_summary_always_fits` |

### Effect on the full run

All 51,902 terminated and withdrawn trials, mapper 0.2 (workflow run 46296006154) against the accepted mapper 0.3 run (workflow run 46315463744, commit ff21661; output encrypted on the branch `run-output`):

| | 0.2 | 0.3 |
|---|---|---|
| Records (all valid, IDs unique) | 34,359 | 32,947 |
| Counts against: yes / no / unclear | 3,349 / 31,001 / 9 | 2,000 / 30,947 / 0 |
| Held for a person | 155 | 1,528 |
| … stop reason reads like success | — | 92 |
| … states no failure or harm | — | 638 |
| … classifier score below 0.7 | — | 344 |
| … evidence from outside this trial | — | 189 |
| … too few events or participants | — | 62 |
| … harm or failure in the control arm | — | 12 |
| … classed as safety, harm denied | — | 34 |
| … withdrawn, or terminated with nobody enrolled | 155 | 157 |
| Skipped: conditions only controls, interventions or design words | — | 47 |
| Records with registry escapes / "A early" / summary over 300 | 304 / 625 / 1 skipped | 0 / 0 / 0 |
| Records counting against whose text states success | about 45 | 0 |

How it was accepted: global checks on every record; every trial named in an issue checked by number; then repeated rounds of reading "counts against" records in full (random samples of 100 and 150, every record that changed between runs, and targeted scans), fixing what each round found (rows 13 to 18) and rerunning, until a fresh sample of 150 came back with no clear error. Every "counts against" record still goes to a person at the Day 7 review before any ID is issued.

Known limit (records left out, none wrong): about 8 trials are skipped because a comparator arm carries the same name as a real condition (e.g. NCT02722616, arms named "Pancreatic Cancer" and "Liver Cancer"); they are listed in `review/skipped.jsonl`.

Known gap, no effect on any record: "a statistically significant treatment effect" is not read as success; in the full run it appears once, in a trial held for another reason (NCT01349192).

Also in 0.3: run output is never committed in the clear to this public repo. The workflow encrypts it (AES-256, key wrapped with the reviewer's RSA public key) and commits only the encrypted files to the branch `run-output`. The 0.1 and 0.2 run branches had their record files removed (the branch deletion itself was refused from the review workspace with HTTP 403).

## ClinicalTrials.gov mapper 0.2 (2026-11-29)

Found by hand-checking the first real run (500 trials, branch `run/ctgov-500`, workflow run 46292440796). Reported to Web before any fix; all fixed together. Before/after counts are at the end.

| # | Issue | Evidence from the 500 run | Change | Test |
|---|---|---|---|---|
| 1 | The comparator was named as the treatment | NCT05629091 "A trial of FibDex and Epicite hydro" (Epicite hydro is the comparator); NCT04093557 "Orton Score and Typical Standard of Care" (standard of care is the control arm) | The treatment is taken from the registry's arm types: interventions in experimental or other arms, and not in a placebo, sham, active-comparator or no-intervention arm. Background therapy given in both arms is not named. Head-to-head trials (comparator arms only) keep both. With no usable arms, controls are dropped by name (placebo, sham, vehicle, standard or usual care, no intervention). `source.changes` says which way was used | `test_fix1_*` (4 tests) |
| 1b | Found in the rerun: a control filed as the experimental arm was named as the treatment | NCT04093557 became "A trial of Typical Standard of Care": the registry files standard of care under an experimental arm | A control-sounding name (placebo, sham, vehicle, standard or usual care, no intervention) is never named as the treatment, whatever the arm types say | `test_fix1b_control_name_filed_as_experimental_is_still_not_the_treatment` |
| 2 | The "published" tier was wrong | Of 13 "published" records, at least 5 linked papers older than the trial (PubMed IDs from 1990, 2003, 2007, 2008, 2011) and 3 were trials withdrawn before enrolling | Every ClinicalTrials.gov record is tier `registry`. The registry's own RESULT PubMed IDs are kept in `original_labels.resultReferencePmids` as the source's words, not shown as "where this result is written up". Raising a record to `published` needs a real check later | `test_fix2_registry_result_tags_do_not_raise_the_tier` |
| 3 | A withdrawn trial counted against the claim | NCT00469976 "ECOG will not proceed with activation", classed Negative | A withdrawn trial (never enrolled) classed Negative or Safety is not made into a record; it is held in `review/held.jsonl` for a person | `test_skips` (2 cases) |
| 4 | "Invalid Reason" records were not failures | 13 records, e.g. "The study was completed. It was fully accrued.", "Finished", "Study will be restarted at a later date" | Trials whose only categories are Invalid Reason and/or No Context are skipped | `test_skips` (2 cases) |
| 5 | "People with Healthy" | 5 records with healthy volunteers as the condition | `tested_on` reads "Conditions listed in the registry: …"; a healthy-volunteer condition reads "healthy volunteers" in the claim and summary | `test_fix5_healthy_volunteers` |
| 6 | "(and 1 more interventions)" | Many records | Singular for one: "(and 1 more intervention)" | `test_fix6_one_more_is_singular` |
| 7 | Draft IDs changed between runs | Running numbers were given in order, so the same trial got a different DF9 ID in each run | Draft ID = DF9 + the NCT number (running number 9,000,000,000 + NCT digits), stable across runs; still in the never-issued range | `test_fix7_draft_id_is_stable_and_from_the_nct_number` |
| 8 | The classifier misreads some reasons | About 3 to 5 of 34 "counts against" records looked wrong, e.g. "inapplicability of the primary outcome measure" classed Negative | Every trial's labels and scores are kept (`labels.jsonl.gz`) so the threshold for Negative and Safety can be set from data. Every record that counts against its claim is listed in `review/counts-against.jsonl` with its scores, for the Day 7 review before any ID is issued | `test_run_end_to_end` |

Open question carried to the Day 7 review (not a code fix): should safety evidence from outside the trial (e.g. preclinical findings in monkeys, adverse events reported in other studies) count against this trial's claim?

Also in 0.2: the `ctgov` workflow accepts a run label after the limit (`run/ctgov-500-r2`).

### Effect on the 500 run

Same 500 trials, before (0.1, branch `run/ctgov-500`) and after (0.2, branch `run/ctgov-500-r2`, workflow run 46295755059):

| | 0.1 | 0.2 | Fix |
|---|---|---|---|
| Records | 367 | 353 | 3, 4 |
| Skipped | 133 | 147 | 3, 4 |
| Counts against: yes / no / unclear | 34 / 320 / 13 | 33 / 320 / 0 | 3, 4 |
| Tier published / registry | 13 / 354 | 0 / 353 | 2 |
| Records keeping the registry's RESULT PubMed IDs | 0 | 12 | 2 |
| Held for review (withdrawn, classed negative) | 0 | 1 (NCT00469976) | 3 |
| Trials skipped as invalid or no-context only | 0 | 13 | 4 |
| Treatment from experimental arms / from names | — | 296 / 57 | 1 |
| "(and 1 more …s)" | many | 0 | 6 |
| Draft ID = DF9 + NCT number | no | all 353 | 7 |
| Review queue: counts-against records with scores | — | 33 | 8 |

Checked by hand on the trials that showed each issue: NCT05629091 now reads "A trial of FibDex in Burns"; the five healthy-volunteer trials read "in healthy volunteers"; NCT04093557 read "A trial of Typical Standard of Care", which led to fix 1b (verified in the full run).

## ClinicalTrials.gov mapper 0.1 (2026-11-29)

First version: fetch (API v2), classify (Open Targets model), map and validate. First real run: 500 trials read, 367 records, 133 skipped.
