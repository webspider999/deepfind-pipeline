"""Map one FReD row (one original finding, one replication of it) onto the Negative Result Record format.

FReD, the FORRT Replication Database, is CC BY 4.0. Each row pairs an original study's effect with one
replication of it, and codes the outcome the way the replication's own authors report it
(`reported_success`). This mapper takes in only what those authors call a failure:

  failed  -> counts_against_claim "yes"
  mixed   -> counts_against_claim "yes", failure_degree "partial", failure_degree_by "source"
             (the claim held only in part, in the replication authors' own judgement)

and leaves out, with the reason listed, every row they call successful, "statistically successful but
flawed", "descriptive only" or "uninformative", and every row that cannot be written without guessing
(no description of the effect, no replication sample size, no year).

Nothing is invented (format rule 1): the claim is FReD's own description of the effect; numbers come from
FReD's coded effect sizes and p-values, only when they are plain numbers; the replication authors' words are
quoted only when FReD holds them and they are short. The tier is `published` when the replication appeared in
a journal, `registry` (on file in a curated database) when it is a preprint, a report or a thesis.
"""
from __future__ import annotations

import json
import math
import re
import zlib

from ctgov.nrr_import import nrr

MAPPER = "FORRT mapper 0.1"
SOURCE_NAME = "FORRT Replication Database (FReD)"
SOURCE_LICENCE = "CC-BY-4.0"
FIELD_DEFAULT = None
SUMMARY_MAX = 300
QUOTE_MAX = 300

TAKEN = {"failed", "mixed"}
NOT_TAKEN = {
    "successful": "the replication's authors report it as successful",
    "statistically successful but flawed": "the replication's authors report it as statistically successful (flawed)",
    "descriptive only": "the replication's authors report a descriptive result only, not a test of the finding",
    "uninformative": "the replication's authors report it as uninformative: it could not tell either way",
}
# A replication written up as a preprint, a report or a thesis is not a peer-reviewed paper.
PREPRINT_DOI = ("10.31234/", "10.31219/", "10.31235/", "10.31222/", "10.2139/", "10.5281/", "10.17605/",
                "10.48550/", "10.1101/", "10.21203/", "10.20944/", "10.35542/", "10.32388/")
NOT_A_JOURNAL = re.compile(r"\b(osf|arxiv|psyarxiv|socarxiv|ssrn|zenodo|preprint|research square|repository|"
                           r"thesis|dissertation|university|registries)\b", re.I)
# FReD's outcome quote is the replication authors' own words only when it was taken from their report; some
# cells hold a coder's note ("subjective replication success rating 0.75", "no marked in Replicate column"),
# which must never be presented as the authors' words.
QUOTE_FROM_REPORT = re.compile(r"^(abstract|discussion|general discussion|results|conclusions?|introduction|summary)\b|"
                               r"\bpp?\.\s*\d|\bappendix\b|\btable\s*\d|\bfigure\s*\d|\bsupplement|\bosf report\b", re.I)
NOT_THE_AUTHORS = re.compile(r"cod(ing|er|ed)|data ?file|dataset|github|column|subjective replication success|"
                             r"\bI am\b|rating\s*[\d.]+$", re.I)
