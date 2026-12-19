# DeepFind's own negative knowledge (19 Dec 2026)

Web, 19 Dec: "I want every finding and issue from gate or here turned into the records. We can use deepfind itself as a way
to see if it works, improve deepfind and improve the negative knowledge system by findings about our own project."

`build.py` turns every finding about DeepFind's own work into a Negative Result Record (format 0.1, `origin: agent_log`,
tier `deposited`, draft IDs only, never issued):

| File | What | IDs |
|---|---|---|
| `gate.jsonl` | every non-ok verdict of the Opus gate, and of the checker tests where the test's own key confirms it | DF941… |
| `reads.jsonl` | every non-ok verdict of the blind reads, planted records left out | DF942… |
| `lessons.jsonl` | every lesson (L-…) of the lesson banks and lesson docs | DF943… |
| `pilot.jsonl` | the hand-written records of 18 and 19 Dec, renumbered | DF944… |

DF94 never meets a source draft (ClinicalTrials.gov DF90, FORRT DF91/DF92, Null Registry DF93). The records quote
unreviewed records and registry entries, so they live encrypted on `run-output` (`runs/selfrec-20261219.*`; decrypt with
`review/decrypt_run.sh selfrec-20261219 OUTDIR`), with the gate's ledger, the lesson sources and the two checks of the
conversion. `build.py` reads the review workspace's own paths (`/home/claude/…`); it is kept here so the method is in the repo.

`ask.py "question"` ranks the records for a question an agent asks before a change (BM25 over summary, outcome, method,
tags). The live search cannot hold these records: `build.search_parts` refuses any claim that is not a ClinicalTrials.gov
claim, and any `tested_on` that does not list a registry's conditions.
