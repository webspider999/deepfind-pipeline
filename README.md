# DeepFind pipeline

DeepFind's data pipeline: turns recorded research failures (stopped clinical trials, failed replications, agent dead ends) into validated [Negative Result Records](https://github.com/webspider999/negative-result-record).

Every record is checked with the format's own validator (`nrr.py`) before it is written. Nothing is invented: each field comes from the source, from a named classifier, or from fixed DeepFind wording built from those two. Until IDs are issued, every record carries a draft ID (`DF9…`), a range that is never issued.

## Mapper 1: ClinicalTrials.gov stopped trials (`ctgov/`)

| Step | Command | What it does |
|---|---|---|
| Fetch | `python -m ctgov.fetch --out work/studies.jsonl [--limit N]` | Terminated and withdrawn trials from the ClinicalTrials.gov API v2, one request at a time, with pauses and backoff |
| Classify | `python -m ctgov.classify --studies work/studies.jsonl --out work/labels.jsonl` | The Open Targets stop-reason classifier on each trial's stop-reason text; records the model's exact revision; no label below the threshold |
| Map | `python -m ctgov.run --studies work/studies.jsonl --labels work/labels.jsonl --out data/ctgov` | Records, a fixed random sample for review, and a report of what was mapped and what was skipped and why |

What is left out, on purpose:
- **Suspended trials.** They can restart, so "stopped early" could turn out false.
- **Observational studies, and trials naming no active treatment or no condition.** There is no treatment claim to test.
- **Trials that stopped for success or because the endpoint was met.**
- **Trials whose stop reason the classifier is not confident about.** They are skipped, never given a guessed reason.

How a record is built:
- The registry's own stop-reason text is kept word for word.
- `stop_reasons_by` names the model and revision that classified it.
- A planned (estimated) enrolment is never reported as the number of people tested.

The `ctgov` workflow runs all three steps on GitHub's runners (this needs internet access to ClinicalTrials.gov and Hugging Face) when a branch named `run/ctgov-<N>` or `run/ctgov-all` is pushed, and commits the output to `data/ctgov` on that branch.

## Tests

```
pip install -r requirements.txt pytest
git clone https://github.com/webspider999/negative-result-record   # the validator
pytest -q
```

The test trials in `tests/` are made-up test data shaped like ClinicalTrials.gov records, not real trials.

## Licence

Code: CC0. Records: CC BY 4.0, credit = the record's ID and address; content from a source stays under that source's terms (see the format's SPEC).
