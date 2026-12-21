"""Null Registry mapper: signature checks, field mapping and the run's left-out rules."""
import base64
import copy
import gzip
import hashlib
import io
import json
import tarfile

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from ctgov.nrr_import import nrr
from nullreg import run as nr_run
from nullreg.mapper import canonical_body, check, map_record, summary_of

COMMIT = "22f7eca9de4f590f4a1043dc768f029ffc59b075"


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def identity(key):
    return "ed25519:" + b64u(key.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo))


def sign(rec, key, prefix="nr"):
    rec = copy.deepcopy(rec)
    rec.pop("id", None)
    rec["provenance"].pop("signature", None)
    rec["provenance"]["author"]["identity"] = identity(key)
    body = canonical_body(rec)
    rec["id"] = f"{prefix}:sha256:" + hashlib.sha256(body).hexdigest()
    rec["provenance"]["signature"] = b64u(key.sign(body))
    return rec


DRAFT = {
    "nrs_version": "0.1",
    "created": "2026-08-06T18:30:00Z",
    "problem": {"statement": "Use CPython threads to parallelize a CPU-bound workload for a wall-clock speedup.",
                "fingerprint": {"domain": "software", "tags": ["python", "gil", "python"]}},
    "approach": {"summary": "Split a pure-Python CPU-bound computation across threading.Thread workers."},
    "failure": {"mode": "performance", "point": "Only one thread runs Python bytecode at a time.",
                "evidence": "CPython documentation (threading module) says so"},
    "environment": {"description": "CPython with the GIL enabled"},
    "transferability": {"scope": "environment_bound", "notes": "Does not transfer to multiprocessing."},
    "confidence": {"level": "reproduced_once", "notes": "Documented upstream."},
    "provenance": {"author": {"type": "mixed", "identity": "x", "model": "claude + human executor"}},
}
KEY = Ed25519PrivateKey.generate()
OTHER = Ed25519PrivateKey.generate()


def mapped(rec, **kw):
    path = f"registry/records/{rec['id'][10:12]}/{rec['id'][10:]}.json"
    return map_record(rec, commit=COMMIT, path=path, retrieved="2026-11-30", added="2026-11-30", **kw)


def test_a_signed_record_checks_and_any_change_breaks_it():
    rec = sign(DRAFT, KEY)
    assert check(rec, rec["id"][10:]) is None
    bad = copy.deepcopy(rec)
    bad["failure"]["point"] = "It works fine."
    assert check(bad) == "ID is not the hash of the record's canonical body"
    assert check(rec, "0" * 64) == "file name does not match the ID"
    forged = copy.deepcopy(rec)
    forged["provenance"]["signature"] = sign(DRAFT, OTHER)["provenance"]["signature"]
    assert check(forged) == "signature does not verify"
    unsigned = copy.deepcopy(rec)
    unsigned["provenance"]["signature"] = ""
    assert check(unsigned) == "unsigned"


def test_fields_map_as_the_format_table_says():
    rec = sign(DRAFT, KEY)
    out, why = mapped(rec)
    assert why is None and nrr.validate(out)[0] == []
    assert out["claim"].startswith("In the setup it was tested on, it is possible to use CPython threads")  # setup_bound, 0.6
    assert ", this way: " in out["claim"] and out["claim"].endswith(".")
    assert out["tested_on"]["description"] == "CPython with the GIL enabled"
    assert out["method"]["description"] == DRAFT["approach"]["summary"]
    assert out["outcome"]["description"].endswith("Evidence in the record: CPython documentation (threading module) says so.")
    assert (out["failure_type"], out["counts_against_claim"]) == ("method_dead_end", "yes")
    assert out["transferability"] == {"scope": "setup_bound", "does_not_apply_when": "Does not transfer to multiprocessing."}
    assert out["confidence_tier"] == "deposited"
    assert out["performed_by"] == "mixed" and out["field"] == "Computer Science"
    assert out["tags"] == ["python", "gil"]
    assert out["source"]["licence"] == "CC0-1.0" and out["source"]["record_id"] == rec["id"]
    assert out["source"]["url"].startswith(f"https://github.com/therealcodyinman/nullregistry/blob/{COMMIT}/registry/records/")
    assert out["id"].startswith("DF93") and nrr.is_draft_id(out["id"])
    # The author's own confidence is kept as their label, never used; the authoring date is not a result date.
    assert out["source"]["original_labels"]["confidence.level"] == "reproduced_once"
    assert "result" not in out["dates"]
    # mapper 0.7 (L-nullreg-14): the setup leads, since the goal does not name the GIL
    assert out["summary"] == ("In CPython with the GIL enabled, trying to use CPython threads to parallelize a CPU-bound "
                              "workload for a wall-clock speedup: \u201cOnly one thread runs Python bytecode at a time\u201d "
                              "(one entry in the Null Registry, a public log of failed approaches, not yet checked by anyone else).")


