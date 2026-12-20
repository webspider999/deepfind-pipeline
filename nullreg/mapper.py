"""Mapper 3: Null Registry (NRS-0.1) onto the Negative Result Record format 0.1.

The Null Registry (https://nullregistry.org) keeps one signed JSON file per dead end in its Git repository
(registry/records/<hh>/<hash>.json, CC0). Its public index carries only a summary of each record, so the mapper
reads the record files themselves, pinned to a commit.

Every record is checked before it is taken in: its ID must be the SHA-256 of its canonical body (RFC 8785, without
`id` and `provenance.signature`), the file name must match the ID, and the Ed25519 signature must verify against the
public key in `provenance.author.identity`. A record that fails any check, has been tombstoned, superseded or refuted,
or lacks a required field is left out with the reason.

How each field maps (the format's source table):
  claim                  "It is possible to <problem.statement>, this way: <approach.summary>." (one statement)
  tested_on              environment.description
  method                 approach.detail (approach.summary when the record has no detail)
  outcome                failure.point and failure.evidence, in the record's words
  failure_type           method_dead_end
  counts_against_claim   yes
  transferability        scope renamed (universal -> broad, environment_bound -> setup_bound, data_bound ->
                         sample_bound); transferability.notes, the author's own view of where it does not apply,
                         goes to does_not_apply_when (0.4: notes that say where it applies go with tested_on instead)
  summary                "Trying to <goal>: \"<failure.point, first sentence>\" (one entry in the Null Registry ...)" (0.4)
  confidence_tier        deposited; reproduced only when a signed verification record by another identity confirms it.
                         The author's own confidence.level is kept in original_labels and never used: in the
                         registry's own rules an author cannot raise it, and its seed records set it themselves.
  performed_by           provenance.author.type (agent -> ai_agent, human -> humans, mixed -> mixed)
  dates.result           not filled: the registry's `created` is when the record was written, not when the
                         failure happened (its DECISIONS.md, item 8)
"""
from __future__ import annotations

import base64
import hashlib
import re

import rfc8785
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_der_public_key

from ctgov.nrr_import import nrr

MAPPER = "nullregistry-mapper 0.6"
SOURCE_NAME = "Null Registry"
SOURCE_LICENCE = "CC0-1.0"
REPO = "https://github.com/therealcodyinman/nullregistry"
DRAFT_BASE = 9_300_000_000  # draft running numbers (DF9...) are never issued

SCOPE = {"universal": "broad", "environment_bound": "setup_bound", "data_bound": "sample_bound", "unknown": "unknown"}
PERFORMED_BY = {"agent": "ai_agent", "human": "humans", "mixed": "mixed"}
FIELD = {"software": "Computer Science", "ml": "Computer Science", "ops": "Computer Science",
         "math": "Mathematics", "bio": "Biology", "chem": "Chemistry"}
# DeepFind's plain wording of the registry's failure.mode code; the code itself is kept in original_labels.
MODE = {
    "incorrect_result": "it gave a wrong result",
    "performance": "it fell short on performance",
    "instability": "it proved unstable",
    "dead_end_reasoning": "it hit a dead end in reasoning",
    "resource_exhaustion": "it ran out of resources",
    "external_constraint": "it was blocked by an outside constraint",
}
ID_RE = re.compile(r"nr:sha256:([0-9a-f]{64})")


def text(v) -> str | None:
    if not isinstance(v, str):
        return None
    v = " ".join(v.split())
    return v or None


def sentence(v: str) -> str:
    """The text ending in a full stop (or the mark it already ends with)."""
    return v if v[-1] in ".!?" else v + "."


