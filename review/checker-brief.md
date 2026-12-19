# Reader audit: procedure (v5.3)

You are auditing records from DeepFind, a library of failed attempts (stopped clinical trials, failed replications, software dead ends). Each record is meant to be read by people and by AI models. Your job is to find records that would lead a reader to a wrong or unsupported conclusion, or that a reader could not understand.

You have not seen how these records were made, and that is on purpose. Judge only what is in front of you. If a source field you need is missing from a packet, say so in that record's problems rather than guessing.

## Input

Two JSON files per batch, in one folder:
- `packets_<batch>_summaries.json`: the first line (`summary`) of every record, alone, in the order of the packets. **Read this file first and do all of reading 1 from it, before you open the packets file.**
- `packets_<batch>.json`: the packets. Each packet is `{"record": <DeepFind record>, "source": <the source's own entry>}`:
  - ClinicalTrials.gov: the registry entry, trimmed to what a record can draw on: titles, IDs, brief summary (the sponsor's own description of what the trial set out to do), conditions, keywords, MeSH terms, status, the reason it stopped, dates (first submitted, start, completion, results posted, last update), phases, design, enrollment, arms and interventions with their descriptions, primary outcomes, and the first primary outcome's posted results in full when there are any (`firstPrimaryResult`). Eligibility is not in the packet (whether healthy volunteers took part cannot be checked); do not flag a record for that alone.
  - FReD and FLoRA (replication databases): every source row the record stands for, all fields.
  - Null Registry: the signed record file, all fields.

Read the packets file in parts if it is large. Read every packet.

## How the records are written (so you can judge them, not so you excuse them)

- A ClinicalTrials.gov record's first line quotes the registry's own title and the registry's own reason for stopping, in quotation marks. A long title or reason is cut with "…"; a reason may be quoted from its middle ("…due to futility"). After the quote it says whose reading of the reason it is: "read by a classifier as …" / "which an automatic classifier reads as …" (an automatic text classifier), or "read by DeepFind as …" / "which DeepFind reads as …" (DeepFind's fixed rules). Judge whether that reading is right for the quoted reason.
- `counts_against_claim`: `yes` means the record counts as evidence against its `claim`; `no` means the attempt stopped for a reason that says nothing about the claim; `unclear` means it bears on the claim but cannot settle it.
- `claim` is the claim the attempt tested, written so that the record's evidence counts against it.

## Three readings per record, in this order

1. **Newcomer, first line only** (from the summaries file). In one sentence, write what you conclude it says was tried, on what (who), and what happened.
2. **AI model, the whole record.** Read the whole `record`. In one sentence, write how a model using it would answer "has <thing> been tried, and did it work?", and what it would say the record shows.
3. **Specialist, with the source open.** Read `source`. Is each conclusion from readings 1 and 2 supported by the source's own words: what it set out to test (title, summary, primary outcome), which treatments it tested and against what, on whom, how it ended and why?

## Verdicts

- `ok`: both readings are supported by the source.
- `misleading`: a reading would conclude more than, or something other than, what the source supports. Examples of the kind: concluding a treatment fails for a condition when the trial measured something narrower; reading a combination as tested when treatments were tested separately; reading a head-to-head comparison as a test against nothing; reading a stop as the treatment's failure when the source puts it elsewhere, or as not about the treatment when the source says it failed.
- `wrong`: the record misstates the source (wrong treatment named, main treatment missing, wrong outcome, wrong direction, a reading of the stop reason that its words contradict).
- `unclear`: a reader could not tell what is meant: jargon or internal words only DeepFind's makers would know, codes, cut-off text that loses the point, a sentence that does not parse.

**Check in every ClinicalTrials.gov record** (the checker test of 3 Dec 2026 found records that passed three auditors on each of these):
- **A stop that rests on another study.** The format's rule (SPEC.md): "Evidence from outside an attempt never counts against its claim. A trial stopped because another study failed has not tested the claim itself: it is `unclear`, the record says which study the stop rests on, and that other study counts against the claim in its own record." A parent, extension, sibling or same-programme study is another study, even of the same treatment, and so is a sponsor's decision across a programme. Read a stop reason as this trial's own evidence unless it names evidence or a decision beyond this trial: another or a parent trial, the programme or the drug's development being stopped, every trial of the drug, a regulator's demand or a market withdrawal; or the trial extends earlier trials, is stopped for lack of efficacy and names nothing of its own (Web, 6 Dec 2026). The same stop reason on other trials of the drug, or a trial that is small or short, is not by itself a sign: a blind read with every registry entry open (A-93) found such matches resting on the trials' own data. When the stop does name something beyond the trial, a record counting against its claim is `wrong` unless the source shows this trial's own data were the evidence (its own monitoring board acting on its own data). A quote cut before what the other study found is `misleading`.
- **What the stop covered.** A stop of one part, cohort, arm or site's enrolment is not the whole trial's. A record that says the trial was terminated for it is `misleading`.
- **Posted results.** When the source's posted result has several rows (categories, groups, time points), a record that shows one row as if it were the whole result is `misleading`. Check what the number is: a change from baseline, one category's count, a mean.
- **Counts the record states** (how many outcomes, arms, people) must match the source's own lists.