def test_scope_and_author_type_are_renamed_not_judged():
    for src, ours in (("universal", "broad"), ("data_bound", "sample_bound"), ("unknown", "unknown")):
        d = copy.deepcopy(DRAFT)
        d["transferability"]["scope"] = src
        assert mapped(sign(d, KEY))[0]["transferability"]["scope"] == ours
    d = copy.deepcopy(DRAFT)
    d["provenance"]["author"]["type"] = "agent"
    assert mapped(sign(d, KEY))[0]["performed_by"] == "ai_agent"


def test_detail_is_the_method_when_there_is_one_and_no_evidence_means_no_record():
    d = copy.deepcopy(DRAFT)
    d["approach"]["detail"] = "threading.Thread x 8 on a 16-core box"
    assert mapped(sign(d, KEY))[0]["method"]["description"] == "threading.Thread x 8 on a 16-core box"
    d = copy.deepcopy(DRAFT)
    d["failure"]["evidence"] = "  "
    assert mapped(sign(d, KEY)) == (None, "no evidence in the record")


def test_only_someone_elses_confirmation_raises_the_tier():
    rec = sign(DRAFT, KEY)
    mine = {"provenance": {"author": {"identity": identity(KEY)}}}
    theirs = {"provenance": {"author": {"identity": identity(OTHER)}}}
    assert mapped(rec, confirmations=[mine])[0]["confidence_tier"] == "deposited"
    out = mapped(rec, confirmations=[mine, theirs])[0]
    assert out["confidence_tier"] == "reproduced"
    assert "confirmed by 1 independent check)" in out["summary"]


def test_a_long_goal_falls_back_to_the_approach_and_the_summary_is_one_sentence():
    s = summary_of("Do " + "a " * 200 + "thing.", "Split the job.", "performance", 0)
    assert s.startswith("Trying to split the job") and len(s) <= 300
    assert summary_of("Do " + "a " * 200, "Do " + "b " * 200, "performance", 0) is None
    # mapper 0.7 (L-nullreg-13): a point too long to quote whole is not cut; the first line says it is in the record
    s = summary_of("Split the job.", "Split it.", "performance", 0, point="Too long " * 40 + "to fit.")
    assert s == ("Trying to split the job failed; the author's reason is in the record (one entry in the Null Registry, "
                 "a public log of failed approaches, not yet checked by anyone else).")