B62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def text(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    s = re.sub(r"\s+", " ", str(v)).strip()
    return s or None


def number(v) -> float | None:
    s = text(v)
    if s is None:
        return None
    try:
        x = float(s)
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def first_url(v) -> str | None:
    """FReD sometimes holds several links in one cell; the record keeps the first, and the cell stays in the source."""
    for tok in (text(v) or "").replace(";", " ").replace(",", " ").split():
        if re.match(r"https?://\S+$", tok):
            return tok
    return None


def first_doi(v) -> str | None:
    for tok in (text(v) or "").replace(";", " ").replace(",", " ").split():
        tok = re.sub(r"^https?://(dx\.)?doi\.org/", "", tok, flags=re.I)
        if re.match(r"10\.\d{4,9}/\S+$", tok):
            return tok
    return None


def whole(v) -> int | None:
    x = number(v)
    return int(x) if x is not None and x == int(x) and x > 0 else None


def draft_number(uid: str) -> int:
    """A stable draft running number (DF9...) from FReD's permanent effect ID."""
    m = re.fullmatch(r"fe0*(\d+)", uid)
    if m:
        return 9_100_000_000 + int(m.group(1))
    m = re.fullmatch(r"score_([0-9A-Za-z]{4})(?:_(.+))?", uid)
    if m:
        code = 0
        for ch in m.group(1):
            code = code * 62 + B62.index(ch)
        tail = 0 if m.group(2) in (None, "single-trace") else 1 + zlib.crc32(m.group(2).encode()) % 9
        return 9_150_000_000 + code * 10 + tail
    raise ValueError(f"unknown FReD effect ID: {uid}")


def authors(js, year) -> str | None:
    """'Zhang et al. 2018', 'Lee and Kim 2019' or 'Kim 2020' from FReD's Crossref author list."""
    try:
        people = [a for a in json.loads(js) if a.get("family")]
    except (TypeError, ValueError):
        return None
    if not people:
        return None
    first = people[0]["family"]
    name = first if len(people) == 1 else f"{first} and {people[1]['family']}" if len(people) == 2 else f"{first} et al."
    return f"{name} {year}" if year else name


def published(row) -> bool:
    doi = (first_doi(row.get("doi_r")) or "").lower()
    journal = text(row.get("journal_r"))
    if not journal or doi.startswith(PREPRINT_DOI):
        return False
    return not NOT_A_JOURNAL.search(journal)


def effect(value, kind) -> dict | None:
    x, k = number(value), text(kind)
    if x is None or not k or "test statistic" in k.lower():
        return None
    return {"measure": k, "value": x}


def tags_of(row) -> list[str]:
    out = []
    for t in re.split(r"[;,]", text(row.get("tags")) or ""):
        t = t.strip()
        if t and t.lower() not in {x.lower() for x in out} and len(t) <= 60:
            out.append(t)
    out = [t for t in out if t.lower() != "replication"][:9]
    return out + ["replication"]


# A claim must be a statement that could be true or false (format SPEC). FReD's description of the effect is
# used as it stands when it is a statement ("Awe leads to humility"). Many descriptions only name the effect
# ("Association between X and Y", "effects of X on Y", "Flanker Task"); then the claim says what the
# replication tested, that the original finding holds, names the effect in FReD's words and, for a short name,
# the original paper's title, so a reader knows what it refers to. Nothing is added that FReD does not hold.
PREDICATE = re.compile(
    r"\b(is|are|was|were|be|been|being|has|have|had|do|does|did|can|could|will|would|should|may|might|must|"
    r"leads?|led|increase[sd]?|decrease[sd]?|reduce[sd]?|improve[sd]?|predict(s|ed)?|affect(s|ed)?|cause[sd]?|"
    r"enhance[sd]?|impair(s|ed)?|influence[sd]?|explain(s|ed)?|show(s|ed)?|differ(s|ed)?|correlate[sd]?|"
    r"relate[sd]?|associated|linked|boost(s|ed)?|lower(s|ed)?|raise[sd]?|make[s]?|made|prefer(s|red)?|"
    r"remember(s|ed)?|perceive[sd]?|rate[sd]?|judge[sd]?|choose|chose|chosen|than|exceed(s|ed)?|"
    r"outperform(s|ed)?|compensate[sd]?|complement(s|ed)?|view(s|ed)?|yield(s|ed)?|produce[sd]?|elicit(s|ed)?|"
    r"facilitate[sd]?|promote[sd]?|undermine[sd]?|hurt(s)?|help(s|ed)?|benefit(s|ed)?|depend(s|ed)?)\b", re.I)
SHORT_NAME = 6


def claim_of(desc: str, title_o: str | None) -> tuple[str, str]:
    """(claim, where it came from)."""
    d = desc.strip().rstrip(".")
    if len(d.split()) >= 3 and PREDICATE.search(d):
        return d[0].upper() + d[1:] + ".", "FReD's description of the effect"
    c = f"The original finding holds: {d}"      # FReD's words as they are, capitals included
    if len(d.split()) < SHORT_NAME and title_o:
        return c + f" (in the original paper \"{title_o.strip().rstrip('.')}\").", "FReD's name for the effect and the original paper's title"
    return c + ".", "FReD's name for the effect"


def summary_of(desc, orig, rep, n, mixed, is_pub, tags) -> str | None:
    """One sentence: what was tested, on what, what happened, how sure. FReD's descriptions are sometimes a
    clause ("x leads to y") and sometimes a name ("the anchoring effect"), so the sentence works for both."""
    held = "held only in part (a mixed result)" if mixed else "did not hold"
    how = "published replication" if is_pub else "replication report listed in FReD"
    d = desc.rstrip(". ")
    d = d[0].upper() + d[1:]
    by = f" by {rep}" if rep else ""
    of = f" ({orig})" if orig else ""
    nn = f"{n:,} in the critical test; " if n else ""
    topic = ", ".join(t for t in tags[:3] if t != "replication")
    tries = [
        f"{d}{of}: this finding {held} in a replication{by}, as the replication's authors report ({nn}{how}).",
        f"{d}{of}: this finding {held} in a replication{by}, as the replication's authors report ({how}).",
        f"{d}: this finding {held} in a replication, as the replication's authors report ({how}).",
    ]
    if topic:
        tries += [f"A finding on {topic}{of} {held} in a replication{by}, as the replication's authors report ({nn}{how}).",
                  f"A finding on {topic} {held} in a replication, as the replication's authors report ({how})."]
    for s in tries:
        if len(s) <= SUMMARY_MAX:
            return s
    return None


def map_row(row: dict, *, retrieved: str, added: str, release: dict) -> tuple[dict | None, str | None]:
    """Return (record, None) or (None, reason it was left out)."""
    uid = text(row.get("effect_uid"))
    if not uid:
        return None, "no FReD effect ID"
    outcome = (text(row.get("reported_success")) or "").lower()
    if outcome not in TAKEN:
        return None, NOT_TAKEN.get(outcome, f"outcome not coded ({outcome or 'empty'})")
    desc = text(row.get("description"))
    desc = desc.strip(' "\u201c\u201d') if desc else desc
    if not desc:
        return None, "FReD gives no description of the effect, so the claim would have to be guessed"
    n = whole(row.get("n_r"))
    year_r, year_o = whole(row.get("year_r")), whole(row.get("year_o"))
    if not year_r:
        return None, "no year for the replication"
    mixed = outcome == "mixed"
    is_pub = published(row)
    orig = authors(row.get("author_o"), year_o)
    rep = authors(row.get("author_r"), year_r)
    tags = tags_of(row)
    claim, claim_from = claim_of(desc, text(row.get("title_o")))
    summary = summary_of(desc, orig, rep, n, mixed, is_pub, tags)
    if not summary:
        return None, "summary sentence would not fit 300 characters"

    doi_o, doi_r, url_r = first_doi(row.get("doi_o")), first_doi(row.get("doi_r")), first_url(row.get("url_r"))
    links = {}
    if doi_o:
        links["tested_work"] = "https://doi.org/" + doi_o
    if doi_r:
        links["report"] = "https://doi.org/" + doi_r
    elif url_r:
        links["report"] = url_r
    prereg = first_url(row.get("prereg_r"))
    if prereg:
        links["registration"] = prereg

    study_o, study_r = text(row.get("study_o")), text(row.get("study_r"))
    ref_o, ref_r = text(row.get("ref_o")), text(row.get("ref_r"))
    overlap = number(row.get("author_overlap_pct"))
    bits = [f"Replication{' (study ' + study_r + ')' if study_r else ''} of the original finding"
            f"{' (study ' + study_o + ')' if study_o else ''}."]
    if ref_o:
        bits.append(f"Original: {ref_o}")
    if ref_r:
        bits.append(f"Replication: {ref_r}")
    n_o = whole(row.get("n_o"))
    if n_o:
        bits.append(f"Original sample in the critical test: {n_o:,}.")
    if overlap is not None:
        bits.append("No author of the replication is an author of the original." if overlap == 0 else
                    f"{overlap:.0f}% of the replication's authors are also authors of the original.")
    method = {"description": " ".join(bits), "design": "replication"}
    if prereg:
        method["preregistered"] = True

    said = "mixed" if mixed else "failed"
    out = [f"The replication's authors report the outcome as {said}."]
    quote, qsrc = text(row.get("reported_success_quote")), text(row.get("reported_success_quote_source")) or ""
    if (quote and len(quote) <= QUOTE_MAX and QUOTE_FROM_REPORT.search(qsrc)
            and not NOT_THE_AUTHORS.search(qsrc) and not NOT_THE_AUTHORS.search(quote)):
        out.append(f"In their words ({qsrc}): \"{quote.strip(chr(34))}\"")
    o = {"description": " ".join(out)}
    e_r = effect(row.get("es_value_r"), row.get("es_type_r"))
    e_o = effect(row.get("es_value_o"), row.get("es_type_o"))
    if e_r:
        o["effect"] = e_r
    if e_o:
        o["original_effect"] = e_o
    p = number(row.get("pval_value_r"))
    if p is not None and 0 <= p <= 1 and (text(row.get("pval_type_r")) or "").lower().startswith("e"):
        o["p_value"] = p

    tested_on = {"description": f"The replication's sample{' (' + rep + ')' if rep else ''}"}
    if n:
        tested_on["sample_size"] = n
        tested_on["sample_unit"] = "in the replication's critical test"

    labels = {"effect_uid": uid, "reported_success": text(row.get("reported_success"))}
    for k in ("fred_id", "discipline", "es_type_r", "es_value_r", "pval_value_r", "pval_type_r", "journal_r",
              "author_overlap_pct", "reported_success_quote_source"):
        v = text(row.get(k))
        if v is not None:
            labels[k] = v
    changes = (f"Rewritten into this format by the {MAPPER}: claim from {claim_from}; "
               "summary sentence written by DeepFind; tier set by DeepFind (published when the replication appeared "
               "in a journal, registry otherwise)"
               + ("; the replication authors' outcome statement quoted as FReD records it" if len(out) > 1 else "")
               + (f". FReD release {release.get('version')} ({release.get('doi')})." if release.get("version") else "."))

    rid = nrr.id_make(draft_number(uid))
    rec = {
        "format_version": "0.1", "id": rid, "url": nrr.URL_PREFIX + rid, "version": 1, "status": "active",
        "record_licence": "CC-BY-4.0", "summary": summary, "claim": claim, "tested_on": tested_on,
        "method": method, "outcome": o, "failure_type": "failed_replication",
    }
    if mixed:
        rec["failure_degree"], rec["failure_degree_by"] = "partial", "source"
    rec |= {
        "counts_against_claim": "yes",
        "transferability": {"scope": "unknown", "does_not_apply_when": None},
        "confidence_tier": "published" if is_pub else "registry",
    }
    disc = text(row.get("discipline"))
    if disc:
        rec["field"] = disc
    rec["tags"] = tags
    if links:
        rec["links"] = links
    rec["source"] = {
        "name": SOURCE_NAME, "record_id": uid,
        "url": release.get("url") or "https://doi.org/10.5281/zenodo.24461606",
        "licence": SOURCE_LICENCE, "retrieved": retrieved, "changes": changes, "original_labels": labels,
    }
    rec |= {"origin": "import", "depositor": {"kind": "import", "name": "DeepFind"}, "performed_by": "humans",
            "dates": {"added": added, "result": str(year_r)}}
    rec["content_hash"] = nrr.content_hash(rec)
    return rec, None


# ---------------------------------------------------------------- FLoRA (FORRT Library of Reproduction and Replication Attempts)
# FLoRA pairs an original paper with one replication or reproduction report (one row per pair of references). It holds
# no description of the effect, no sample size and no numbers: those are in FReD, for the pairs FReD covers. So:
#  - a pair FReD already holds (same DOIs, or the same titles) is left to FReD, which states each effect;
#  - for any other pair the claim is the original paper's central finding, named by its title;
#  - replications: failed and mixed as for FReD; reproductions: robustness challenges count against the claim (degree
#    "unstable", judged by the source); computational issues alone leave it unclear; computational issues with robust
#    conclusions do not count; a reproduction that could not be run (technical failure) is left out.
FLORA_NAME = "FORRT Library of Reproduction and Replication Attempts (FLoRA)"
FLORA_PREFIX = {"FLORA": 9_200_000_000, "VAL": 9_210_000_000, "REPL": 9_220_000_000, "REPRO": 9_230_000_000,
                "FRED": 9_240_000_000, "MAN": 9_250_000_000}


def flora_number(fid: str) -> int:
    m = re.fullmatch(r"([A-Z]+)-0*(\d+)", fid)
    if not m or m.group(1) not in FLORA_PREFIX or int(m.group(2)) >= 10_000_000:
        raise ValueError(f"unknown FLoRA ID: {fid}")
    return FLORA_PREFIX[m.group(1)] + int(m.group(2))


def norm_doi(v) -> str | None:
    d = first_doi(v)
    return d.lower() if d else None


def norm_title(v) -> str | None:
    t = re.sub(r"[^a-z0-9]+", " ", (text(v) or "").lower()).strip()
    return t if t and t != "na" else None


def fred_keys(row) -> set:
    keys = set()
    do, dr = norm_doi(row.get("doi_o")), norm_doi(row.get("doi_r"))
    if do and dr:
        keys.add(("doi", do, dr))
    to, tr = norm_title(row.get("title_o")), norm_title(row.get("title_r"))
    if to and tr:
        keys.add(("title", to, tr))
    return keys


def apa_authors(ref, year) -> str | None:
    """'Zhang et al. 2018' from an APA reference: the authors are what comes before '(year)'."""
    ref = text(ref)
    if not ref:
        return None
    head = ref.split(" (")[0]
    parts = [x for x in re.split(r"\.,\s*(?:&\s*)?|\s*&\s*|\.\.\.\s*", head) if "," in x]
    names = [x.split(",")[0].strip() for x in parts if x.split(",")[0].strip()]
    if not names:
        return None
    name = names[0] if len(names) == 1 else f"{names[0]} and {names[1]}" if len(names) == 2 else f"{names[0]} et al."
    return f"{name} {year}" if year else name


def quoted(quote, src) -> str | None:
    q, s = text(quote), text(src) or ""
    if (q and len(q) <= QUOTE_MAX and QUOTE_FROM_REPORT.search(s) and not NOT_THE_AUTHORS.search(s)
            and not NOT_THE_AUTHORS.search(q)):
        return f"In their words ({s}): \"{q.strip(chr(34))}\""
    return None


def is_published_doi(doi) -> bool:
    return bool(doi) and not doi.lower().startswith(PREPRINT_DOI)


def map_flora_row(row: dict, *, retrieved: str, added: str, release: dict, fred_pairs: set) -> tuple[dict | None, str | None]:
    fid = text(row.get("id"))
    if not fid:
        return None, "no FLoRA ID"
    if fred_keys(row) & fred_pairs:
        return None, "already in FReD, which states each effect: the FReD records stand for this pair"
    kind = (text(row.get("type")) or "").lower()
    year_o, year_r = whole(row.get("year_o")), whole(row.get("year_r"))
    title = text(row.get("title_o"))
    if not title:
        return None, "no title for the original study, so the claim would have to be guessed"
    if not year_r:
        return None, "no year for the report"
    orig, rep = apa_authors(row.get("apa_ref_o"), year_o), apa_authors(row.get("apa_ref_r"), year_r)
    doi_o, doi_r = first_doi(row.get("doi_o")), first_doi(row.get("doi_r"))
    url_o, url_r = first_url(row.get("url_o")), first_url(row.get("url_r"))
    is_pub = is_published_doi(doi_r)
    how = ("published " if is_pub else "") + kind + (" report listed in FLoRA" if not is_pub else "")
    degree, out = None, []
    if kind == "replication":
        outcome = (text(row.get("outcome")) or "").lower()
        if outcome not in TAKEN:
            return None, NOT_TAKEN.get(outcome, f"outcome not coded ({outcome or 'empty'})")
        mixed = outcome == "mixed"
        failure, counts = "failed_replication", "yes"
        degree = "partial" if mixed else None
        what = "held only in part (a mixed result)" if mixed else "did not hold"
        tries = [f"\"{title.rstrip('.')}\"{' (' + orig + ')' if orig else ''}: its central finding {what} in a replication"
                 f"{' by ' + rep if rep else ''}, as the replication's authors report ({how}).",
                 f"\"{title.rstrip('.')}\": its central finding {what} in a replication, as the replication's authors report ({how}).",
                 f"A study{' by ' + orig if orig else ''}: its central finding {what} in a replication{' by ' + rep if rep else ''}, "
                 f"as the replication's authors report ({how}; the title is in the claim)."]
        out.append(f"The replication's authors report the outcome as {outcome}.")
        q = quoted(row.get("outcome_quote"), row.get("outcome_quote_source"))
        if q:
            out.append(q)
    elif kind == "reproduction":
        comp = (text(row.get("outcome_computation")) or "").lower()
        rob = (text(row.get("outcome_robustness")) or "").lower()
        failure = "failed_reproduction"
        if rob == "robustness challenges":
            counts, degree = "yes", "unstable"
            what = "its conclusions did not hold up under robustness checks"
        elif comp == "computational issues":
            counts = "no" if rob == "robust" else "unclear"
            what = ("re-running the original data or code did not give the reported results, though the conclusions held up"
                    if rob == "robust" else "re-running the original data or code did not give the reported results")
        elif comp == "technical failure":
            return None, "the reproduction could not be run (technical failure): it says nothing about the claim or the results"
        else:
            return None, f"the reproduction's authors report no failure (computation: {comp or 'not coded'}; robustness: {rob or 'not coded'})"
        tries = [f"\"{title.rstrip('.')}\"{' (' + orig + ')' if orig else ''}: {what}, in a reproduction"
                 f"{' by ' + rep if rep else ''}, as its authors report ({how}).",
                 f"\"{title.rstrip('.')}\": {what}, in a reproduction, as its authors report ({how}).",
                 f"A study{' by ' + orig if orig else ''}: {what}, in a reproduction{' by ' + rep if rep else ''}, "
                 f"as its authors report ({how}; the title is in the claim)."]
        out.append(f"Computational reproducibility, as the reproduction's authors report it: {comp or 'not coded'}. "
                   f"Robustness: {rob or 'not coded'}.")
        for qv, qs in (("outcome_computational_quote", "out_quote_computational_source"), ("outcome_robustness_quote", "out_quote_robust_source")):
            q = quoted(row.get(qv), row.get(qs))
            if q:
                out.append(q)
    else:
        return None, f"unknown attempt type ({kind or 'empty'})"
    summary = next((s for s in tries if len(s) <= SUMMARY_MAX), None)
    if not summary:
        return None, "summary sentence would not fit 300 characters"

    links = {}
    if doi_o or url_o:
        links["tested_work"] = "https://doi.org/" + doi_o if doi_o else url_o
    if doi_r or url_r:
        links["report"] = "https://doi.org/" + doi_r if doi_r else url_r
    ref_o, ref_r = text(row.get("apa_ref_o")), text(row.get("apa_ref_r"))
    overlap = number(row.get("author_overlap_pct"))
    bits = [("Replication" if kind == "replication" else "Reproduction (the original data, analysed again)") + " of the original study."]
    if ref_o:
        bits.append(f"Original: {ref_o}")
    if ref_r:
        bits.append(f"{kind.capitalize()}: {ref_r}")
    if overlap is not None:
        bits.append("No author of the report is an author of the original." if overlap == 0 else
                    f"{overlap:.0f}% of the report's authors are also authors of the original.")
    labels = {"id": fid, "type": kind}
    for k in ("outcome", "outcome_computation", "outcome_robustness", "source", "author_overlap_pct",
              "outcome_quote_source", "out_quote_computational_source", "out_quote_robust_source"):
        v = text(row.get(k))
        if v is not None and v != "NA":
            labels[k] = v
    claim = f"The central finding of the original study holds (\"{title.rstrip('.')}\"{', ' + orig if orig else ''})."
    rid = nrr.id_make(flora_number(fid))
    rec = {
        "format_version": "0.1", "id": rid, "url": nrr.URL_PREFIX + rid, "version": 1, "status": "active",
        "record_licence": "CC-BY-4.0", "summary": summary, "claim": claim,
        "tested_on": {"description": "The replication's own sample (the report gives its size)" if kind == "replication"
                      else "The original study's data, analysed again"},
        "method": {"description": " ".join(bits), "design": kind},
        "outcome": {"description": " ".join(out)}, "failure_type": failure,
    }
    if degree:
        rec["failure_degree"], rec["failure_degree_by"] = degree, "source"
    rec |= {"counts_against_claim": counts, "transferability": {"scope": "unknown", "does_not_apply_when": None},
            "confidence_tier": "published" if is_pub else "registry", "tags": [kind]}
    if links:
        rec["links"] = links
    rec["source"] = {
        "name": FLORA_NAME, "record_id": fid, "url": release.get("url") or "https://doi.org/10.5281/zenodo.24477135",
        "licence": SOURCE_LICENCE, "retrieved": retrieved,
        "changes": (f"Rewritten into this format by the {MAPPER}: claim from the original paper's title (FLoRA holds no "
                    "description of the effect); summary sentence written by DeepFind; tier set by DeepFind (published when "
                    "the report has a DOI that is not a preprint's, registry otherwise)"
                    + ("; the authors' words quoted as FLoRA records them" if len(out) > 1 else "")
                    + (f". FLoRA release {release.get('version')} ({release.get('doi')})." if release.get("version") else ".")),
        "original_labels": labels,
    }
    rec |= {"origin": "import", "depositor": {"kind": "import", "name": "DeepFind"}, "performed_by": "humans",
            "dates": {"added": added, "result": str(year_r)}}
    rec["content_hash"] = nrr.content_hash(rec)
    return rec, None