def b64url(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def canonical_body(rec: dict) -> bytes:
    body = {k: v for k, v in rec.items() if k != "id"}
    prov = dict(body.get("provenance") or {})
    prov.pop("signature", None)
    body["provenance"] = prov
    return rfc8785.dumps(body)


def check(rec: dict, path_hash: str | None = None) -> str | None:
    """None when the record's ID, file name and signature hold; otherwise what failed."""
    m = ID_RE.fullmatch(rec.get("id") or "")
    if not m:
        return "no valid nr:sha256 ID"
    body = canonical_body(rec)
    if hashlib.sha256(body).hexdigest() != m.group(1):
        return "ID is not the hash of the record's canonical body"
    if path_hash is not None and path_hash != m.group(1):
        return "file name does not match the ID"
    prov = rec.get("provenance") or {}
    ident = (prov.get("author") or {}).get("identity") or ""
    sig = prov.get("signature") or ""
    if not ident.startswith("ed25519:") or not sig:
        return "unsigned"
    try:
        key = load_der_public_key(b64url(ident[len("ed25519:"):]))
        if not isinstance(key, Ed25519PublicKey):
            return "signing key is not Ed25519"
        key.verify(b64url(sig), body)
    except InvalidSignature:
        return "signature does not verify"
    except Exception as exc:  # noqa: BLE001 - a malformed key or signature
        return f"signature could not be checked ({type(exc).__name__})"
    return None


def draft_number(nr_id: str) -> int:
    """A stable draft running number from the record's content hash."""
    return DRAFT_BASE + int(ID_RE.fullmatch(nr_id).group(1)[:12], 16) % 100_000_000


def lcfirst(v: str) -> str:
    """'Iterate …' -> 'iterate …'; a first word with capitals inside it is a name and keeps them (CPython, PyTorch, iOS)."""
    w = v.split(" ", 1)[0]
    return v if any(c.isupper() for c in w[1:]) else v[:1].lower() + v[1:]


def claim_of(statement: str, approach: str, setup_bound: bool = False) -> str:
    """The claim as one statement that can be true or false, in the record's own words: the goal (problem.statement)
    can be reached this way (approach.summary). Mapper 0.1 wrote "This approach reaches the goal. Goal: … Approach: …",
    which read as a form, not a claim."""
    goal = lcfirst(statement.rstrip(". ")).replace("`", "")      # mapper 0.3: code marks are not shown as typed (DF936133866007)
    how = lcfirst(approach.rstrip(". ")).replace("`", "")
    # mapper 0.3 (check of v153, item 4): when the goal already names the approach, the claim says it once
    toks = lambda t: [w.strip(",.;:").lower() for w in t.split()]
    g, h = " ".join(toks(goal)), toks(how)
    # mapper 0.6 (blind read, 20 Dec 2026, L-nullreg-11): a failure the source binds to its setup is claimed in that setup;
    # DF936059782063's "It is possible to load an ESM-only npm package … with require()" read as false everywhere, and
    # recent Node.js can. The setup itself is in what it was tested on.
    lead = "In the setup it was tested on, it is possible to" if setup_bound else "It is possible to"
    if any(" ".join(h[i:i + 3]) in g for i in range(len(h) - 2)):   # "for f in $(ls)" in both
        return f"{lead} {goal} (the approach that was tried)."  # 0.4: "the deposit" was DeepFind's word
    return f"{lead} {goal}, this way: {how}."


ABBREV = re.compile(r"(?i)(?:\b(?:e\.g|i\.e|etc|vs|cf|approx|incl|fig|no|al)\.)$")


def first_sentence(v: str) -> str:
    """mapper 0.5 (gate, 3 Dec 2026): an abbreviation's full stop ends no sentence; DF933120796038 was quoted as
    "Trisecting a general angle (e.g", cut at "e.g. 60°"."""
    # mapper 0.6 (blind read, 20 Dec 2026, DF936059782063): the source's double quotes are kept as they are, so the quote
    # is verbatim; the first line puts the quote in curly quotes instead ('type': 'module' was the source's "type": "module")
    v = re.sub(r"\s+", " ", v).strip().replace("`", "")
    # mapper 0.6 (L-nullreg-10): a sentence ends at a full stop only; 0.5 also ended it at ";", so DF930526715629 was
    # quoted as "… retained in history permanently", without "so clone size never drops without rewriting history"
    for m in re.finditer(r"(?<=[.])\s", v):
        if not ABBREV.search(v[:m.start()]):
            return v[:m.start()].rstrip(" .;")
    return v.rstrip(" .;")


# mapper 0.5 (gate): "Trying to" needs a verb; DF936120528992's approach "On error, retry right away ..." read
# "Trying to on error, retry ..."
NOT_A_VERB = {"on", "if", "when", "for", "with", "by", "after", "before", "in", "at", "from", "during", "using", "via",
              "the", "a", "an", "each", "every", "all", "no", "while", "once", "upon", "as", "to"}


def quote_cut(said: str, room: int | None) -> str:
    """The quote to fit `room`; a bracketed aside goes first, marked by an ellipsis, so the cut keeps the point
    (mapper 0.5, gate: DF937129493795 stopped at "(means, variances, feature rankings)…", before what goes wrong)."""
    if not room or len(said) <= room:
        return said
    lean = re.sub(r"\s*\([^()]{3,}\)", " \u2026", said)
    for t in (lean, said):
        if len(t) <= room:
            return t
    t = lean if lean != said else said
    return t[:t[:room].rfind(" ")].rstrip(" ,;:") + "\u2026"


def clause_ends(t: str) -> list[int]:
    """Where the source closes a clause (",", ";", ":" before a space, or " — "), never inside brackets or quotes
    (DF933104301964's "[1, 10, 2, 21]" is no clause)."""
    ends, depth, quote = [], 0, False
    for i, c in enumerate(t):
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth = max(0, depth - 1)
        elif c == '"':
            quote = not quote
        elif not depth and not quote and i + 1 < len(t) and t[i + 1] == " ":
            if c in ",;:" or (c == "\u2014" and i and t[i - 1] == " "):
                ends.append(i)
    return ends


def quotes_of(said: str) -> list[list[str]]:
    """mapper 0.6 (blind read, 20 Dec 2026, L-nullreg-10): the quotes a first line may use, in tiers, best first; each is
    the source's own words, any cut marked by an ellipsis, and none cut inside a clause. Tier 1: the whole sentence, then
    without a bracketed aside. Tier 2: the first clauses and the last, the middle dropped, since the source's point is
    often its last clause ("so clone size never drops without rewriting history", DF930526715629; "which is not
    constructible", DF933120796038). Tier 3: the leading clauses alone, ending where the source closes a clause."""
    lean = re.sub(r"\s+\([^()]{3,}\)", " \u2026", said)        # an aside has a space before it; hash(key) is code
    lean = re.sub(r"\u2026([,;:])", "\u2026", lean)               # "references …; mutating" reads as "references … mutating"
    tiers = [[said] + ([lean] if lean != said else []), [], []]
    cuts = clause_ends(lean)
    if cuts:
        head = lambda c: lean[:c].rstrip(" ,;:\u2014")
        tail = lean[cuts[-1] + 1:].strip(" ,;:\u2014")
        if len(tail) >= 25:
            tiers[1] = [head(c) + " \u2026 " + tail for c in reversed(cuts[:-1]) if not head(c).endswith("\u2026")]
        tiers[2] = [head(c) + "\u2026" for c in reversed(cuts) if not head(c).endswith("\u2026")]
    return [[q for q in dict.fromkeys(t) if len(q) >= 20] for t in tiers]


def summary_of(statement: str, approach: str, mode: str, confirmed: int, point: str | None = None) -> str | None:
    # mapper 0.3 (reader audit): "Null Registry deposit" explained nothing to a newcomer; the short form only when needed.
    # mapper 0.4 (round-2 audit): what happened in the record's own words (failure.point), not DeepFind's wording of its mode
    # code ("it ran out of resources" for a repository that never shrinks, DF930526715629); the mode's wording only when the
    # record's words will not fit.
    checked = (f"confirmed by {confirmed} independent check{'s' if confirmed > 1 else ''}" if confirmed
               else "not yet checked by anyone else")
    said = first_sentence(point) if point else None
    sures = (f"one entry in the Null Registry, a public log of failed approaches, {checked}",
             f"one entry in the Null Registry of failed approaches, {checked}",
             f"one failed approach in the Null Registry, {checked}",  # mapper 0.5: room for the record's own words
             f"one Null Registry entry, {checked}",                   # mapper 0.6: room for a quote kept whole
             f"Null Registry, {checked}")
    goals = [lcfirst(g.rstrip('.')).replace('`', '') for g in (statement, approach)]
    goals = [g for g in goals if g.split(" ", 1)[0].lower().strip(",") not in NOT_A_VERB] or goals[:1]
    # mapper 0.5 (gate: DF931630859645 gave "it was blocked by an outside constraint" and no reason): the record's own
    # words in a shorter quote before the mode's wording
    # mapper 0.6 (blind read, 20 Dec 2026): the best quote tier that fits; within a tier, the goal in the problem's own
    # words before the approach's (DF930253410466's first line was built from the approach and lost "on a highly
    # imbalanced dataset"). The quote is in curly quotes, so the source's own straight quotes stay as they are.
    for tier in (quotes_of(said) if said else ()):
        for g in goals:
            for w in tier:
                for sure in sures:
                    s = f"Trying to {g}: \u201c{w}\u201d ({sure})."
                    if len(s) <= 300:
                        return s
    # when no quote that keeps whole clauses fits: as 0.5, the record's words cut at a word, the problem's goal first,
    # before the mode's wording, which gives no reason (L-nullreg-8, DF931630859645)
    for g in goals:
        for room in ((120, 80, 55, 45) if said else ()):
            w = quote_cut(said, room)
            for sure in sures:
                s = f"Trying to {g}: \u201c{w}\u201d ({sure})."
                if len(s) <= 300:
                    return s
    for sure in sures:
        for g in goals:
            s = f"Trying to {g}: {MODE[mode]} ({sure})."
            if len(s) <= 300:
                return s
    return None


# mapper 0.4 (round-2 audit): six records' transferability.notes say where the failure applies ("Applies wherever the column
# charset is utf8mb3"), not where it does not; under does_not_apply_when a model reads the opposite
APPLIES = re.compile(r"(?i)^\s*(applies|it applies|holds|property of|specified across|universal|general|any |all |every )")
APPLIES_ANY = re.compile(r"(?i)\b((fully |only )?applies|it applies|holds for)\b")


def map_record(rec: dict, *, commit: str, path: str, retrieved: str, added: str,
               confirmations: list[dict] | None = None) -> tuple[dict | None, str | None]:
    """Return (record, None) or (None, reason it was left out). `rec` must already have passed check()."""
    problem, approach, failure = rec.get("problem") or {}, rec.get("approach") or {}, rec.get("failure") or {}
    trans, conf, prov = rec.get("transferability") or {}, rec.get("confidence") or {}, rec.get("provenance") or {}
    author = prov.get("author") or {}
    statement, summary_a = text(problem.get("statement")), text(approach.get("summary"))
    point, evidence = text(failure.get("point")), text(failure.get("evidence"))
    mode = failure.get("mode")
    if not (statement and summary_a and point):
        return None, "a required field is empty"
    if mode not in MODE:
        return None, f"unknown failure mode ({mode})"
    if not evidence:
        return None, "no evidence in the record"
    scope = trans.get("scope")
    if scope not in SCOPE:
        return None, f"unknown transferability scope ({scope})"
    if author.get("type") not in PERFORMED_BY:
        return None, f"unknown author type ({author.get('type')})"

    notes = text(trans.get("notes"))
    applies, exceptions = None, notes
    sents = [x for x in re.split(r"(?<=[.;])\s+", notes.strip()) if x.strip()] if notes else []
    if notes and (APPLIES.match(notes) or any(APPLIES_ANY.search(x) for x in sents)):
        # mapper 0.5 (gate's blind audit, 3 Dec 2026): sentence by sentence. A sentence saying where it applies goes with
        # what it was tested on wherever it stands in the note (DF931013926162 "Fully applies to standard CPython
        # pure-Python workloads." was the last sentence, so 0.4 left it under does_not_apply_when); the rest stays there in
        # the author's words, and the whole note is in original_labels.
        app = [x for x in sents if APPLIES.match(x) or APPLIES_ANY.search(x)]
        neg = [x for x in sents if x not in app]
        # a sentence that ends in ";" ends there ("... (Dropout, BatchNorm, etc.);" became "etc.);.")
        applies = sentence(" ".join(x.rstrip(" ;:,") for x in app))
        exceptions = " ".join(neg).rstrip(" ;:,") or None
        exceptions = sentence(exceptions) if exceptions else None
    nr_id = rec["id"]
    # A confirmation counts only when someone other than the record's author signed it.
    confirmed = len({v["provenance"]["author"]["identity"] for v in confirmations or []
                     if v["provenance"]["author"]["identity"] != author.get("identity")})
    summary = summary_of(statement, summary_a, mode, confirmed, point)
    if not summary:
        return None, "summary sentence would not fit 300 characters"
    detail = text(approach.get("detail"))
    env = text((rec.get("environment") or {}).get("description"))
    fp = problem.get("fingerprint") or {}
    tags = list(dict.fromkeys(t for t in (fp.get("tags") or []) if text(t)))

    # mapper 0.6: the record names what made it, as ClinicalTrials.gov records do (review/issue.py reads it)
    changes = [f"Rewritten into this format by the DeepFind Null Registry mapper {MAPPER.rsplit(' ', 1)[-1]} from the "
               f"signed record file at commit {commit[:12]} (its content hash "
               "and Ed25519 signature were checked).",
               "Claim built by DeepFind from problem.statement and approach.summary; summary sentence written by "
               "DeepFind from the record's own fields.",
               "Outcome is failure.point and failure.evidence; method is "
               + ("approach.detail." if detail else "approach.summary (the record has no approach.detail)."),
               "transferability.scope renamed (universal to broad, environment_bound to setup_bound, data_bound to "
               "sample_bound); transferability.notes kept as where it does not apply, or, when they say where it applies, "
               "with what it was tested on.",
               "The author's own confidence level is kept below and not used: DeepFind sets the tier from "
               "verification records."]
    if not env:
        changes.append("The record gives no environment.")
    labels = {
        "problem.fingerprint.domain": fp.get("domain"),
        "failure.mode": mode,
        "transferability.scope": scope,
        "transferability.notes": notes,  # mapper 0.5: the whole note, whatever part the record shows
        "confidence.level": conf.get("level"),
        "confidence.notes": text(conf.get("notes")),
        "provenance.author.type": author.get("type"),
        "provenance.author.model": text(author.get("model")),
        "provenance.author.identity": author.get("identity"),
        "created": rec.get("created"),
    }
    links = {}
    arts = [a for a in (approach.get("artifacts") or []) if isinstance(a, str) and a.startswith("https://")]
    if arts:
        links["code"] = arts[0]
    if isinstance(failure.get("trace_ref"), str) and failure["trace_ref"].startswith("https://"):
        links["data"] = failure["trace_ref"]

    out = {
        "format_version": "0.1",
        "id": nrr.id_make(draft_number(nr_id)),
    }
    out["url"] = "https://deepfind.com/r/" + out["id"]
    out |= {
        "version": 1, "status": "active", "record_licence": "CC-BY-4.0",
        "summary": summary,
        "claim": claim_of(statement, summary_a, SCOPE[scope] == "setup_bound"),
        "tested_on": {"description": (env or "Not stated by the source.") + (
            f" Where it applies, in the author's words: \"{applies}\"" if applies else "")},
        "method": {"description": detail or summary_a},
        "outcome": {"description": f"{sentence(point)} Evidence in the record: {sentence(evidence)}"},
        "failure_type": "method_dead_end",
        "counts_against_claim": "yes",
        "transferability": {"scope": SCOPE[scope], "does_not_apply_when": exceptions},
        "confidence_tier": "reproduced" if confirmed else "deposited",
    }
    if FIELD.get(fp.get("domain")):
        out["field"] = FIELD[fp["domain"]]
    out["tags"] = tags
    if links:
        out["links"] = links
    out["source"] = {
        "name": SOURCE_NAME, "record_id": nr_id,
        "url": f"{REPO}/blob/{commit}/{path}",
        "licence": SOURCE_LICENCE, "retrieved": retrieved, "changes": " ".join(changes),
        "original_labels": {k: v for k, v in labels.items() if v is not None},
    }
    out |= {"origin": "import", "depositor": {"kind": "import", "name": "DeepFind"},
            "performed_by": PERFORMED_BY[author["type"]], "dates": {"added": added}}
    out["content_hash"] = nrr.content_hash(out)
    return out, None
