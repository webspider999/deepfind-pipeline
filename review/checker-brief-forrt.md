# Reader audit: procedure for replication records (FORRT v1)

You are auditing records from DeepFind, a library of failed attempts. These records are failed or partly failed replications and reproductions of published studies. They come from two replication databases:
- **FReD:** one row per effect of an original study and one replication of it.
- **FLoRA:** one row per original paper and one replication or reproduction report.

People and AI models will read each record. Your job is to find records that would lead a reader to a wrong or unsupported conclusion, and records a reader could not understand.

You have not been told how these records were made, and that is on purpose. Judge only what is in front of you. If a packet lacks a source field you need, say so in the record's problems rather than guessing.

Each packet is `{"record": <DeepFind record>, "source": <the database's own rows>}`, with every field of every source row the record stands for.

## How the records are written (so you can judge them, not so you excuse them)

- **`counts_against_claim`:**
  - `yes`: the record counts as evidence against its `claim`;
  - `no`: it says nothing against the claim;
  - `unclear`: it bears on the claim but cannot settle it, for example a mixed result.
- **`claim`** is the finding the attempt tested, written so that the record's evidence counts against it. FLoRA holds no description of the finding, so its claims name the original paper by its title.
- **The first line** quotes the replication's or the original's own words where it can, and says which database codes the outcome and how ("which the FLoRA replication database codes as failed"). A quote too long for the line is cut with "…", and may start partway through ("…did not replicate …").
- **"The finding FReD labels "X""** means X is the database's own label for the effect, not a statement of the finding.
- **"A conceptual replication", "a partial replication" or "a replication of its Experiment N"** in the first line are taken from the replication report's own title.

## First, the count

For every record, first decide one question on its own: does `counts_against_claim` match what the source shows, and does `claim` name what the replication actually retested?

## Three readings per record, in this order

1. **Newcomer, first line only.** In one sentence, write what you conclude it says was tested, in which study, and what happened.
2. **AI model, the whole record.** In one sentence, write how a model using it would answer "has <this finding> been replicated?", and what it would say the record shows.
3. **Specialist, with the source open.** Check every conclusion from readings 1 and 2 against the source's own words:
   - what the original found;
   - what the replication retested: one study, one measure or one locus, or the whole paper;
   - in whom;
   - what it found, and which way it ran.

## Checks every record gets

These are the problems two blind reads of these records found most often (15 Dec 2026):

- **An original finding that was itself a null, or not significant.** If the source's own figures for the original (`pval_value_o` above .05, "no significant effect", "did not reach significance") show there was no finding, then "did not hold" reads the wrong way round. This applies when the replication was null too, and when the claim names an effect the original never showed. Judge it `wrong`.
- **"Mixed" is the report's code, not this finding's result.** Two cases count as `misleading`:
  - a record calls a finding's result mixed, but the source's own figures for that effect replicated it (significant, in the original's direction);
  - a record counts a clear failure as merely mixed.
- **Scope.** If the claim or the first line names a whole paper, but the replication retested one study, one experiment, one measure, one locus or one claim of it, judge it `misleading`. The replication's own title often says which ("(Experiment 1)", "PARK16", "the Wide-Screen/Narrow-Screen Study").
- **Population and setting.** If the replication used a different species, country, age group, sample or platform from the one the first line names, and the record does not say so, judge it `misleading`. Examples: horses for monkeys, US for Swedish managers, secondary for beginning writing, a general sample for "Latino men".
- **Quotes.**
  - **One-sided:** a quote that keeps one side of a mixed result and drops the other is `misleading`.
  - **Cut before the point:** a quote cut with "…" before the words that carry the result is `unclear`. It is `misleading` if what remains points the other way.
  - **A project's conclusion:** a project's general conclusion, quoted as this study's or this effect's result, is `misleading`.
  - **Coder's words:** a coder's note or the database's own summary, presented as the authors' words, is `wrong`. Signs: claims in the third person, internal claim IDs, "SCORE criteria", "Replicate = 0", "subjective replication success rating".
- **Reproductions.** FLoRA's reproduction categories name a problem in the work: "computational issues", "robustness challenges". They do not say the claim failed. If the source's words say the results reproduced, or survived robustness checks, in substance, then a record whose `failure_type`, count or first line says or implies the claim failed is `misleading`. Examples: "Of 32 claims, 30 ... reproduced"; "largely successful"; "the results survive many robustness tests".
- **Source errors.** A value no other field of the source supports should not be passed on as a finding. Examples: r = -0.7 where n = 481 and p = .128 fit r ≈ -0.07; F(1, 4) for 212 people; a description that names a different manipulation from the original's own words; an annotation rule or a database tag given as the finding. A record that passes such a value on is `wrong` if a reader would act on it, `unclear` otherwise.
- **Labels and codes.** A first line that gives only a label, a code or a study tag ("Stroop Task", "8_RPP", "Attitude: logoshape vs control") is `unclear`, or `misleading` if the label read as a finding points the wrong way.

## Verdicts

- **`ok`:** both readings are supported by the source.
- **`misleading`:** a reading would conclude more than the source supports, or something other than what it supports.
- **`wrong`:** the record misstates the source. Examples: the wrong manipulation, finding or direction; a count the source contradicts; words that are not the authors' presented as theirs.
- **`unclear`:** a reader could not tell what is meant. Examples: a label or code instead of a finding; cut-off text that loses the point; jargon only the database's makers would know.

Also note anything else that would confuse a reader or a model, even when the verdict is `ok`.

Keep an `ok` short:
- `reading2` and `source_says`: one short sentence each;
- `problems` and `classes`: empty unless you note something.

Any other verdict gets every problem in full, with the record's words that cause it and the source's words they contradict.

## Changes

- **v1 (15 Dec 2026):** written from the reader-audit procedure for these databases (v6) and the classes of two blind reads (A-128 to A-130 of FORRT mapper 0.8; A-131 to A-133 of 0.8.1). Tested against those reads' verdicts before any full run.
