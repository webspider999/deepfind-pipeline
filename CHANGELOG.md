# Changelog

Every fix is logged here: the issue, the evidence, the change, the test that guards it, and the effect on a real run.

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