def _archive(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, obj in files.items():
            data = json.dumps(obj).encode()
            info = tarfile.TarInfo("nullregistry-abc/" + name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_the_run_leaves_out_tampered_superseded_refuted_and_tombstoned_records(tmp_path):
    def path(r, kind="records"):
        h = r["id"].split(":")[-1]
        return f"registry/{kind}/{h[:2]}/{h}.json"
    good = sign(DRAFT, KEY)
    d = copy.deepcopy(DRAFT); d["problem"]["statement"] = "Use CPython threads for a speed-up, second attempt here."
    old = sign(d, KEY)
    d = copy.deepcopy(DRAFT); d["problem"]["statement"] = "Use CPython threads for a speed-up, third attempt here."
    d["provenance"]["supersedes"] = old["id"]
    new = sign(d, KEY)
    d = copy.deepcopy(DRAFT); d["problem"]["statement"] = "Use CPython threads for a speed-up, fourth attempt here."
    refuted = sign(d, KEY)
    d = copy.deepcopy(DRAFT); d["problem"]["statement"] = "Use CPython threads for a speed-up, fifth attempt here."
    tampered = sign(d, KEY); tampered["failure"]["point"] = "Changed after signing."
    tomb = {"tombstone_version": "0.1", "id": "nr:sha256:" + "a" * 64}
    v = {"nrs_version": "0.1", "created": "2026-09-01T00:00:00Z", "references": refuted["id"], "verdict": "refuted",
         "environment": {"description": "CPython 3.13 free-threaded"}, "evidence": "It scaled on 8 cores.",
         "provenance": {"author": {"type": "human", "identity": "x"}}}
    v = sign(v, OTHER, prefix="nrv")
    files = {path(good): good, path(old): old, path(new): new, path(refuted): refuted, path(tampered): tampered,
             "registry/records/aa/" + "a" * 64 + ".json": tomb, path(v, "verifications"): v,
             "README.md": {"not": "a record"}}
    src = tmp_path / "source"; src.mkdir()
    (src / "repo.tar.gz").write_bytes(_archive(files))
    (src / "fetch.json").write_text(json.dumps({"commit": COMMIT, "retrieved": "2026-11-30", "repo": "x"}))
    assert nr_run.main(["--source", str(src), "--out", str(tmp_path / "out")]) == 0
    recs = [json.loads(l) for l in gzip.open(tmp_path / "out" / "records.jsonl.gz", "rt")]
    assert sorted(r["source"]["record_id"] for r in recs) == sorted([good["id"], new["id"]])
    left = {x["id"]: x["reason"] for x in map(json.loads, open(tmp_path / "out" / "review" / "left-out.jsonl"))}
    assert left[old["id"]] == f"superseded by {new['id']}"
    assert left[refuted["id"]].startswith("refuted by a verification record")
    assert left[tampered["id"]] == "ID is not the hash of the record's canonical body"
    assert left[tomb["id"]] == "tombstoned by the registry (body removed)"


def test_the_claim_is_one_statement_not_a_form():
    # mapper 0.1 wrote "This approach reaches the goal. Goal: … Approach: …" (design check of v122, issue 8)
    from nullreg.mapper import claim_of
    # mapper 0.3 (check of v153, item 4): the goal already names the approach, so it is said once, without code marks
    assert claim_of("Iterate safely over files by writing `for f in $(ls)` in a shell script.",
                    "Loop with for f in $(ls) and process each $f.") == (
        "It is possible to iterate safely over files by writing for f in $(ls) in a shell script (the approach that was tried).")
    assert claim_of("Use threads.", "PyTorch DataLoader workers as threads.").endswith("this way: PyTorch DataLoader workers as threads.")  # a name keeps its capitals


def test_v04_notes_that_say_where_it_applies_are_not_an_exception():
    # round-2 audit: "Applies wherever the column charset is utf8mb3" sat in does_not_apply_when (DF937737101213 and 5 more)
    d = copy.deepcopy(DRAFT)
    d["transferability"]["notes"] = "Applies wherever the column charset is utf8mb3."
    out, why = mapped(sign(d, KEY))
    assert why is None and out["transferability"]["does_not_apply_when"] is None
    d["transferability"]["notes"] = "Applies wherever the column charset is utf8mb3. Columns declared utf8mb4 are unaffected."
    out2, _ = mapped(sign(d, KEY))
    assert out2["transferability"]["does_not_apply_when"] == "Columns declared utf8mb4 are unaffected."
    assert 'Where it applies, in the author\'s words: "Applies wherever the column charset is utf8mb3."' in out["tested_on"]["description"]


def test_v04_a_sentence_ending_in_a_semicolon_ends_there():
    # DF933315429157: "Applies only to models with mode-dependent layers (Dropout, BatchNorm, etc.); models without them ..."
    # was quoted "... etc.);."
    d = copy.deepcopy(DRAFT)
    d["transferability"]["notes"] = "Applies only to test models with test layers (A, B, etc.); test models without them are unaffected."
    out, why = mapped(sign(d, KEY))
    # mapper 0.7 (L-nullreg-15, C3): "test models without them" refers back to the part before the ";", so the two stay one
    # sentence where it does not apply; 0.6 showed "test models without them are unaffected." alone, its "them" lost
    assert why is None and out["transferability"]["does_not_apply_when"] == (
        "Applies only to test models with test layers (A, B, etc.); test models without them are unaffected.")


# ---- mapper 0.5: the gate's first run and its blind audit (3 Dec 2026) ----

def test_v05_an_abbreviation_ends_no_sentence_and_an_aside_goes_before_the_point():
    # DF933120796038 was quoted "Trisecting a general angle (e.g"; DF937129493795 stopped at "(means, variances, feature
    # rankings)…", before what goes wrong
    d = copy.deepcopy(DRAFT)
    d["failure"]["point"] = ("Trisecting a test angle (e.g. 60 degrees) requires solving a test cubic that no finite test "
                             "construction can reach, so the test search cannot end.")
    from nullreg.mapper import first_sentence
    assert first_sentence(d["failure"]["point"]).endswith("so the test search cannot end")
    d["environment"] = {}
    d["problem"]["statement"] = "Preprocess a test dataset."
    d["failure"]["point"] = ("Statistics learned in test preprocessing (means, variances, test feature rankings, test codes) "
                             "incorporate test-set information.")
    out, _ = mapped(sign(d, KEY))
    assert "incorporate test-set information\u201d" in out["summary"] and "(means, variances" in out["summary"]


def test_v05_trying_to_needs_a_verb_and_the_records_words_come_before_the_mode():
    # DF936120528992 "Trying to on error, retry right away ..."; DF931630859645 gave "it was blocked by an outside
    # constraint" and no reason
    d = copy.deepcopy(DRAFT)
    d["environment"] = {}
    d["approach"]["summary"] = "On error, retry right away with no delay."
    d["problem"]["statement"] = ("Recover from short test failures of a shared test service by having every test client "
                                 "retry failed test requests at once, in a tight loop, with no backoff and no jitter at all.")
    out, _ = mapped(sign(d, KEY))
    assert "trying to on error" not in out["summary"].lower() and out["summary"].startswith("Trying to recover")
    d = copy.deepcopy(DRAFT)
    d["failure"]["mode"] = "external_constraint"
    d["problem"]["statement"] = "Mint a least-privilege test token for a test bot account that is an outside collaborator on another test user's repository."
    d["approach"]["summary"] = ("Create a test token on the test bot account with the owner set to the bot, expecting the "
                                "collaborator repository to appear under repository access in the test selector.")
    d["failure"]["point"] = "The collaborator repository never appears in the test token's repository selector; tokens reach only the owner's repositories."
    out, _ = mapped(sign(d, KEY))
    # mapper 0.7 (L-nullreg-13): no mode wording, and no quote cut short of the point ("never appears in the…"): the
    # point is whole, or the first line says it is in the record
    assert "outside constraint" not in out["summary"] and "never appears in the\u2026" not in out["summary"]
    assert ("tokens reach only the owner's repositories" in out["summary"]
            or "the author's reason is in the record" in out["summary"])


def test_v05_a_sentence_saying_where_it_applies_leaves_does_not_apply_when_wherever_it_stands():
    # DF931013926162 "... Fully applies to standard CPython pure-Python workloads." was the note's last sentence
    d = copy.deepcopy(DRAFT)
    d["transferability"]["notes"] = "Does not transfer to multiprocessing. Fully applies to pure-Python test workloads."
    out, _ = mapped(sign(d, KEY))
    assert out["transferability"]["does_not_apply_when"] == "Does not transfer to multiprocessing."
    assert "Fully applies to pure-Python test workloads." in out["tested_on"]["description"]


# mapper 0.6 (strict blind read, 20 Dec 2026): L-nullreg-9, -10, -11 and the mapper named in what was changed.
# Test data is made up; each test names the real record it comes from.

def test_v06_the_record_names_the_mapper_that_made_it():
    out, _ = mapped(sign(DRAFT, KEY))
    import re
    m = re.search(r"DeepFind [^:;,]*?mapper [0-9]+(?:\.[0-9]+)*", out["source"]["changes"])   # as review/issue.py reads it
    assert m and m[0] == "DeepFind Null Registry mapper 0.7"


def test_v07_a_quote_is_the_sources_characters_never_spliced_never_cut_short():
    # DF936059782063: "type": "module" was quoted as 'type': 'module'. DF930526715629: 0.5 stopped at "retained in history
    # permanently"; 0.6 joined its first and last clauses with "…", a link the source lacks (L-nullreg-12, 5 of 13)
    d = copy.deepcopy(DRAFT)
    d["failure"]["point"] = ('Every test version of every test blob is kept in test history for good; removing a test file '
                             'in a later test commit leaves every earlier copy in the test pack, so test clone size never '
                             'drops without rewriting test history and that runs on long enough not to fit. More test words.')
    out, _ = mapped(sign(d, KEY))
    assert "\u2026 so test clone size" not in out["summary"] and "kept in test history for good\u2026" not in out["summary"]
    assert "the author's reason is in the record" in out["summary"] and len(out["summary"]) <= 300
    d["failure"]["point"] = 'Test packages declaring "type": "module" cannot be required on old test runtimes.'
    out, _ = mapped(sign(d, KEY))
    assert '\u201cTest packages declaring "type": "module" cannot' in out["summary"]


def test_v06_no_quote_is_cut_inside_brackets_or_inside_a_call():
    # DF933104301964: a clause cut inside "[1, 10, 2, 21]"; DF933222423714: "hash(key)" read as an aside
    from nullreg.mapper import quotes_of
    tiers = quotes_of("With no test comparator, sort() orders test items as text, yielding [1, 10, 2, 21] in the test.")
    assert not any("[1 \u2026" in q or "[1, 10\u2026" in q for t in tiers for q in t)
    tiers = quotes_of("Test placement is hash(key) mod the test count, so changing the test count moves every test key.")
    assert all("hash(key)" in q for q in tiers[0])


def test_v06_the_first_line_states_the_problem_before_the_approach_when_both_fit():
    # DF937129493795: "fit the transformer on the full dataset" read as a neural network; the problem says "a scaler,
    # imputer, or feature selector"
    d = copy.deepcopy(DRAFT)
    d["problem"]["statement"] = "Preprocess a test dataset by fitting a test scaler on all rows before splitting it."
    d["approach"]["summary"] = "Fit the test transformer on the full test dataset, then split."
    out, _ = mapped(sign(d, KEY))
    assert out["summary"].startswith("In CPython with the GIL enabled, trying to preprocess a test dataset by fitting a test scaler")


def test_v06_a_failure_bound_to_its_setup_is_claimed_in_that_setup():
    # DF936059782063: "It is possible to load an ESM-only npm package … with require()" read as false everywhere
    d = copy.deepcopy(DRAFT)
    d["transferability"]["scope"] = "universal"
    out, _ = mapped(sign(d, KEY))
    assert out["claim"].startswith("It is possible to ")
    d["transferability"]["scope"] = "environment_bound"
    out, _ = mapped(sign(d, KEY))
    assert out["claim"].startswith("In the setup it was tested on, it is possible to ")


# mapper 0.7 (second page read and the release gate of 21 Dec 2026: C1 to C4, D1 to D3; L-nullreg-12 to -17)

def test_v07_the_first_line_names_the_setup_unless_the_goal_already_does():
    # L-nullreg-14: DF931013926162 "use CPython threads" with no "GIL enabled"; L-nullreg-17: a JavaScript sort with no
    # JavaScript, a PyTorch model with no PyTorch
    from nullreg.mapper import setup_of, names_setup
    assert setup_of("CPython with the GIL enabled (all standard builds through 3.12; free-threaded builds are opt-in).") \
        == "CPython with the GIL enabled"
    assert setup_of("All ECMAScript engines. Where it applies …") == "all ECMAScript engines"
    assert names_setup("run inference with a PyTorch model containing Dropout", "PyTorch models containing test layers")
    assert not names_setup("use CPython threads to parallelize", "CPython with the GIL enabled")


def test_v07_notes_go_where_they_belong_exceptions_fixes_remarks():
    # C1 (DF000000043263, DF000000042681, DF000000042875 on their pages): fixes and remarks under "Where it does not apply"
    from nullreg.mapper import notes_of
    a, exc, fix, rem = notes_of("A test set used exactly once, or nested CV, avoids it.")
    assert (exc, fix) == (None, "A test set used exactly once, or nested CV, avoids it.")
    a, exc, fix, rem = notes_of("Fix (utf8mb4) is universal; MySQL 8 deprecates utf8mb3.")
    assert exc is None and fix == "Fix (utf8mb4) is universal." and rem == "MySQL 8 deprecates utf8mb3."
    a, exc, fix, rem = notes_of("A globbing for-loop avoids it; tightly controlled filenames may hide the bug without fixing it.")
    assert exc is None and fix == "A globbing for-loop avoids it." and "may hide the bug" in rem    # not an exception
    a, exc, fix, rem = notes_of("Intrinsic to bcrypt. Does not apply to Argon2 or scrypt. Note: pre-hashing has pitfalls.")
    assert (a, exc, rem) == ("Intrinsic to bcrypt.", "Does not apply to Argon2 or scrypt.", "Note: pre-hashing has pitfalls.")


def test_v07_a_fix_is_the_sources_advice_and_a_remark_the_authors_note():
    d = copy.deepcopy(DRAFT)
    d["transferability"]["notes"] = "Does not transfer to multiprocessing; the fix is a process pool. Note: test remark."
    out, _ = mapped(sign(d, KEY))
    assert out["transferability"]["does_not_apply_when"] == "Does not transfer to multiprocessing."
    assert out["advice"] == {"recommended_alternative": "the fix is a process pool.", "by": "source",
                             "evidence_location": "transferability.notes"}
    assert out["outcome"]["description"].endswith("The author also notes: \u201cNote: test remark.\u201d")
    nrr.validate(out) if hasattr(nrr, "validate") else None


def test_v07_read1_a_contrast_or_a_caution_is_never_an_exception_of_its_own():
    # read 1 of mapper 0.7, 20 Dec 2026: DF936069710692, DF931630859645, DF931687010908, DF936059782063, DF933788727562
    from nullreg.mapper import notes_of, setup_of
    a, exc, fix, rem = notes_of("Libraries built on mutation (MobX) intentionally opt out; plain useState require new references.")
    assert exc == "Libraries built on mutation (MobX) intentionally opt out; plain useState require new references."
    a, exc, fix, rem = notes_of("Does not apply when the owner owns it. GitHub lists this gap as temporary; re-verify before relying on it.")
    assert exc == "Does not apply when the owner owns it." and rem == "GitHub lists this gap as temporary; re-verify before relying on it."
    a, exc, fix, rem = notes_of("Single-writer SQLite is unaffected. Some stacks lock correctly, but the guidance is to not rely on it.")
    assert exc == "Single-writer SQLite is unaffected." and rem.startswith("Some stacks lock correctly")
    assert notes_of("Trigram/FTS solutions are engine-specific.")[2] is None
    a, exc, fix, rem = notes_of("Stateless transforms do not leak; the fix is fitting within the training fold.")
    assert exc == "Stateless transforms do not leak." and fix == "the fix is fitting within the training fold."
    assert setup_of("Current evergreen browsers embedding iframes.") == "current evergreen browsers embedding iframes"


def test_v07_read1_an_exception_followed_by_a_caution_stays_an_exception():
    # DF936059782063: "Recent Node versions can require() synchronous-graph ESM; check your runtime …" is where it does not apply
    from nullreg.mapper import notes_of
    a, exc, fix, rem = notes_of("Recent Node versions can require() synchronous-graph ESM; check your runtime before treating this as a wall.")
    assert exc.startswith("Recent Node versions can require() synchronous-graph ESM;") and rem is None
