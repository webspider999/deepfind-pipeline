# DeepFind pipeline

DeepFind's data pipeline: turns recorded research failures (stopped clinical trials, failed replications, agent dead ends) into validated [Negative Result Records](https://github.com/webspider999/negative-result-record).

Every record is checked with the format's own validator (`nrr.py`) before it is written. Nothing unsourced (the format's rule 1): each field comes from the source, from a named classifier, or from fixed DeepFind wording built from those two. Until IDs are issued, every record carries a draft ID: `DF9` + the trial's NCT number, so the same trial keeps the same draft ID across runs. The `DF9` range is never issued.

Every fix to a mapper is logged in [`CHANGELOG.md`](CHANGELOG.md): the issue, the evidence, the change, the test that guards it, and the effect on a real run.

## Mapper 1: ClinicalTrials.gov stopped trials (`ctgov/`, mapper 0.3)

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
| `sample/<ID>.json` | A fixed random sample (100, seed 29112026) for the Day 7 review |
| `report.json`, `report.md` | Counts: read, mapped, skipped by reason, by stop reason, by status, by tier |

What is left out, on purpose:
- **Suspended trials.** They can restart, so "stopped early" could turn out false.
- **Observational studies, and trials naming no active treatment or no condition.** There is no treatment claim to test.
- **Trials that stopped for success or because the endpoint was met.**
- **Trials whose stop reason the classifier is not confident about.** They are skipped, never given a guessed reason.
- **Trials whose only categories are Invalid Reason or No Context.** The text says nothing about why the trial stopped.
- **Withdrawn trials classed as negative or safety.** A trial that never enrolled cannot have tested its claim; these are held for review, not mapped.

When a record may count against its claim (mapper 0.3): two independent readers must agree. The classifier gives Negative or Safety at a score of at least 0.7, **and** fixed rules on the registry's own text (`ctgov/signals.py`) find a stated failure or harm, no stated success, evidence from this trial and not from animals or other studies, and no sign the failure came from too few events. Otherwise the trial is held for a person, never published as counting against its claim. Any stop reason that states success holds the trial, whatever the classifier says: the classifier never gives Success or Endpoint Met.

How a record is built:
- The treatment is taken from the registry's arm types: interventions in experimental or other arms, not in placebo, sham, active-comparator or no-intervention arms. A control-sounding name (placebo, sham, vehicle, standard or usual care, no intervention) is never named as the treatment, whatever arm it is filed under. `source.changes` says which way was used.
- The registry's own stop-reason text is kept word for word, as the registry displays it (its markdown and HTML escapes removed).
- `stop_reasons_by` names the model and revision that classified it.
- Every record is tier `registry`. The registry's own result PubMed IDs are kept in `source.original_labels.resultReferencePmids` as the source's words; raising a record to `published` needs a real check later.
- `tested_on` lists the conditions the registry gives; entries that are really arm, control or design names are left out of the claim and listed in `source.changes`. A planned (estimated) enrolment is never reported as the number of people tested.

The `ctgov` workflow runs all three steps on GitHub's runners (this needs internet access to ClinicalTrials.gov and Hugging Face), by hand (`limit`, and `raw_ncts` to keep chosen raw registry entries) or when a branch named `run/ctgov-<N>` or `run/ctgov-all` is pushed. **Unreviewed records are never committed in the clear to this public repo**: the output is encrypted (AES-256, with the key wrapped by the reviewer's RSA public key in `.github/run-output-key.pub.pem`) and only the encrypted files are committed, to the branch `run-output`.

## Tests

```
pip install -r requirements.txt pytest
git clone https://github.com/webspider999/negative-result-record   # the validator
pytest -q
```

159 tests, at least one per logged fix. Tests for the stop-reason rules quote real registry stop-reason texts from the full run (NCT numbers in comments), because the rules were set against them. The test trials around them are made-up test data shaped like ClinicalTrials.gov records, not real trials.

## Licence

Code: CC0. Records: CC BY 4.0, credit = the record's ID and address; content from a source stays under that source's terms (see the format's SPEC).
