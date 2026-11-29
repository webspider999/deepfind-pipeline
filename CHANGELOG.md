# Changelog

Every fix is logged here: the issue, the evidence, the change, the test that guards it, and the effect on a real run.

## ClinicalTrials.gov mapper 0.2 (2026-11-29)

Found by hand-checking the first real run (500 trials, branch `run/ctgov-500`, workflow run 46292440796). Reported to Web before any fix; all fixed together. Before/after counts are at the end.

| # | Issue | Evidence from the 500 run | Change | Test |
|---|---|---|---|---|
| 1 | The comparator was named as the treatment | NCT05629091 "A trial of FibDex and Epicite hydro" (Epicite hydro is the comparator); NCT04093557 "Orton Score and Typical Standard of Care" (standard of care is the control arm) | The treatment is taken from the registry's arm types: interventions in experimental or other arms, and not in a placebo, sham, active-comparator or no-intervention arm. Background therapy given in both arms is not named. Head-to-head trials (comparator arms only) keep both. With no usable arms, controls are dropped by name (placebo, sham, vehicle, standard or usual care, no intervention). `source.changes` says which way was used | `test_fix1_*` (4 tests) |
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

Filled in after the rerun.

## ClinicalTrials.gov mapper 0.1 (2026-11-29)

First version: fetch (API v2), classify (Open Targets model), map and validate. First real run: 500 trials read, 367 records, 133 skipped.
