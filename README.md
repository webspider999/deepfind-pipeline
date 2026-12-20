# DeepFind pipeline

DeepFind's data pipeline: turns recorded research failures (stopped clinical trials, failed replications, agent and software dead ends) into validated [Negative Result Records](https://github.com/webspider999/negative-result-record).

Every record is checked with the format's own validator (`nrr.py`) before it is written. Nothing unsourced (the format's rule 1): each field comes from the source, from a named classifier, or from fixed DeepFind wording built from those two. Until IDs are issued, every record carries a draft ID that stays the same across runs: `DF9` + the trial's NCT number for ClinicalTrials.gov, `DF91…` and `DF92…` from FReD's and FLoRA's IDs for FORRT, `DF93…` from the record's content hash for the Null Registry. The `DF9` range is never issued.

Every fix to a mapper is logged in [`CHANGELOG.md`](CHANGELOG.md): the issue, the evidence, the change, the test that guards it, and the effect on a real run.

## Mapper 1: ClinicalTrials.gov stopped trials (`ctgov/`, mapper 0.12)

| Step | Command | What it does |
|---|---|---|
| Fetch | `python -m ctgov.fetch --out work/studies.jsonl [--limit N]` | Terminated and withdrawn trials from the ClinicalTrials.gov API v2, one request at a time, with pauses and backoff |
| Classify | `python -m ctgov.classify --studies work/studies.jsonl --out work/labels.jsonl` | The Open Targets stop-reason classifier on each trial's stop-reason text; records the model's exact revision and every score; no label below the threshold (0.5) |
| Map | `python -m ctgov.run --studies work/studies.jsonl --labels work/labels.jsonl --out data/ctgov` | Records, the review lists, a fixed random sample and a report (below) |

What the map step writes:

| File | What it is |
|---|---|
| `records.jsonl.gz` | Every mapped record, validated |
| `labels.jsonl.gz` | The classifier's labels and scores for every trial, so the threshold for Negative and Safety can be set from data |
| `review/counts-against.jsonl` | Every record that counts against its claim, with its scores, for a person to check before any ID is issued |
| `review/held.jsonl` | Every trial held for a person instead of mapped, with the reason, the words in the stop reason that held it, and the classifier's labels and scores |
| `review/skipped.jsonl` | Every skipped trial with its reason |
| `review/read-by-rules.jsonl` | Every trial whose stop reason DeepFind's rules read in place of the classifier (another study's result; futility in recruiting or running the trial), with what the rules read (mapper 0.7) |
| `sample/<ID>.json` | A fixed random sample (100, seed 29112026) for the Day 7 review |
| `report.json`, `report.md` | Counts: read, mapped, skipped by reason, by stop reason, by status, by tier |

What is left out, on purpose:
- **Suspended trials.** They can restart, so "stopped early" could turn out false.
- **Observational studies, and trials naming no active treatment or no condition.** There is no treatment claim to test.
- **Trials that stopped for success or because the endpoint was met.**
- **Trials whose stop reason the classifier is not confident about.** They are skipped, never given a guessed reason.
- **Trials whose only categories are Invalid Reason or No Context.** The text says nothing about why the trial stopped.
- **Withdrawn trials classed as negative or safety.** A trial that never enrolled cannot have tested its claim; these are held for review, not mapped.

When a record may count against its claim (mapper 0.3, widened in 0.7): two independent readers must agree. The classifier gives Negative or Safety at a score of at least 0.7, **and** fixed rules on the registry's own text (`ctgov/signals.py`) find a stated failure or harm, no stated success, evidence from this trial, harm not in the control arm or its drug and not doubted by the sponsor ("later found to be negligible"), no treatment other than the claimed one named as the subject (mapper 0.8: "Serious adverse events with prednisolone", the comparator), a trial that could assess the effect, and no sign the failure came from too few events or participants. Otherwise the trial is held for a person, never published as counting against its claim. Any stop reason that states success holds the trial, whatever the classifier says: the classifier never gives Success or Endpoint Met.