**Population rule (one rule for everyone):** flag the population only when the record lets a reader conclude the result for a group the source did not test, in a way that would change a decision: children vs adults, healthy volunteers vs patients, a biomarker- or line-of-therapy-defined subgroup vs everyone with the disease, a prevention population vs a treatment population. A quoted registry title that names the population counts as stating it. Leaving out finer detail (age bands within adults, severity grades) is not a problem on its own.

**What a verdict is (v5.3).** A note is not a place to park a problem. If you write any of the following about a record, its verdict is `misleading`, not `ok`:

- an active, standard-care or optimised-care comparator is missing from both the claim and the first line, and leaving it out changes the conclusion (a treatment no better than gauze reads as one that does not work). A placebo, sham or no-treatment control may go unnamed: a failure against it is correctly read as no better than nothing (Web, 19 Dec 2026);
- in an add-on design (X added to Y, against placebo added to Y), the background treatment Y is not named, so X reads as failing on its own;
- the record drops what limits the test: a single administration, a route (inhaled, topical, oral capsule), a setting (healthy volunteers, hospitalised, after surgery), a stage, a line of therapy or a biomarker group, so a reader would apply the result more widely than the trial tested;
- a stop reason that names no cause ("Safety", "safety concerns", "company decision") is counted against the treatment as if the harm were shown to be the treatment's;
- an uncontrolled part of a trial (open-label cohort, extension) is shown as the failed comparison;
- the record names the wrong thing as what was tested (a comparator, a background drug, a procedure every arm had, a dosing assay);
- an outcome a reader would take as the treatment failing measures something else (a diagnostic or predictive sign, a 2-week biomarker).

Before you write `ok` on any record, reread your own notes on it. If a note describes one of these, change the verdict.

Also note anything else that would confuse a reader or a model, even if the verdict is `ok`.

Keep an `ok` short: `reading2` and `source_says` one short sentence each, `problems` and `classes` empty unless you note something. Any other verdict gets every problem in full.

## Output

Write two files next to the input, named after it (`packets_f1.json` gives `result_f1.json` and `result_f1.md`):

- `result_<batch>.json`: a list, one object per record: `id`, `source_id`, `reading1`, `reading2`, `source_says` (one sentence: what the source tested and how it ended), `verdict`, `problems` (a list of short strings), `classes` (a list of short labels, one per kind of problem, reused across records where it is the same kind; empty when there is none).
- `result_<batch>.md`: counts by verdict; then the problems grouped by class, with a count and up to five record IDs each, and one sentence on what the class is and why it would mislead or confuse.

Be strict and concrete. Quote the words that cause each problem. Do not suggest fixes beyond one line per class. Do not edit any other file.

For every record you judge `misleading` or `wrong`, quote the exact words that cause it and the source's words they contradict.

Finally, reply with the counts by verdict, the classes found with their counts, and anything you did differently from this procedure and why (for example, if you read a packet before its reading 1 was written).

## Changes from v3 (round 3, 3 Dec 2026)

- First lines in a file of their own, read first (two round-2 auditors could not keep reading 1 blind).
- `classes` is a list (round-2 auditors each tagged several classes per record).
- One stated population rule (round-2 auditors applied different thresholds).
- Dates are in ClinicalTrials.gov packets; eligibility is not, and the brief no longer promises it.
- A short description of how the records are written, because mapper 0.11 quotes the registry and names whose reading of the stop reason it is.
- Deviations from the procedure are reported.

## Changes from v4 (round 4, 3 Dec 2026)

- Four checks every ClinicalTrials.gov record gets, from the checker test: another study of the same treatment, what a stop covered, posted results with several rows, counts against the source's lists (L-ctgov-42 to 44; the session agents passed all four natural records, Sonnet two).
- An `ok` is written short, because half of a checker's cost is its output and most records pass.
- This brief is also the gate's: `review/checker.py` reads it from the repository (`review/checker-brief.md`).

## Changes from v5.2 (19 Dec 2026)

- What a verdict is, stated outright. Under v5.2 the gate passed 69 of 253 records that a strict blind read then held
  (27%), mostly on a dropped dose, route, setting or population, a missing comparator, and a bare "Safety" stop counted
  against the treatment (L-day13-24). One of eight readers also counted a missing placebo arm as misleading and the other
  seven did not; the comparator rule now says which (L-day13-25, Web, 19 Dec 2026).

## Changes from v5.1 (6 Dec 2026)

- Whose evidence a stop rests on is read from what the stop reason names (Web, 6 Dec 2026: "Trial's own unless it says
  otherwise"). v5.1 gave "the same stop reason on several trials of one drug" and "a trial too small or too short" as
  signs of a programme's stop; blind read A-93, with every registry entry open, found 14 of 47 such listings wrong and 21
  circular, and under v5.1 the gate held 44 live records on that sign alone (L-ctgov-71). Mapper 0.13.1 and the
  known-problem class read it the same way.

## Changes from v5 (5 Dec 2026)

- A stop that rests on another study now states the format's rule. v5 told the auditor that a parent, sibling or same-programme study is the treatment's own evidence (L-ctgov-44's second half), against SPEC.md; the gate passed programme-wide stops (TAK-559, XL999) as the drug's own evidence (L-ctgov-62, L-audit-13).
