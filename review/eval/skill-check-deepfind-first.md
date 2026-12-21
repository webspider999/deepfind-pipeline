---
name: check-deepfind-first
description: Use before running an experiment, a training run, a trial or any attempt to test an idea, treatment or method, and before proposing one. Reads this project's own record of failed attempts, then DeepFind's records of failed attempts, and reports every record that bears on the plan with its ID.
---

# Check before you try something

DeepFind keeps records of attempts that failed: what was tried, on what, and what happened, each from its source. Its
records today are clinical trials stopped early, from ClinicalTrials.gov, and a few software and machine-learning dead
ends logged by their authors in the Null Registry. A search that lists nothing says nothing about whether an idea was
tried, works or is safe.

The `deepfind` connector in this plugin has three tools:

- `deepfind_search(names)`: give the names in question (a treatment, a condition, or for another field the approach's own
  words: "sorafenib breast cancer", "ancrod acute ischemic stroke", "SQLite NFS"). It finds the names DeepFind holds in
  what you give, says which words it did not read, and lists the records that hold every name it read, each with how it
  matched: as the treatment tested, as one given beside it, as a condition, or as a tag.
- `deepfind_get_record(id)`: one record in full, with any known problem DeepFind lists for it and, for a trial, its arms
  as the registry lists them.
- `deepfind_check_answer(answer)`: the hallucination checker; see "Before you report".

## When DeepFind cannot be reached

If the plugin's `deepfind` tools are missing or every call fails (in Claude Code on the web, the session's network may
refuse deepfind.com), use the DeepFind connector of the app you run in if it has one: the same tools under another
prefix. If a call answers "try again" or a gateway error, retry it once: the tools only read. If DeepFind still cannot be
reached, say so in the report, under "No record", as "DeepFind could not be reached; nothing was checked", and do not
drop or keep an idea on DeepFind's account. Never answer as if a search had listed nothing.

## Before each experiment

1. **Read this project's own record first.** Before DeepFind, read what this project already knows failed: every draft
   in `deepfind-drafts/`, and every `Dropped:` line in the run's notes or log and in `deepfind-drafts/dropped.md`. An
   idea this project already ran to a failure, or dropped, is the closest record there is.
2. **Name what you are about to test.** The treatment, method or intervention, and what it is tested on (a condition, a
   population, a dataset, a system). Write them as plain names.
3. **Search DeepFind.** Call `deepfind_search` with the names together, then with each alone if the first lists nothing.
   Read the words it says it did not read: a record listed is listed for the other names only.
4. **Read every record that may bear on the plan** with `deepfind_get_record`, all of it: the claim it tested, what it
   was tested on, the method, the outcome, how far it holds, whether it counts against its claim, its known problems
   and answer notes. Never judge a record from its first line or from the search listing.
5. **Adopt or reject each record, in a table, before you propose anything.** One row per record that bears on the plan,
   this project's and DeepFind's:

   | Record | What it tried, on what | What happened | Adopt or reject | Why |
   |---|---|---|---|---|

   "Adopt" means the record bears on this plan as it stands; "reject" means it does not, and the reason says why in the
   record's own terms: a different treatment, dose, population, dataset or setup than the plan's; a scope (`setup_bound`,
   `sample_bound`) the plan falls outside; a stop that did not test the idea (money, enrolment, a sponsor's decision); a
   known problem with the record. Never adopt or reject on a record's first line alone.
6. **Report what the records say, under four headings, each record with its ID**, and nothing more:
   - **Ruled out, as tested**: the records that count against their claim (`counts against its claim: yes`), for what
     each tested, as tested; give each stop reason or outcome in the record's own words.
   - **Started, never tested**: attempts stopped for a reason that did not test the idea: money, slow enrolment,
     logistics, a sponsor's decision. Say the reason as the record gives it.
   - **Outside a failure's limits**: where the plan differs from a failed attempt in a way the record itself names, in
     the record's words (its `does_not_apply_when`, its scope, what it was tested on), quoted.
   - **No record**: the names the search did not read, and what was searched and listed nothing.

   Never call a route promising, open, unexplored or worth trying; never rank routes; never suggest an experiment. These
   headings say what the records hold, and only that. A route under "Started, never tested", "Outside a failure's
   limits" or "No record" is one DeepFind holds no failure for, not one shown to work.
7. **When a record shows the same idea already failed under the same setup**, say so and say which record it rests on.
   If the person has told you to run on your own (an overnight loop, for example), drop the idea yourself and log the
   decision where the run keeps its notes (its log or notes file; if it has none, `deepfind-drafts/dropped.md`), one line
   per idea:

   `Dropped: <the idea> — DeepFind <ID> (<the link from its Cite: line>): <what that attempt found, in its own words>`

   Keep the line even when the run is reset, so the next person sees why the idea was not tried.

## Before you report

Send your report in full to `deepfind_check_answer`, the connector's hallucination checker, and fix every problem it
lists. Send the fixed report again, and give only a report it returns no problem for, with nothing added after the check. It checks by code: IDs, quotations, the parts' headings, claims about what DeepFind holds,
sizes no record gives, suggested routes, targets or drug classes in your reading that no record names. It cannot find a statement that is wrong in meaning; read against the records
for that.

## How to say what a record says

- Say where each statement comes from. Under each heading, a statement from a DeepFind record carries its ID, and one
  from this project's own notes says so. Everything else you add (a trial's size the record does not give, a drug's
  class or other names, what a stop reason usually means, a published result) goes in a last part headed "Not from
  DeepFind:". What you work out from the records that no record states (a comparison with this plan, what the records add
  up to) goes in a part headed "Read from DeepFind by this model (may be wrong):".
- Why a record was listed is only what its "Matched" line says. A registry records a trial's stop; it does not stop it.
  When a search lists nothing, say the search listed no record for those words, never that DeepFind has no record.
- Put quotation marks only around words copied character for character from a tool result or a file; if you cannot
  copy them exactly, say it in your own words without quotation marks.
- Give a stop reason in the record's own words; do not turn it into a result ("did not work", "missed its outcome")
  unless the record states one.
- Do not complete a word or a phrase the record cuts with "…"; say it is cut.
- Do not describe a trial's size, arms, comparison group, design, purpose or population beyond what the record and its
  registry arms state.
- Write about the attempt, not the treatment: "a phase 3 trial of ancrod in acute ischemic stroke was stopped for
  futility (DF000000000971)", not "ancrod does not work".

## Citing

Cite a record by its ID and the link in its `Cite:` line, exactly as written: that link names the version you read. The
plain link, `https://deepfind.com/r/<ID>`, always leads to the record's current version. Never shorten, renumber or
invent an ID. An ID that starts with `DF9` is a draft, never issued: never cite it. Records are CC BY 4.0: anyone may
share and adapt them, commercial use included, if they credit each record by its ID and link, link the licence, and say
if they changed it. Content taken from a source stays under that source's terms.