Where the registry's text shows the classifier misread a stop, DeepFind's rules replace its reading and are named as the judge (`stop_reasons_by: rules:deepfind-ctgov@0.12`), and the outcome says what the rules read and what the model had said (mapper 0.7, Day 7 review):
- **Another study's result** (a study it names that is not this trial's own, by its acronym, sponsor or secondary ID, drug or title; a parent study an extension trial follows on from; "another … study", "a study was published", "bibliographic evidence", "after the episodic cluster study was terminated", "new emerging evidence"): Another Study, which is `unclear`. Evidence from outside a trial never counts against its claim.
- **Futility in recruiting or running the trial** ("operational futility", "futility with regards to recruitment", "futility, unable to meet accrual goals"): Insufficient Enrolment or Logistics or Resources, which do not count.

How a record is built:
- **The claim follows the stop reason** (mapper 0.7). Lack of efficacy or futility: "In <condition>, <treatment> meets this trial's primary outcome: <the first primary outcome that is not a safety or pharmacokinetic measure>." (or, with none, "… shows a benefit (this trial's primary outcomes measure only safety).", "only drug levels in the body" or "only safety and drug levels in the body": a failure to work is not a failure of drug levels, mapper 0.8). An area under the curve of the body's own response (C-peptide, antibody titres) is about whether it works. Safety: "In <condition>, <treatment> can be used safely as tested in this trial." Both: the two joined. Any other reason: the first primary outcome about whether it works, else the safety claim.
- The treatment is taken from the registry's arm types and labels: interventions in experimental or other arms, not in placebo, sham, active-comparator or no-intervention arms, nor in an arm labelled as placebo or as standard care. A control-sounding name (placebo or placebos, sham, vehicle, dummy, a diluent, a positive or negative control, standard or usual care, no intervention, a control group, none, observation, a waiting list, best supportive care) is never named as the treatment, whatever arm it is filed under. When every arm is filed as a comparator, what only a placebo arm gets (saline) is left out. A study procedure (biomarker analysis, a pharmacological study, a questionnaire, survey or inventory, a quality-of-life assessment, a measurement, examination or walk test, sample collection, a biopsy, a scan or imaging, echocardiography, leukapheresis, sequencing, a laboratory technique such as PCR) is not a treatment when anything else is named (unless an arm gives it on its own: it is then what that arm tests, mapper 0.9.1, but not when the treatment is given in an arm filed as experimental and the procedure's own arm is not: blood draws in a reference group, a donor's leukapheresis, mapper 0.9.2), nor what an arm gives that only measures before and after another arm's treatment (mapper 0.9.2), nor is a name that is only a group or design ("Cohort 1", "Open-Label"). What a placebo arm or an arm labelled as a control also gets is the background (mapper 0.8: NCT00430677's "Placebo+Corticosteroids+MMF" arm, filed as experimental). A treatment every arm under test gives is the background, and the claim names what the arms differ by, when an arm filed as a comparator gives it alone (AIM-HIGH claims niacin). When the arm that gives it alone is filed as experimental or other, the registry cannot say which treatment is new, so the claim says what the arms gave, as these trials' titles do: "<shared> with or without <added>" ("rhuMAB-VEGF with or without docetaxel"; "INCB057643 with or without Gemcitabine or Paclitaxel"), never in a crossover or for the same drug in another form (mapper 0.9; 0.7 had named the backbone for a new drug, durvalumab for mRNA-2416, and 0.8 the new drug behind the backbone, gemcitabine and cisplatin for fianlimab). A drug the title names only as inducing what is studied ("Scopolamine-Induced Cognitive Impairment") is the challenge, not the treatment. The names leave out the part or arm a registry tags them with ("Part A", "Part 1 Blinded - "; from mapper 0.9.2 also with no colon after it, "Part 1 OMS302", "Arm B-Ipilimumab", "Part B, Cohort 1-", "Phase 2;" (0.9.3), but not "Group B Streptococcus"), a role prefix ("Comparator:"), and names that are only a cohort or phase ("Cohort 1 Not Previously Treated", "Phase 1b"); a group label whose brackets name the treatment gives the brackets ("Group A (Exparel plus supraclavicular block)"). A name with a comma is quoted in the claim and the sentence, so it shows where it ends. `source.changes` says which way was used.
- **Mapper 0.10 (loop run 1, 1 Dec 2026).** The sentence says what the trial measured (", measuring <the first outcome about whether it works>,") and whose reading the stop reason is, in plain words ("an automatic classifier read its stop reason as …"). What every arm gets beside a comparison arm is named as what the treatment was added to ("Buparlisib added to Docetaxel"; "TAK-559 added to metformin"). A factorial trial names every factor, "(each tested on its own)". A supportive-care or prevention trial is "In people with <condition>". Condition entities are the registry's own MeSH indexing, kept only where a term shares a word with a listed condition or keyword. The registry's brief summary and official title are kept in `original_labels`, and a posted result of the first primary outcome in the outcome. Held for a person besides: a factorial trial that counts against its claim; a comparison of doses, routes or schedules of one treatment; a treatment the title names that the interventions do not list; harm on a drug added to the trial's own subject when the stop names no drug; a benefit stop; a pilot's stop/go criteria; the trial's own protocol code read as another study; a comparator named in the arm's own text.
- **Mapper 0.11 (loop run 1, round 3, Web's decision of 3 Dec 2026).** The first line rests on the registry's own words: the trial's title and its stop reason, quoted, and whose reading of the reason it is ("read by a classifier as …", "which DeepFind reads as …"). The claim names the trial by its title. A quote cut to fit keeps the words its reading rests on (it starts at the sentence or clause that holds them, never inside a bracket); a cut keeps the word it ends on.
- **Mapper 0.12 (round 4, 3 Dec 2026, from the checker test).** An `unclear` record no longer adds ", not showing whether it worked", nor a stop read as another study's result ", not on this trial's": both were false where the other study tested the same treatment. A quote keeps what a study found ("did not meet the primary endpoint", "the primary endpoint will not be reached") and the part, cohort or arm a stop covered; the title is cut before the quote is cut below those words. A posted result in several rows shows every row (up to six, by group). The count of other primary outcomes counts every one, two with one title included. Held besides: harm or failure in the placebo arm, or in "one of the treatment groups". The trial itself ("this Phase 1 study", "Study put on full clinical hold") and a study not yet run ("not to proceed with the larger study") are not another study; a lead study of the same programme is.
- **Held for a person** (mapper 0.7, widened in 0.8) when no claim can state the trial rightly: it compares treatments with each other (head to head, no placebo or control arm; continuing a drug against stopping it included); the arm under test gives one of several treatments chosen for each participant ("one of the following" drugs, or a physician's choice between alternatives; not cohorts or randomised groups, mapper 0.9); the stop reason names only one arm, cohort or dose of several under test; the stop reason names a treatment the claim does not (a comparator, a background drug or another factor); or every treatment named is also given in a control arm that is not a placebo-then-drug arm ("followed by" in a dose description does not make it one).
- The sentence says whose reading the stop reason is: "terminated for what a model reads as lack of efficacy or futility" (or "what DeepFind's rules read as …").
- No two records share a sentence: a trial whose sentence would be another's carries its registry number in it.
- The registry's own stop-reason text is kept word for word, as the registry displays it (its markdown and HTML escapes removed).
- `stop_reasons_by` names the model and revision that classified it.
- Every record is tier `registry`. The registry's own result PubMed IDs are kept in `source.original_labels.resultReferencePmids` as the source's words; raising a record to `published` needs a real check later.
- `tested_on` lists the conditions the registry gives; entries that are really arm, control or design names are left out of the claim and listed in `source.changes`. A planned (estimated) enrolment is never reported as the number of people tested.

The `ctgov` workflow runs all three steps on GitHub's runners (this needs internet access to ClinicalTrials.gov and Hugging Face), by hand (`limit`, and `raw_ncts` to keep chosen raw registry entries) or when a branch named `run/ctgov-<N>` or `run/ctgov-all` is pushed. **Unreviewed records are never committed in the clear to this public repo**: the output is encrypted (AES-256, with the key wrapped by the reviewer's RSA public key in `.github/run-output-key.pub.pem`) and only the encrypted files are committed, to the branch `run-output`.

## Mapper 2: FORRT replication data (`forrt/`, mapper 0.8.1)

| Step | Command | What it does |
|---|---|---|
| Fetch | `python -m forrt.fetch --out data/forrt/source` | The latest FLoRA and FReD releases from Zenodo, with each release's version, DOI, licence and a SHA-256 of every file (`fetch.json`); then OpenAlex's classification of the original papers they give no field for, and what kind of work each replication or reproduction report is (`openalex.json`, CC0) |
| Map | `python -m forrt.run --source data/forrt/source --out data/forrt` | Records from FReD (`fred/fred.csv`), one per finding per study of a replication report, then from every FLoRA pair FReD does not hold (`flora/flora.csv`); every row left out with its reason (`review/left-out.jsonl`); a report, which counts the sentences shared by two records (it must be 0) |

FReD, the FORRT Replication Database (CC BY 4.0), pairs an original finding with one replication of it and codes the outcome the way the replication's own authors report it, one row per effect. **One attempt is one record:** FReD's rows for one finding in one study of one replication report become one record that lists the effects tested, gives the range of samples when they differ, and says how many effects of the same finding in the same study the authors call successful (those are never hidden). Rows that differ only by the effect named in a closing bracket are one finding; a multi-site replication's site rows ("… - Lab 10") go into the record of its pooled result (mapper 0.4). What goes in:
- **failed**: `failed_replication`, counts against the claim.
- **mixed**: `unclear`, with `failure_degree: partial` judged by the source (mapper 0.6: "held in part" is not "did not hold").
- Left out, with the reason: successful, "statistically successful but flawed", "descriptive only", "uninformative", rows with no description of the effect or only a project code (the claim would have to be guessed), and manipulation checks (they test the replication's set-up, not the finding).
- **Held for a person** (with every other effect of the same attempt, mapper 0.6.2): a "failed" row FReD's own figures contradict, or a significant replication effect in a measure that cannot be compared with the original's (0.7); a "failed" row whose original p is above .05, unless the claim is itself of no effect and the replication found one (0.8.1); a "mixed" row whose own figures are significant in the original's direction, or whose authors' words say it was confirmed (0.6.1, 0.7, 0.8.1); a null finding whose replication was null too (0.6); a label with none of the original paper's words stating the finding (0.8.1); rows a reader found FReD itself misdescribes, listed with the evidence (`SOURCE_ERRORS`, 0.8).
- **failed, the authors saying the effect went the other way** (and not that it was null): `failure_degree: contradicted`, judged by the source.

How a record is built:
- **Claim:** FReD's description of the effect when it is a statement ("Awe leads to humility."; an opening "This study predicts that" is left out, and `source.changes` says so). When the description only names the effect ("Association between X and Y", "Flanker Task", "The effect of X on perceived Y"), the claim is that the original finding FReD labels so holds, the label in quotation marks, with the original paper's own words from FReD when they state one effect as they stand (no statistics, no negation, never edited: mapper 0.8.1), or the original paper's title after a short label; the first line names the label as FReD's ("The finding FReD labels \"Stroop Task\"", mapper 0.8). When the description is of the replication ("The replication tested whether money priming increases system justification. It did not replicate …"), the claim is the part that names what was tested ("Money priming increases system justification.") and the whole description is quoted in the outcome as FReD's. Quote marks around the whole description are dropped; a bracket FReD leaves open is closed, and `source.changes` says so.
- **Summary:** the finding, the original authors and year (kept even when the description must be cut), what happened ("did not hold", "this finding of no effect did not hold" for a claim of no effect, "held only in part (a mixed result)", or "did not hold for 2 of the 3 effects tested") in a replication by whom, "as the FReD replication database codes it" (mapper 0.7: the code is FReD's), the replication's sample, and whether the replication is published. A description too long for 300 characters first gets a shorter tail ("as FReD codes it", mapper 0.8), then is cut at a word, with an ellipsis. **No two records share a sentence:** where they would, the sentence takes what tells them apart (the start and end of the description, the words that differ, the study of the report or of the original).
- **Outcome:** the authors' reported outcome; their own words only when FReD took them from the replication report (abstract, a page, a table) and they are under 300 characters. A coder's note in that cell ("subjective replication success rating 0.75") is never shown as the authors' words; words FReD gives for three or more original findings are said to be the report's, not this effect's result (mapper 0.8.1).
- **Numbers:** effect sizes and the p-value only when FReD holds them as plain numbers (an exact p-value only).
- **Tier:** `published` when the replication report is a journal article or peer-reviewed proceedings; `registry` (on file in a curated database) when it is a preprint (PsyArXiv, OSF, SSRN, Zenodo, arXiv DOIs), a report, a working paper, a thesis or an unpublished manuscript, by FReD's named venue, the report's reference and OpenAlex's type for it.
- **Method** names both papers, the studies in each ("the original's study 1a", "the replication's Experiment 2"; a label that is a code is given as FReD's label), the original sample, and how many of the replication's authors were authors of the original.
- **Field:** FReD's discipline, one spelling per field ("Cognitive psychology" and "Cognitive Psychology" are one field; FReD's own spelling stays in its codes).

FLoRA, the FORRT Library of Reproduction and Replication Attempts (CC BY 4.0), pairs an original paper with one replication or reproduction report, but holds no description of the effect, no sample size and no numbers. So:
- **A pair FReD already holds** (same DOIs, or the same titles) is left to FReD, which states each effect.
- **Any other pair:** the claim is that "the original study's finding that the replication retested holds", named by the paper's title and authors (mapper 0.8; reproductions: "the original study's results hold when its data are analysed again"). Replications: failed and mixed as for FReD. Reproductions (`failed_reproduction`): robustness challenges are `unclear` with `failure_degree: unstable`, judged by the source (mapper 0.8: FLoRA's category says results were challenged, not that the conclusions failed); computational issues alone leave it unclear and are said as "met computational issues" (0.8.1); computational issues with robust conclusions do not count; a reproduction that could not be run (technical failure) is left out.
- **First line** (mapper 0.8): the replication's own words from FLoRA lead it, cut to keep what was found (a mixed result's words whole or not at all, 0.8.1), with the paper's title whole, its main part, or left to the claim, never cut; it says when the report's own title calls it a conceptual or partial replication, or names the one experiment it repeated (0.8.1). A failure with none of the replication's words is held for a person. Words FLoRA gives for three or more original papers, an abstract's conclusion in a report on three or more, and a project's codings ("Replicated = No", "Replication significant but effect sizes incompatible") are not this study's words; where FLoRA says the words are the report's own, "dataset" or "coding" in them does not make them a note, and a coder's bracket after them is cut off; a source that lists statements and tables is FLoRA's own summary of the report and is named so.
- **Tier:** `published` when the report is a journal article or peer-reviewed proceedings: OpenAlex's type for it, its reference (a thesis, working paper, poster or "Unpublished" is not) and its DOI (not a preprint server's); `registry` otherwise. `source.changes` says how it was told. A DOI alone no longer makes a report published (mapper 0.4).
- **Text:** UTF-8 that the source read as Windows-1252 is decoded back ("testâ€“retest" becomes "test–retest"); an author name with a character no name has (FLoRA's "ÿepni", as Crossref has it) is not repeated in the summary (mapper 0.5).
- **Contradicted:** a failed replication whose authors say the effect went the other way, and not that it was null, gets `failure_degree: contradicted`, judged by the source.
- **Tested on:** the replication's own sample, and that FLoRA does not give its size.
- **Field:** FLoRA has none. It comes from FReD's discipline for the same original paper when FReD gives it one, else from OpenAlex's classification of the original paper (its primary topic's subfield), and `source.changes` says which. Nothing found, no field: never a guess.
- **Two reports on one paper** whose sentences would match name the report (its title, or its DOI).
- **Gold set** (mapper 0.8): `review/gold-forrt.json`, read by `review/gold.py` from the re-map `review/remap_forrt.py` writes; every FORRT finding goes in at once.

The `forrt` workflow runs both steps on GitHub's runners (this workspace cannot reach Zenodo), by hand or when the mapper changes on `main`, and commits only encrypted output to `run-output`, as for ClinicalTrials.gov.

## Mapper 3: Null Registry dead ends (`nullreg/`, mapper 0.6)

| Step | Command | What it does |
|---|---|---|
| Fetch | `python -m nullreg.fetch --out data/nullreg/source` | The public index and spec from nullregistry.org, and the registry's Git repository (github.com/therealcodyinman/nullregistry, linked from the site) as an archive at its current `main` commit, with a SHA-256 of every file (`fetch.json`) |
| Map | `python -m nullreg.run --source data/nullreg/source --out data/nullreg` | Reads `registry/records/` and `registry/verifications/` from the archive in memory; records, every record left out with its reason (`review/left-out.jsonl`), a report |

The Null Registry (records CC0) keeps one signed JSON file per agent or software dead end. Its public index carries only a summary of each (no environment, evidence, author or date), so the mapper reads the record files themselves. What goes in:

- **Checked first.** The ID must be the SHA-256 of the record's canonical body (RFC 8785, without `id` and the signature), the file name must match it, and the Ed25519 signature must verify against the key in `provenance.author.identity`. Tombstoned, superseded and refuted records are left out (refuted ones for a person at DeepFind to look at).
- **Claim:** one statement that can be true or false, "It is possible to <problem.statement>, this way: <approach.summary>."; when the author binds the failure to its setup (`environment_bound`), "In the setup it was tested on, it is possible to …" (mapper 0.6).
- **Summary sentence:** "Trying to <problem.statement>: “<failure.point's first sentence>” (<source, how sure>)." in 300 characters. The quote is the source's characters; a shorter one drops a bracketed aside, then the middle clauses (keeping the last, where the point often is), then keeps the leading clauses, never cutting inside a clause before it must; the approach's words stand for the problem's only when the problem's do not fit (mapper 0.6). **Tested on:** `environment.description`. **Method:** `approach.detail`, or `approach.summary` when there is none. **Outcome:** `failure.point` and `failure.evidence`, in the record's words.
- **Counts against the claim:** `yes`; `failure_type: method_dead_end`.
- **Scope:** renamed from the author's own (`universal` to `broad`, `environment_bound` to `setup_bound`, `data_bound` to `sample_bound`); `transferability.notes` goes to `does_not_apply_when`. It stays the author's judgment.
- **Tier:** `deposited`. `reproduced` only with a signed verification record that confirms it, by someone other than the author. The author's own `confidence.level` is kept in `original_labels` and not used.
- **Work done by:** the record's author type (`agent`, `human`, `mixed`). **Result date:** left empty; the registry's `created` is when the record was written.

The `nullregistry` workflow runs both steps on GitHub's runners (this workspace cannot reach nullregistry.org), by hand or when the mapper changes on `main`, and commits only encrypted output to `run-output`.

## The gate (round 4, 3 Dec 2026)

Web, 3 Dec: a model checks every record that counts against its claim or is unclear before any ID is issued, and no issue any
check has caught may ship again.

- **In every run workflow,** before anything is written: the gold set (ClinicalTrials.gov) and the class scans held at zero
  (`review/scans.py --zero`) must pass, or the run stops and commits nothing. The log names trials and expectations only.
- **The checker** (`review/checker.py --batch`, workflow `checker`): Claude Opus 5.5 reads each record as a newcomer (its first
  line alone), as an AI model (the whole record) and as a specialist (with the source entry), by the brief in
  `review/checker-brief.md`, through the Message Batches API at half price. Before sending, the worst case of every request
  must fit under the run's cap (at most $100, the Console workspace's monthly limit); the rest are "not checked".
  Packets are built in the review workspace (`review/packets.py`) and reach the workflow encrypted; results come back
  encrypted to `run-output`.
- **The ledger** (`review/gate.py`): a record is checked once, and again only when the record, its source entry, the model or
  the brief's version changes. `ok` passes; `misleading` and `wrong` are held; `unclear` is a wording finding.
- **First IDs** (`review/issuable.py`, blind audit of the gate's passes, 3 Dec): a record takes a first ID only if the gate
  passed it as it is now, no scan in `review/scans.py` finds it and no open gold item names it. Every scan was added after a
  confirmed finding, so every scan blocks by default, including any added later; one stops blocking only when
  `review/issue-allow.json` lists it as a known limit with who agreed, when and why (Web, 19 Dec: the four wording scans measure_missing, no_condition, no_treatment and measure_cut_silent). Every record it clears is
  also read blind by a separate agent before it is issued. Run 47190096579: 752 passes; 322 cleared every scan and open
  finding; all 322 read blind, 10 not `ok`, and the scans written from that reading took out 72 more: 240 issued (the record
  store's `ledger/runs.json`, `selection`).
- **Issuing** (`review/issue.py`, Day 8): the only step that gives a permanent ID. It checks every condition again, takes
  the next running number from the record store's ledger (1 and 2 stay reserved for the format's examples) and writes the
  issued record and its ledger line to `webspider999/deepfind-records`. Since 5 Dec it runs every scan (with the registry
  entries) and the open gold items again itself, and writes the run's figures to the store's `ledger/runs.json` from the
  run's own files. First issue: 240 records, `DF000000000389` to `DF000000024251`.
- **Every run** runs every scan against the last accepted run's counts (`review/scan-baseline-*.json`) and, for
  ClinicalTrials.gov, `review/gold_scans.py`: every open gold item's class scan still finds its record, and every scan still
  finds the records of the accepted run it found (`review/scan-examples.json`).

## Tests

```
pip install -r requirements.txt pytest==9.2.0
git clone https://github.com/webspider999/negative-result-record   # the validator (CI checks out v0.1.4, 4ba0775)
pytest -q
```

475 tests, at least one per logged fix (323 for ClinicalTrials.gov, 68 for FORRT, 13 for the Null Registry, 71 for the gate, the scans, the known problems, first IDs and issuing), and a gold set (`review/gold-ctgov.json`, 103 items, 28 of them open findings, gated by `review/gold.py`): real trials whose right reading is known, one or more per lesson, each saying what the record must and must not say and who found it. 71 are fixed and every change must keep them right; 25 are open findings, reported on every run until the commit that fixes them marks them fixed. Tests for the stop-reason rules quote real registry stop-reason texts from the full run (NCT numbers in comments), because the rules were set against them. The test trials around them are made-up test data shaped like ClinicalTrials.gov records, not real trials. The FORRT tests start from one real FReD row, and one row shaped like FLoRA's, and change one field at a time. The Null Registry tests sign their own records with a fresh key, shaped like the registry's, and change one field at a time.

## Licence

Code: all rights reserved since 19 December 2026 (see `LICENSE`): it may be read, not copied, modified, redistributed or used to build another service without DeepFind's written permission; copies taken before that date keep the CC0 dedication it had until then. Records: CC BY 4.0, free for anyone, commercial use included, on condition of credit: the record's ID and address; content from a source stays under that source's terms (see the format's SPEC).
