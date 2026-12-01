# Review tools

What a person (or a reviewing agent) uses to read a run before anything from it is published or given an ID. They used to live only in the review chat's workspace and were lost with it; they are kept here so every run is read the same way. Every tool reads decrypted output in the review workspace and writes there: nothing here ever puts a record in the clear in this repo.

| Tool | What it does |
|---|---|
| `decrypt_run.sh RUN_ID OUTDIR [KEY]` | Decrypts one run from the branch `run-output` with the reviewer's private key (`$DEEPFIND_RUN_KEY`) |
| `remap.py --repo <checkout> --run <run dir> --raw '<glob>' --out remap.json` | Re-maps fetched registry entries (workflow `ctgov-raw`) with any commit of this repo and the run's own labels |
| `diff.py old.json new.json` | Compares two re-maps trial by trial: every move and every changed claim |
| `diff_runs.py <old run> <new run>` | Compares two full runs the same way; a run must change exactly what the re-map predicted |
| `scans.py <records.jsonl.gz> …` | Scans every record for text a reader or a model trips on; each scan comes from a real finding in `CHANGELOG.md` |

## The order, for every change

1. Re-map every fetched registry entry with the old and the new mapper (`git worktree add ../old <commit>` for the old one), and `diff.py` them. Read every change beside its registry entry.
2. A reader audit by a separate agent on the changed records and a fresh random sample: it reads each record as a newcomer (the first line only), as an AI model (the whole record) and as a specialist (with the source open).
3. The full test suite.
4. Push, run, decrypt, `diff_runs.py` against the previous run, `scans.py` on every record.

## A workspace without the private key

Generate a new pair (`openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:4096 -out run-output-key.pem`), commit only the public key (`openssl pkey -in run-output-key.pem -pubout -out .github/run-output-key.pub.pem`), and rerun what you need to read. Earlier runs stay readable only to the holder of the earlier key.
