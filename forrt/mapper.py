"""Map one FReD row (one original finding, one replication of it) onto the Negative Result Record format.

FReD, the FORRT Replication Database, is CC BY 4.0. Each row pairs an original study's effect with one
replication of it, and codes the outcome the way the replication's own authors report it
(`reported_success`). This mapper takes in only what those authors call a failure:

  failed  -> counts_against_claim "yes"
  mixed   -> counts_against_claim "unclear", failure_degree "partial", failure_degree_by "source" (0.6: "held in part" is not
             "did not hold"; FLORA-000018 replicated four of five findings and counted against its claim); the sentence
             says the replication report had a mixed result, as FReD or FLoRA codes it (0.6.1), and a mixed code whose own
             figures replicate the effect is held for a person, with every other effect of that attempt (0.6.2)
  0.8        (Day 15, the open lessons of loop run 1) a FLoRA first line leads with the replication's own words, its title whole
             or left to the claim, never cut; a FLoRA failure with none of the replication's words is held; words FLoRA gives for
             three or more original papers, and a project's coder notes, are not this study's words; FLoRA's "robustness
             challenges" counts as unclear and says what FLoRA's category says; a FReD label is named as FReD's label in the
             first line, and a label with none of the original paper's words is held; a FReD finding too long for the first line
             keeps who did the work with a shorter tail before it is cut; FReD rows a reader found misdescribed are held
  0.8.1      (Day 15 reader audit, A-128 to A-130) a failed effect whose original was not significant is held; a mixed effect whose
             own figures replicated in direction is held; the original paper's words are quoted in a claim only as they stand and
             only when they state one effect, else a failed label is held; a reproduction's "computational issues" is named as
             FLoRA's category, and a coder's summary as FLoRA's; a conceptual or partial replication, or one of one experiment,
             says so; a mixed result is quoted whole or not at all; a quote FReD gives for three or more findings says so
  0.7        the code is named as FReD's or FLoRA's, never as the authors' report; the authors' words are quoted (the first of
             several, cut at a word past 300 characters); a FLoRA summary gives the replication's own words; a FLoRA title
             keeps its subtitle; a FReD label claim carries the original paper's words; a failed code with a significant
             replication effect in an incomparable measure, or a mixed code whose authors say the finding was confirmed, is
             held for a person; "p <" figures are said

and leaves out, with the reason listed, every row they call successful, "statistically successful but
flawed", "descriptive only" or "uninformative", and every row that cannot be written without guessing
(no description of the effect, no replication sample size, no year).

Nothing is invented (format rule 1): the claim is FReD's own description of the effect; numbers come from
FReD's coded effect sizes and p-values, only when they are plain numbers; the replication authors' words are
quoted only when FReD holds them and they are short. The tier is `published` when the replication appeared in
a journal, `registry` (on file in a curated database) when it is a preprint, a report or a thesis.
"""
from __future__ import annotations

import collections
import json
import math
import re
import zlib

from ctgov.nrr_import import nrr

MAPPER = "DeepFind FORRT mapper 0.8.2"   # 0.8.2 (20 Dec 2026, L-forrt-issue-1): the name issue.py reads, "DeepFind … mapper N"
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
QUOTE_FROM_REPORT = re.compile(r"^(abstract|discussion|general discussion|results|conclusions?|introduction|(executive )?summary)\b|"
                               r"\bpp?\.\s*\d|\bappendix\b|\btable\s*\d|\bfigure\s*\d|\bsupplement|\bosf report\b", re.I)
NOT_THE_AUTHORS = re.compile(r"cod(ing|er|ed)|data ?file|dataset|github|column|subjective replication success|"
                             r"\bI am\b|rating\s*[\d.]+$|"
                             # FORRT mapper 0.8 (Day 15 sweep): a project's binary indicator written as a note, not anyone's words
                             # ("Replicated = No: the project's binary indicator ...", "Rep. s1 = Yes: ...", "... under both
                             # the RP:P and Revised Protocols", "Replication significant and compatible with original effect size")
                             r"\bReplicated = |\bRep\. s\d|\bbinary (success )?indicator\b|\bRP:P\b|"
                             r"^Replication (not )?significant\b.{0,40}\b(in)?compatible\b", re.I)
# FORRT mapper 0.8 (Day 15 move read): where FLoRA says the words are from the report itself (abstract, OSF report, executive
# summary), "dataset", "coding" and "encoding" are the authors' own words (FLORA-002685 "in our replication dataset", VAL-000386
# "materials, coding, and analyses", REPL-001679 "incidental encoding protocol"); only a note's own marks keep them out
NOTE_MARKS = re.compile(r"subjective replication success|\bI am\b|rating\s*[\d.]+$|\bReplicated = |\bRep\. s\d|"
                        r"\bbinary (success )?indicator\b|\bRP:P\b|^Replication (not )?significant\b.{0,40}\b(in)?compatible\b|"
                        r"^Coded as\b|\bcolumn\b|"
                        # Murphy et al. 2025's coding of each study, quoted by FLoRA for 24 rows
                        r"^Replication (non-?significant|significant)\b|^Neither significant nor\b", re.I)
# a coder's comment FLoRA appends to the authors' words: "[in very different context, so not coded as replication failure]"
CODER_BRACKET = re.compile(r"\s*\[[^\[\]]*\bcod(ed|ing|er)\b[^\[\]]*\]", re.I)


def a_note(words: str, src: str | None = None) -> bool:
    """Whether words FReD or FLoRA quote are a coder's note rather than the authors' words (FORRT mapper 0.8)."""
    return bool((NOTE_MARKS if src and QUOTE_FROM_REPORT.search(src) else NOT_THE_AUTHORS).search(words))


B62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"

# ----- mapper 0.4 (Day 7 review of 100 mapped records and of all 2,222 FORRT records, 1 Dec 2026) -----
# A manipulation check tests whether the replication's set-up took, not the finding (fe02429, fe02244, fe02245, fe00806).
MANIPULATION_CHECK = re.compile(r"\bmanipulation checks?\b", re.I)
# A description that is only a project code says nothing a claim could be built from (fe05484 "SCORE component 944y;
# individual completed report; direct").
CODE_ONLY = re.compile(r"^\s*SCORE component\b", re.I)
# One site of a multi-site replication ("… - In House (IH) - Lab 10", Many Labs 4): part of one attempt, never a record
# of its own beside the pooled result.
SITE_SUFFIX = re.compile(r"\s*[-–—,;(]\s*(lab|site|location|team|university|sample)\s*#?\s*[\w.]+\)?\s*$", re.I)
# A bracket at the end of a description that names one effect of the finding ("… (interaction with fairness)").
TRAILING_BRACKET = re.compile(r"\s*\((?:[^()]|\([^()]*\))*\)\s*$")
# A claim that is itself a finding of no effect ("There was no effect of valence on reading times"): "this finding did not
# hold" would read as a double negative; the sentence says it was a finding of no effect.
NULL_CLAIM = re.compile(
    r"^(the original finding \w+ \"?)?(there (was|were|is|are) no\b|no (significant |reliable |clear )?(difference|effect|interaction|relationship|association|correlation)s?\b)"
    r"|\b(did|does|do) not (have a (significant|reliable)|significantly|independently|influence|affect|differ|predict|achie\w+ (a )?significant)"
    r"|\b(resulted in|showed|creates?|created|produced?) (a |an )?(non-?significant|no)\b|\bnot (significantly|independently) (\w+ )?(affect|influence|differ|predict)", re.I)
# The authors' own words say the replication's effect went the other way (FLoRA VAL-000385: "biases were consistently in
# the opposite direction"): failure_degree "contradicted", judged by the source (format answer 1).
OPPOSITE = re.compile(r"\b(in the )?opposite direction\b|\breversed? (direction|effect|pattern|sign)\b|\bthe reverse (effect|pattern)\b", re.I)
# ... unless the same words say the result was a null one ("a nonsignificant effect in the opposite direction", fe01067;
# "slightly in the opposite direction and not distinguishable from zero", fe00100; an interval that spans zero, fe05356):
# that is no effect, not a contradiction.
NULL_SIGNAL = re.compile(
    r"\bnon-?significant\b|\bnot (statistically )?significant\b|\bnot distinguishable from zero\b|\bindistinguishable from zero\b"
    r"|\b(close|near) to zero\b|\bno (systematic |significant |main |reliable |clear )?effects?\b"
    r"|\bCI\s*=?\s*\[\s*[−-]\s*\d[\d.]*\s*,\s*\d", re.I)


def says_opposite(quote: str | None) -> bool:
    """The authors' words say the effect went the other way, and do not say the result was a null one."""
    q = quote or ""
    return bool(OPPOSITE.search(q)) and not NULL_SIGNAL.search(q)
# "This study predicts that X", "H6: X": the original's hypothesis; "this study" would read as the replication.
HYPOTHESIS_LEAD = re.compile(r"^(this (study|paper|experiment) (predicts|predicted|hypothesi[sz]es|hypothesi[sz]ed|proposes|proposed|tests|tested) (that )?"
                             r"|(we|the authors) (predict|predicted|hypothesi[sz]e|hypothesi[sz]ed|expect|expected) (that )?|it (is|was) (predicted|hypothesi[sz]ed|expected) that "
                             r"|h\d+[a-z]?\s*[:.)]\s*)", re.I)
# What a report is, from its reference (mapper 0.4): these are not peer-reviewed papers, whatever their DOI.
NOT_PEER_REVIEWED_REF = re.compile(
    # where a reference says what kind of work it is, not words in its title ("… of Invariance Thesis", "… in Undergraduate
    # Psychology Programs" are journal articles): a bracket or parenthesis naming a thesis, a university or an unpublished
    # manuscript, "Unpublished." after the title, a working or discussion paper series, a student research journal
    r"\[[^\]]*\b(thesis|dissertation|university|college|institute|unpublished|preprint)\b[^\]]*\]"
    r"|\(\s*(doctoral|master'?s|phd|ph\.d\.|honou?rs|bachelor'?s|senior|undergraduate)\s+(thesis|dissertation)\b"
    r"|\.\s+unpublished( manuscript)?\.(\s|$)|\bunpublished (manuscript|thesis|dissertation|report)\b"
    r"|\b(working|discussion) papers?( series)?\b[^.]{0,20}\bno\.|\b(working|discussion) paper series\b"
    r"|\bundergraduate (research )?journal\b|\bmcnair\b|\bposter (presented|session)\b|\btheses by\b", re.I)
# OpenAlex's own word for a peer-reviewed paper, and the venues they appear in.
PEER_REVIEWED_TYPES = {"article", "review", "letter", "conference-paper", "data-paper"}
PEER_REVIEWED_VENUES = {"journal", "conference", "book series", "ebook platform"}
JOURNAL_IN_REF = re.compile(r"\b(journal|review|proceedings|transactions|letters|annals|quarterly)\b", re.I)


def report_kinds(openalex: dict | None) -> dict:
    """OpenAlex's type for every work it returned, by OpenAlex ID and by DOI: {key: (type, venue type, venue name)}."""
    out = {}
    for w in (openalex or {}).get("works", {}).values():
        if not w.get("type"):
            continue
        v = (w.get("type"), w.get("source_type"), w.get("source_name"))
        if w.get("id"):
            out[("openalex", w["id"])] = v
        if w.get("doi"):
            out[("doi", w["doi"].lower())] = v
    return out


def peer_reviewed(doi: str | None, oa_id: str | None, ref: str | None, kinds: dict | None) -> tuple[bool, str]:
    """(whether the report is a peer-reviewed paper, how DeepFind told). Format answer 3: `published` only for a journal
    article or peer-reviewed conference proceedings; a thesis, preprint, working paper, report or unpublished manuscript
    is `registry` whatever its DOI."""
    if ref and NOT_PEER_REVIEWED_REF.search(ref):
        return False, "the report's reference names it a thesis, working paper, poster or unpublished work"
    if doi and doi.lower().startswith(PREPRINT_DOI):
        return False, "the report's DOI is a preprint server's"
    k = None
    if kinds:
        k = kinds.get(("openalex", oa_id or "")) or kinds.get(("doi", (doi or "").lower()))
    if k:
        typ, venue, name = k
        said = f"OpenAlex gives the report as {typ or 'unknown'}" + (f" in a {venue}" if venue else "")
        if typ in PEER_REVIEWED_TYPES and venue == "repository":
            # a journal OpenAlex files as a repository (Journal of Comments and Replications in Economics, at ZBW): the
            # reference decides
            ok = bool(JOURNAL_IN_REF.search((name or "") + " " + (ref or "")))
            return ok, said + (", and the reference names a journal" if ok else "")
        return typ in PEER_REVIEWED_TYPES and (venue in PEER_REVIEWED_VENUES or venue is None), said
    return bool(doi), "the report has a DOI that is not a preprint's (OpenAlex gave no type)" if doi else "the report has no DOI"


# Mapper 0.5: UTF-8 read as Windows-1252 in the source ("testâ€“retest", FLoRA-001122): each such run is decoded back.
MOJIBAKE = re.compile(r"[\u00c2-\u00f4][\u0080-\u00bf\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc\u2013\u2014"
                      r"\u2018-\u201e\u2020-\u2022\u2026\u2030\u2039\u203a\u20ac\u2122]{1,3}")
# A name with a character no name has, left by a broken encoding upstream ("ÿepni", FLoRA-000206, as Crossref also has it):
# the summary does not repeat it.
BROKEN_NAME = re.compile(r"\ufffd|^\u00ff|\u00c3[\u0080-\u00bf]|\u00e2\u20ac|[{}]")   # 0.8: fe01115 "Thinking}"


def repair(s: str) -> str:
    def fix(m):
        try:
            return m.group(0).encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return m.group(0)
    return MOJIBAKE.sub(fix, s)


def text(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    s = repair(re.sub(r"\s+", " ", str(v)).strip())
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
    if not people or any(BROKEN_NAME.search(p["family"]) for p in people[:2]):
        return None
    first = people[0]["family"]
    name = first if len(people) == 1 else f"{first} and {people[1]['family']}" if len(people) == 2 else f"{first} et al."
    return f"{name} {year}" if year else name


def published(row, kinds: dict | None = None) -> bool:
    """FReD: the venue it names is a journal (not a repository, preprint server or thesis), and, mapper 0.4, OpenAlex
    does not give the report as a preprint, thesis, report or the like."""
    doi = (first_doi(row.get("doi_r")) or "").lower()
    journal = text(row.get("journal_r"))
    if not journal or doi.startswith(PREPRINT_DOI) or NOT_A_JOURNAL.search(journal):
        return False
    if NOT_PEER_REVIEWED_REF.search(text(row.get("ref_r")) or ""):
        return False
    k = (kinds or {}).get(("doi", doi)) if doi else None
    if k and (k[0] not in PEER_REVIEWED_TYPES or (k[1] and k[1] not in PEER_REVIEWED_VENUES | {"repository"})):
        return False                     # a journal OpenAlex files as a repository keeps FReD's named journal
    return True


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
# "The effect of X on perceived Y", "effects of presentation rate on … recalled": a description that starts by naming an
# effect is a name unless a finite verb follows outside brackets and relative clauses ("The impact of God salience on AI
# acceptance is mediated by …" is a statement). Mapper 0.2 read 23 such names as statements because of "perceived",
# "rate" or "were" inside them.
NOMINAL = re.compile(r"^(the |a |an )?(main |interaction |simple |overall |significant )?(effects?|impact|influence|role|"
                     r"association|relationship|relation|correlation|differences?|interaction)\b( of| between| on| in)\b", re.I)
FINITE = re.compile(r"(?<!that )(?<!which )(?<!who )\b(is|are|was|were|depends|differs?|differed|varies|varied|holds|remains|"
                    r"predicts|predicted|increases|decreases|reduces|affects|emerges|exists)\b", re.I)


def claim_of(desc: str, title_o: str | None) -> tuple[str, str]:
    """(claim, where it came from)."""
    d = balanced(desc.strip().rstrip("."))
    lead = HYPOTHESIS_LEAD.match(d)
    if lead and len(d) > lead.end() + 10:       # mapper 0.4: "This study predicts that X" -> X (the original's hypothesis)
        d = d[lead.end():].strip()
    statement = len(d.split()) >= 3 and bool(PREDICATE.search(d))
    if re.match(r"(?i)this (study|paper|experiment|research) (explored|examined|investigated|looked at|studied|assessed|addressed)\b", d):
        statement = False                         # mapper 0.4: what a paper did is not a claim (fe05136)
    if NOMINAL.match(d):
        statement = bool(FINITE.search(re.sub(r"\([^()]*\)|\[[^\[\]]*\]", " ", d)))
    if statement:
        return d[0].upper() + d[1:] + ".", "FReD's description of the effect" + (
            f" without its opening \"{lead.group(0).strip()}\"" if lead and len(desc.strip()) > lead.end() + 10 else "")
    # Mapper 0.4 (Day 7 review): "The original finding holds: Stroop Task" read as if the label were the finding. The
    # claim now says it is FReD's label for the finding, in quotation marks, with the original paper's title when short.
    c = f"The original finding FReD labels \"{d}\" holds"      # FReD's words as they are, capitals included
    if len(d.split()) < SHORT_NAME and title_o:
        return c + f" (original paper: \"{title_o.strip().rstrip('.')}\").", "FReD's label for the effect and the original paper's title"
    return c + ".", "FReD's label for the effect"


# Some of FReD's descriptions describe the replication, not the original finding: "The replication tested whether money
# priming increases system justification. It did not replicate: d = -0.02 …", "Replicated the effect of clipboard weight
# on perceived importance. No significant differences were observed". As a claim that read as a result (one said "It
# found a small but statistically significant effect" on a record that says the finding held only in part). The claim is
# the part that names what was tested, in FReD's words; the whole description goes to the outcome as FReD's.
ABOUT_REPLICATION = re.compile(r"^(the )?replication (tested|tests|examined|failed|found|showed|confirm)|^replicated\b|"
                               r"\bit did not replicate\b|\breplication (confirms|confirmed|failed to|found|showed)\b|"
                               r"\bit found a\b", re.I)
TESTED_PART = [                                     # (pattern, whether the words are a clause: "whether X", "that X")
    (re.compile(r"^the replication tested whether (?P<s>.+?)(?=\.\s|\.?$)", re.I), True),
    (re.compile(r"^replicated the original study testing (?:if|whether) (?P<s>.+?)(?=\.\s|\.?$)", re.I), True),
    (re.compile(r"^original study proposed that (?P<s>.+?)(?=;|\.\s|\.?$)", re.I), True),
    (re.compile(r"^the replication tested (?P<s>the .+?)(?=,\s*showing\b|\.\s|\.?$)", re.I), False),
    (re.compile(r"^replicated (?P<s>the .+?)(?=\.\s|\.?$)", re.I), False),
]


def tested_part(desc: str) -> tuple[str, bool] | None:
    """For a description of the replication, the words that name what it tested and whether they are a clause."""
    for p, clause in TESTED_PART:
        m = p.match(desc.strip())
        if m:
            return m.group("s").strip(), clause
    return None


SMALL = {"and", "or", "of", "the", "in", "on", "for", "to", "a", "an", "with", "at", "by"}


def field_name(v) -> str | None:
    """FReD's discipline as a field name, one spelling per field: 'Cognitive psychology' and 'Cognitive Psychology'
    are one field. Only the case of first letters changes; the source's own spelling stays in its codes."""
    s = text(v)
    if not s or s.upper() == "NA":
        return None
    out = []
    for i, w in enumerate(re.split(r"(\s+|/)", s)):
        out.append(w if not w.strip() or w == "/" or (i and w.lower() in SMALL) else w[:1].upper() + w[1:])
    return "".join(out)


def cut(s: str, room: int) -> str | None:
    """The start of FReD's own words, cut at a word and marked with an ellipsis, when the whole will not fit."""
    if room < 25:
        return None
    if len(s) <= room:
        return s
    for r in range(room - 1, room - 8, -1):          # room for the brackets a cut inside one must close
        head = s[:r].rsplit(" ", 1)[0].rstrip(",;:-–— ")
        c = balanced(head + "…")
        if len(c) <= room:
            return c if len(head) >= 20 else None
    return None


def cut_middle(s: str, room: int) -> str | None:
    """FReD's own words with the middle left out when the whole will not fit: effects of one finding often differ only
    at the end of their descriptions ("(ranking data)", "(rating data)"), which a cut at the end would lose."""
    if room < 40:
        return None
    if len(s) <= room:
        return s
    a = int(room * 0.55)
    head = balanced(s[:a].rsplit(" ", 1)[0].rstrip(",;:-–— "))      # a bracket opened before the gap is closed before it
    for extra in (0, 1, 2):
        tail = s[len(s) - (room - len(head) - 3 - extra):]
        tail = tail.split(" ", 1)[1] if " " in tail else tail
        pre = openers(tail)                          # a bracket closed after the gap is opened after it
        if len(pre) <= extra:
            break
    tail = pre + tail
    return f"{head} … {tail}" if len(head) >= 15 and tail.strip("([") else None


OPEN, CLOSE = "([", ")]"


def unquote(d: str) -> str:
    """Quote marks around the whole description are FReD's, not part of the effect; a quote that ends it
    ('... i.e. "in"') is part of it and stays (stripping every end quote left 'i.e. "in' in mapper 0.2)."""
    d = d.strip()
    if len(d) > 1 and d[0] in '"\u201c' and d[-1] in '"\u201d':
        d = d[1:-1].strip()
    if sum(d.count(q) for q in '"\u201c\u201d') % 2:     # a lone quote mark at one end ('... model fit."') is FReD's too
        if d[-1:] in ('"', "\u201d"):
            d = d[:-1].strip()
        elif d[:1] in ('"', "\u201c"):
            d = d[1:].strip()
    return d


def openers(s: str) -> str:
    """The brackets to put before S so that every bracket it closes was opened ('salient)' needs '(')."""
    need, depth = [], []
    for ch in s:
        if ch in OPEN:
            depth.append(ch)
        elif ch in CLOSE:
            o = OPEN[CLOSE.index(ch)]
            if depth and depth[-1] == o:
                depth.pop()
            else:
                need.append(o)
    return "".join(reversed(need))


def balanced(s: str) -> str:
    """Close a bracket left open, so text DeepFind writes after it does not read as inside it: FReD's own
    'cleanliness priming effect (scrambled…' or a cut at a word inside a bracket."""
    stack = []
    for ch in s:
        if ch in OPEN:
            stack.append(CLOSE[OPEN.index(ch)])
        elif ch in CLOSE:
            if not stack or stack[-1] != ch:
                return s                             # the source's own mismatch is left as written
            stack.pop()
    return s + "".join(reversed(stack))


def study_phrase(s: str | None, whose: str) -> str | None:
    """FReD's study label as words: 'its study 2', 'its Experiment 1', 'its study 4.6, as labeled in Many Labs 3
    supplement'; a code or other label is named as FReD's ('its study, FReD's label "birch2007_1"'). Before, a label
    was put after "study" as it stood: "its study Study 1 Survey 2", "(study 4.6 (as labeled …).)"."""
    s = text(s)
    if not s:
        return None
    s = re.sub(r"\s*\(([^()]*)\)", r", \1", s).strip().rstrip(".").strip()
    if re.match(r"\d", s) and not re.match(r"10\.\d{4,}/", s):
        return f"{whose} study {s}"
    if re.match(r"(study|experiment|replication|survey|sample|wave|phase)\b", s, re.I):
        return f"{whose} {s}"
    return f"{whose} study, FReD's label \"{s}\""


def span(ns: list[int]) -> str:
    lo, hi = min(ns), max(ns)
    return f"{lo:,}" if lo == hi else f"{lo:,} to {hi:,}"


def summary_of(desc, orig, rep, n, mixed, is_pub, tags, *, effects=1, of_all=None, study=None, study_o=None,
               middle=False, note=None, null=False) -> str | None:
    """One sentence: what was tested, on what, what happened, how sure. FReD's descriptions are sometimes a
    clause ("x leads to y") and sometimes a name ("the anchoring effect"), so the sentence works for both.
    n is one number, or a list when the effects of one finding in one study were tested on different numbers.
    When the whole description will not fit, its start is kept with an ellipsis: a sentence that names the effect
    tells records apart, which a list of keywords did not (84 FReD records shared a sentence in mapper 0.1)."""
    # FORRT mapper 0.6.1 (re-audit c2): "mixed" is FReD's code for the replication report, not a measure of how far this finding held
    held = "had a mixed result" if mixed else "did not hold"
    finding = "this finding of no effect" if null else "this finding"    # mapper 0.4: no double negative
    notes = ([study_phrase(study, "its")] if study else []) + ([study_phrase(study_o, "the original's")] if study_o else []) \
        + ([note] if note else [])
    if of_all and of_all > effects:
        held += f" for {effects} of the {of_all} effects tested"
    elif effects > 1:
        notes.append(f"{effects} effects tested")
    how = "published replication" if is_pub else "report not peer reviewed"  # 0.7 (round-2 audit): say what the tier means
    d = balanced(desc.rstrip(". "))
    d = re.sub(r"\bDVs?\b", lambda m_: "dependent variables" if m_.group(0).endswith("s") else "dependent variable", d)  # 0.6: DF910000545823
    d = d[0].upper() + d[1:]
    by = f" by {rep}" if rep else ""
    st = f" ({'; '.join(notes)})" if notes else ""
    of = f" ({orig})" if orig else ""
    if isinstance(n, list):
        nn = f"{span(n)} participants; " if n else ""
    else:
        nn = f"{n:,} participants; " if n else ""  # 0.7 (round-2 audit): "N in the critical test" meant nothing to a reader
    topic = ", ".join(t for t in tags[:3] if t != "replication")
    tail_full = f": {finding} {held} in a replication{by}{st}, as the FReD replication database codes it ({nn}{how})."
    tail_short = f": {finding} {held} in a replication{by}{st}, as the FReD replication database codes it ({how})."
    # FORRT mapper 0.8 (L-forrt-4, cut_headline 76): a shorter tail that keeps who did the work, before the finding is cut
    tail_compact = f": {finding} {held} in a replication{by}{st}, as FReD codes it ({how})."
    tries = [f"{d}{of}{tail_full}", f"{d}{of}{tail_short}", f"{d}{of}{tail_compact}"]
    # FORRT mapper 0.6 (check of v153, item 3; 300 cut headlines): the whole finding before the authors' names, which the
    # record keeps in its method; a cut finding only when even that will not fit
    if not middle:
        tries.append(f"{d}: {finding} {held} in a replication{st}, as the FReD replication database codes it ({how}).")
        tries.append(f"{d}: {finding} {held} in a replication{st}, as FReD codes it ({how}).")
    if middle:                                           # asked for when records must be told apart: keep the start and the end
        for tail in (of + tail_full, of + tail_short):
            c = cut_middle(d, SUMMARY_MAX - len(tail))
            if c:
                tries.append(c + tail)
    # Who did the original and the replication tells attempts apart and says whose finding it is, so it is kept: a cut
    # description that still names the effect comes before the whole description without them (mapper 0.4: 38 sentences
    # in the 0.3 run had dropped the authors for a long description, e.g. fe01188).
    for tail in (of + tail_full, of + tail_short):
        c = cut(d, SUMMARY_MAX - len(tail))
        if c:
            tries.append(c + tail)
    tries.append(f"{d}: {finding} {held} in a replication{st}, as the FReD replication database codes it ({how}).")
    if topic:
        a_finding = "A finding of no effect" if null else "A finding"
        tries += [f"{a_finding} on {topic}{of} {held} in a replication{by}{st}, as the FReD replication database codes it ({nn}{how}).",
                  f"{a_finding} on {topic} {held} in a replication{st}, as the FReD replication database codes it ({how})."]
    for s in tries:
        if len(s) <= SUMMARY_MAX:
            return s
    return None


def telling_apart(descs: list[str]) -> list[str]:
    """For descriptions that share a long start (and end), the words that tell them apart, with a few words of the
    shared start before them: 'Unearned luxury consumption will lead to … <what differs> …'. FReD's own words only."""
    ws = [d.split() for d in descs]
    p = 0
    while all(len(w) > p for w in ws) and len({w[p].lower() for w in ws}) == 1:
        p += 1
    q = 0
    while all(len(w) > p + q for w in ws) and len({w[-1 - q].lower() for w in ws}) == 1:
        q += 1
    out = []
    for w in ws:
        mid = (w[p:len(w) - q] if q else w[p:]) or w[p:p + 4]      # nothing between: the words where it parts from the rest
        head = w[:p] if p <= 6 else w[:6] + ["…"]
        out.append(" ".join(head + mid + (["…"] if q else [])))
    return out


def base_description(d: str) -> str:
    """Mapper 0.4: the finding a description names, without a site of a multi-site replication ("… - Lab 10") or a bracket
    at its end that names one effect of it ("… (interaction with fairness)")."""
    b = SITE_SUFFIX.sub("", (d or "").strip(' "“”').rstrip(". "))
    nb = TRAILING_BRACKET.sub("", b).rstrip(". ")
    return nb if len(nb.split()) >= 3 else b


def group_key(row) -> tuple:
    """One finding, tested in one study of one replication report: FReD's rows for its several effects are one attempt.
    Mapper 0.4 (Day 7 review): rows that differ only by the effect named in a closing bracket, or by the site of a
    multi-site replication, are one attempt too (O'Donnell et al. 2021 had made 22 records of one replication of Lee et
    al. 2018; 938 FReD records came from 429 replication attempts)."""
    desc = base_description(text(row.get("description")) or "").lower()
    return tuple(text(row.get(k)) or "" for k in ("entry_id", "ref_r", "doi_r", "study_r", "ref_o", "doi_o", "study_o")) + (desc,)


# FORRT mapper 0.6 (baseline reader audit, 1 Dec 2026)
HELD_NULL_BOTH = ("held for a person: the original finding is itself of no effect, FReD codes the replication as failed, yet the "
                  "replication's own p-values show no effect either (fe02176: p = .679), so \"did not hold\" would say the opposite")
HELD_TITLE_AGAINST = ("held for a person: the paper's title argues against something (\"A Cautionary Tale\"), so a claim that its "
                      "finding holds could read the wrong way round (DF920000143709)")
TITLE_AGAINST = re.compile(r"(?i)\b(cautionary|myths?|fallac\w+|debunk\w*|illusions? of|too soon to|against\b|no evidence|"
                           r"(do|does|did|is|are) not\b|isn't|aren't|doesn't|don't|fails? to|failure to)\b")


def no_words(q: str | None) -> bool:
    """FORRT mapper 0.6: a quote that holds only a statistic ("P value: .667", 27 records) is no one's words."""
    return bool(q) and not re.search(r"[A-Za-z]{3,} [A-Za-z]{3,}", q)


HELD_CONTRADICTED = ("held for a person: FReD codes it failed, yet FReD's own figures give the replication's effect as large "
                     "as the original's or larger, significant and in the same direction")


HELD_MIXED_HELD = ("held for a person: FReD codes the replication report as mixed, yet FReD's own figures for this effect give it "
                   "as large as the original's or larger, significant and in the same direction")


# FORRT mapper 0.8 (round-3 audit, L-forrt-20): FReD rows a reader found misdescribed in FReD itself, checked against the
# original paper's words FReD holds and the replication's abstract. Held, with the evidence; told to FReD.
SOURCE_ERRORS = {
    "fe04720": "FReD's description names the scrambled-sentence task, but these rows are the original's study 4, the "
               "difficult-to-read font (FReD's claim_text_o: \"participants in the Disfluent group\"; the replication's abstract "
               "gives the font for N = 488)",
    "fe04721": "FReD's description names the scrambled-sentence task, but these rows are the original's study 4, the "
               "difficult-to-read font (FReD's claim_text_o: \"participants in the Disfluent group\"; the replication's abstract "
               "gives the font for N = 488)",
}
HELD_SOURCE_ERROR = "held for a person: FReD's own description of this effect is wrong: "

# FORRT mapper 0.8 (round-3 audit, L-forrt-9 and L-forrt-16): a FReD label with none of the original paper's words says what
# was studied, not what was found ("Effect of smile intensity on photographs on longevity", "curse of knowledge"); counted
# against, "did not hold" would have the reader guess the finding
HELD_LABEL_ONLY = ("held for a person: FReD gives only a label for the finding and none of the original paper's words stating it, so "
                   "what did not hold would have to be guessed (fe03198 \"Stroop Task\")")


def label_words(words_o: str | None) -> str | None:
    """The original paper's words for a labelled finding, fit to quote in its claim: as FReD holds them, never edited (0.8 cut
    their statistics and turned "(F[1,234] = 0.002, p = .97)" into "was significant", L-forrt-28), one statement of an effect
    of five words or more: no statistics, no negation, no fragment, balanced marks (FORRT mapper 0.8.1)."""
    w = re.sub(r"\s+", " ", words_o or "").strip().strip('"\u201c\u201d').rstrip(" .")
    if (not w or re.search(r"[=<>\"\[\]]|\.\.\.|\u2026|\.\s|\btable\b|\bt[- ]?test\b|\d", w, re.I) or len(w.split()) < 5
            or len(w) > 250 or not PREDICATE.search(w) or w.count("(") != w.count(")") or w.endswith("-")
            or w.count("'") % 2 or re.search(r"\b(no|not|null|non-?significant|marginal\w*|neither|nor|failed)\b", w, re.I)
            or re.match(r"(?i)(by contrast|however|in addition|finally|also|moreover|furthermore|similarly|as predicted|"
                        r"thus|therefore|in contrast|instead|and|but|or|which|that|whereas|while|whilst|this|these|it|they)\b", w)):
        return None
    return w


HELD_WITH_ATTEMPT = ("held for a person: another effect FReD gives for this finding in this replication is held for a person, "
                     "and one record stands for all of them")


def mixed_but_held(row) -> bool:
    """FORRT mapper 0.6.1 (re-audit c2, DF910000447368): FReD's "mixed" is the replication report's verdict on the paper ("Some
    relationships ... were supported, whereas others were not"); for one effect whose own figures replicate it (beta -0.21,
    p < .05, against the original -0.11), the record would say this finding held only in part. A person reads the report."""
    if (text(row.get("reported_success")) or "").lower() != "mixed":
        return False
    e_r, e_o = effect(row.get("es_value_r"), row.get("es_type_r")), effect(row.get("es_value_o"), row.get("es_type_o"))
    p = number(row.get("pval_value_r"))
    kind = (text(row.get("pval_type_r")) or "").lower()
    if not e_r or not e_o or e_r["measure"] != e_o["measure"] or p is None:
        return False
    if not ((kind.startswith("e") and p < 0.05) or (kind.startswith("l") and p <= 0.05)):
        return False
    return e_r["value"] * e_o["value"] > 0 and abs(e_r["value"]) >= abs(e_o["value"])


HELD_ORIGINAL_NULL = ("held for a person: FReD codes it failed, yet the original's own p-value for this effect is above .05, so "
                      "there was no significant finding to fail (Loibl and Rummel 2014: p ≤ .25; blue cups: p = .12)")
HELD_MIXED_REPLICATED = ("held for a person: FReD codes the replication report as mixed, yet FReD's own figures for this effect "
                         "are significant and in the original's direction (DF910000178193: β .47, p < .001, original .65)")


def original_null_failed(row) -> bool:
    """FORRT mapper 0.8.1 (A-128 to A-130, L-forrt-26): a failed code on an effect the original itself did not find (its own
    p above .05). A claim that is itself of no effect stays when the replication found one: that is what failed."""
    if (text(row.get("reported_success")) or "").lower() != "failed":
        return False
    po = number(row.get("pval_value_o"))
    if po is None or po <= 0.05:
        return False
    pr = number(row.get("pval_value_r"))
    return not (NULL_CLAIM.search(text(row.get("description")) or "") and pr is not None and pr < 0.05)


def mixed_but_replicated(row) -> bool:
    """FORRT mapper 0.8.1 (L-forrt-27): "mixed" on an effect whose own replication figures are significant in the original's
    direction, of any size (0.6.1 took only effects as large as the original's or larger)."""
    if (text(row.get("reported_success")) or "").lower() != "mixed":
        return False
    e_r, e_o = effect(row.get("es_value_r"), row.get("es_type_r")), effect(row.get("es_value_o"), row.get("es_type_o"))
    p = number(row.get("pval_value_r"))
    kind = (text(row.get("pval_type_r")) or "").lower()
    if not e_r or not e_o or e_r["measure"] != e_o["measure"] or p is None:
        return False
    if not ((kind.startswith("e") and p < 0.05) or (kind.startswith("l") and p <= 0.05)):
        return False
    return e_r["value"] * e_o["value"] > 0


def contradicted_failed(row) -> bool:
    """Mapper 0.4 (Day 7 review): a 'failed' code that FReD's own figures contradict (fe04410: b -1.36 against -0.45,
    p .0002, "We failed to replicate"). A person reads the report before such a row counts against its claim."""
    if (text(row.get("reported_success")) or "").lower() != "failed":
        return False
    e_r, e_o = effect(row.get("es_value_r"), row.get("es_type_r")), effect(row.get("es_value_o"), row.get("es_type_o"))
    p = number(row.get("pval_value_r"))
    if not e_r or not e_o or e_r["measure"] != e_o["measure"] or p is None:
        return False
    if not (text(row.get("pval_type_r")) or "").lower().startswith("e") or p >= 0.05:
        return False
    return e_r["value"] * e_o["value"] > 0 and abs(e_r["value"]) >= abs(e_o["value"])


HELD_FAILED_SIGNIFICANT = ("held for a person: FReD codes it failed, yet FReD's own figures give a significant replication effect "
                           "in a measure that cannot be compared with the original's")
HELD_MIXED_CONFIRMED = ("held for a person: FReD codes the replication report as mixed, yet the replication's authors' own words "
                        "say this finding was confirmed")
CONFIRMED = re.compile(r"(?i)\b(we|i|this (study|replication)|the (present|current) (study|replication)|(our|my) (study|replication|results?))\b[^.]{0,40}"
                       r"\b(confirm\w*|replicated|support(ed|s)?|found (consistent|strong) evidence|find (consistent|strong) evidence)\b"
                       r"|\b(consistent and strong|strong) evidence for\b")
NOT_FULLY = re.compile(r"(?i)\b(not|no|fail\w*|unable|neither|nor|whereas|partial\w*|partly|some of|mixed|only)\b")


def failed_but_significant(row) -> bool:
    """FORRT mapper 0.7 (round-2 audit, fe04349: d = 0.26, p < .001 one-tailed, coded failed; the original gives Z = 4.12): a
    significant replication effect whose size cannot be set beside the original's leaves the code unexplained. A person reads."""
    if (text(row.get("reported_success")) or "").lower() != "failed":
        return False
    p = number(row.get("pval_value_r"))
    kind = (text(row.get("pval_type_r")) or "").lower()
    if p is None or not ((kind.startswith("e") and p < 0.05) or (kind.startswith("l") and p <= 0.05)):
        return False
    e_r, e_o = effect(row.get("es_value_r"), row.get("es_type_r")), effect(row.get("es_value_o"), row.get("es_type_o"))
    return not e_r or not e_o or e_r["measure"] != e_o["measure"]


def mixed_but_confirmed(row) -> bool:
    """FORRT mapper 0.7 (round-2 audit, fe01519: "My replication confirmed their finding that merit goods and private consumption
    are complements. On the other hand, I did not find support for their conclusion ..."): FReD's "mixed" is the report's verdict
    on the paper, and the authors' first sentence says this finding held."""
    if (text(row.get("reported_success")) or "").lower() != "mixed":
        return False
    q = text(row.get("reported_success_quote")) or ""
    src = text(row.get("reported_success_quote_source")) or ""
    if not q or NOT_THE_AUTHORS.search(src) or NOT_THE_AUTHORS.search(q):
        return False
    first = re.split(r"(?<=[.!?])\s", re.sub(r"\s+", " ", q).strip().strip('"'), maxsplit=1)[0]
    return bool(CONFIRMED.search(first)) and not NOT_FULLY.search(first)


def effects_text(rows) -> str | None:
    """'Cohen's f 0.019, 0.079 and 0.025' from the effect sizes FReD codes, by measure, plain numbers only."""
    by = {}
    for r in rows:
        e = effect(r.get("es_value_r"), r.get("es_type_r"))
        if e:
            by.setdefault(e["measure"], []).append(e["value"])
    if not by:
        return None
    parts = []
    for m, vs in by.items():
        v = [f"{x:g}" for x in vs]
        parts.append(f"{m} " + (v[0] if len(v) == 1 else ", ".join(v[:-1]) + " and " + v[-1]))
    return "; ".join(parts)


def map_row(row: dict, *, retrieved: str, added: str, release: dict, fields: dict | None = None,
            kinds: dict | None = None) -> tuple[dict | None, str | None]:
    """Return (record, None) or (None, reason it was left out) for one FReD row on its own."""
    uid = text(row.get("effect_uid"))
    if not uid:
        return None, "no FReD effect ID"
    outcome = (text(row.get("reported_success")) or "").lower()
    if outcome not in TAKEN:
        return None, NOT_TAKEN.get(outcome, f"outcome not coded ({outcome or 'empty'})")
    return map_group([row], [], retrieved=retrieved, added=added, release=release, fields=fields, kinds=kinds)


def map_group(rows: list, others: list, *, retrieved: str, added: str, release: dict, fields: dict | None = None,
              study_named: bool = False, study_o_named: bool = False, summary_desc: str | None = None,
              middle: bool = False, note: str | None = None, kinds: dict | None = None,
              sites: list | None = None, shared_quotes: dict | None = None) -> tuple[dict | None, str | None]:
    """One record for one finding in one study of one replication report. ROWS are FReD's rows the replication's
    authors call failed (or all mixed) for it, OTHERS the rows for the same finding in the same study that they code
    otherwise (successful, say): those are said on the record, never hidden. STUDY_NAMED puts the study's number in the
    summary, for a report that tested the same finding in several studies."""
    def order(r):
        try:
            return (0, draft_number(text(r.get("effect_uid"))))
        except ValueError:
            return (1, 0)
    rows = sorted(rows, key=order)
    row = rows[0]
    uids = [text(r.get("effect_uid")) for r in rows]
    for u in uids:
        if u in SOURCE_ERRORS:                              # FORRT mapper 0.8 (L-forrt-20)
            return None, HELD_SOURCE_ERROR + SOURCE_ERRORS[u]
    outcome = (text(row.get("reported_success")) or "").lower()
    desc = text(row.get("description"))
    desc = unquote(desc).lstrip(".… ") if desc else desc        # an excerpt's leading dots are not words
    named_effects = len({(text(r.get("description")) or "").strip(' "“”').rstrip(". ").lower() for r in rows}) > 1
    if desc and named_effects:
        desc = base_description(desc)                            # mapper 0.4: the finding, not the first effect's name
    if not desc:
        return None, "FReD gives no description of the effect, so the claim would have to be guessed"
    ns = [whole(r.get("n_r")) for r in rows]
    n = ns[0] if len(set(ns)) == 1 else ([x for x in ns if x] if all(ns) else None)
    year_r, year_o = whole(row.get("year_r")), whole(row.get("year_o"))
    if not year_r:
        return None, "no year for the replication"
    mixed = outcome == "mixed"
    is_pub = published(row, kinds)
    orig = authors(row.get("author_o"), year_o)
    rep = authors(row.get("author_r"), year_r)
    tags = tags_of(row)
    about_rep = None
    if ABOUT_REPLICATION.search(desc):
        part = tested_part(desc)
        if not part:
            return None, "FReD's description is of the replication, not of the original finding, and names no claim"
        about_rep, (desc, clause) = desc, part
    claim, claim_from = claim_of(desc, text(row.get("title_o")))
    if about_rep and clause:                         # "tested whether X", "proposed that X": X is the claim as it stands
        claim = balanced(desc.rstrip("."))
        claim = claim[0].upper() + claim[1:] + "."
    if about_rep:
        claim_from = "the part of FReD's description that names what was tested (the description is of the replication; the outcome quotes it)"
    words_o = text(row.get("claim_text_o"))
    lw = label_words(words_o) if claim_from.startswith("FReD's label") and len(rows) == 1 else None
    if lw:
        # FORRT mapper 0.7 (round-2 audit, fe03198 "Stroop Task" read as the Stroop effect failing; the original's finding was the
        # ERN's poor reliability in that task): a label names no finding, the original paper's own words in FReD do. 0.8.1: only
        # words that state one effect, as they stand (L-forrt-28)
        claim = f"The original finding FReD labels \"{balanced(desc.strip().rstrip('.'))}\" holds; in the original paper's words: \"{lw.replace(chr(34), chr(39))}\"."
        claim_from = "FReD's label for the effect and the original paper's words for the claim (FReD's claim_text_o)"
    if claim_from.startswith("FReD's label") and not mixed and not claim_from.endswith("(FReD's claim_text_o)"):
        return None, HELD_LABEL_ONLY                         # FORRT mapper 0.8; 0.8.1: no usable words of the original either
    if claim_from.startswith("FReD's label") and summary_desc is None:
        # FORRT mapper 0.8 (round-3 audit: "Stroop Task", "Google effects on memory", "Shape bias: Evidence from the Tsimane'"
        # led the first line as if they were the finding): the original paper's words when they fit, else the label named as
        # FReD's label
        # 0.8.1 (L-forrt-28): the label, named as FReD's; the original paper's words stay in the claim
        summary_desc = f"The finding FReD labels \"{balanced(desc.strip().rstrip('.'))}\""
    k, m = len(rows), len(rows) + len(others)
    study_r = text(row.get("study_r"))
    null = (bool(NULL_CLAIM.search(claim)) and " but " not in claim.lower()      # a claim of an effect and a null is not a null
            and not re.search(r"\bsignificantly (more|less|higher|lower|greater|better|worse|fewer|faster|slower)\b", claim, re.I))
    ps_r = [number(r.get("pval_value_r")) for r in rows]
    if null and ps_r and all(p is not None and p > 0.05 for p in ps_r):
        return None, HELD_NULL_BOTH
    summary = summary_of(summary_desc or desc, orig, rep, n, mixed, is_pub, tags, effects=k, of_all=m if others else None,
                         study=study_r if study_named else None, study_o=text(row.get("study_o")) if study_o_named else None,
                         middle=middle, note=note, null=null)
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

    study_o = text(row.get("study_o"))
    ref_o, ref_r = text(row.get("ref_o")), text(row.get("ref_r"))
    overlap = number(row.get("author_overlap_pct"))
    pr, po = study_phrase(study_r, "the replication's"), study_phrase(study_o, "the original's")
    bits = [f"Replication of the original finding{' (' + po + ')' if po else ''}{' in ' + pr if pr else ''}."]
    if ref_o:
        bits.append(f"Original: {ref_o}")
    if ref_r:
        bits.append(f"Replication: {ref_r}")
    n_os = {whole(r.get("n_o")) for r in rows}
    if len(n_os) == 1 and None not in n_os:
        bits.append(f"Original sample in the critical test: {next(iter(n_os)):,}.")
    if overlap is not None:
        bits.append("No author of the replication is an author of the original." if overlap == 0 else
                    f"{overlap:.0f}% of the replication's authors are also authors of the original.")
    method = {"description": " ".join(bits), "design": "replication"}
    if prereg:
        method["preregistered"] = True

    said = "mixed" if mixed else "failed"
    # FORRT mapper 0.7 (round-2 audit): the code is FReD's; 0.6 wrote "the replication's authors report the outcome as failed"
    # also where FReD's basis is a replication-success rating posted in its issue tracker (fe00770, fe03511, fe05203)
    if k == 1:
        out = [f"The FReD replication database codes the outcome as {said}."]
    else:
        out = [f"The FReD replication database codes {k} effects of this finding in this study, each as {said}."]
        es = effects_text(rows)
        if es:
            out.append(f"Effect sizes in the replication: {es}.")
    if others:
        oc = collections.Counter((text(r.get("reported_success")) or "not coded").lower() for r in others)
        for code, j in oc.items():
            out.append(f"FReD codes {j} more effect{'s' if j > 1 else ''} of this finding in this study as {code}; "
                       f"{'they are' if j > 1 else 'it is'} not counted on this record.")
    quotes = {(text(r.get("reported_success_quote")), text(r.get("reported_success_quote_source"))) for r in rows}
    if len(quotes) == 1:
        quote, qsrc = next(iter(quotes))
        qsrc = qsrc or ""
        quote = report_words(quote)
        if (quote and QUOTE_FROM_REPORT.search(qsrc)
                and not NOT_THE_AUTHORS.search(qsrc) and not NOT_THE_AUTHORS.search(quote)):
            nq = (shared_quotes or {}).get(re.sub(r"\s+", " ", text(next(iter(quotes))[0]) or "").strip(), 0)
            if no_words(quote):
                out.append(f"The statistic the replication's authors report ({qsrc}): {quote.strip(chr(34))}")
            elif nq >= SHARED_ORIGINALS:
                # 0.8.1 (L-forrt-31): the report's words for its whole project, not this effect's result
                out.append(f"The replication report's words, which FReD gives for {nq} original findings it tested, so they are not "
                           f"this effect's result alone ({qsrc}): \"{quote.strip(chr(34))}\"")
            else:
                out.append(f"The replication's authors write ({qsrc}): \"{quote.strip(chr(34))}\"")
        elif quote and re.search(r"(?i)rating\s*[\d.]+|subjective replication success", quote):
            out.append(f"FReD's code rests on a coder's note, not the report's words: \"{quote.strip(chr(34))}\""
                       + (f" ({qsrc})" if qsrc.startswith("http") else "") + ".")
    if about_rep:
        out.append(f"FReD describes this replication: \"{about_rep.rstrip()}\"")
    if named_effects:
        out.append("FReD names each effect in its description; the names are kept with the effects in original_labels.")
    if sites:
        names = [SITE_SUFFIX.search(text(r.get("description")) or "").group(0).strip(" -–—,;()") for r in sites
                 if SITE_SUFFIX.search(text(r.get("description")) or "")]
        sn = [whole(r.get("n_r")) for r in sites if whole(r.get("n_r"))]
        out.append(f"FReD also codes this replication's result at each of {len(sites)} sites"
                   + (f" ({names[0]} to {names[-1]}" + (f"; {span(sn)} each" if sn else "") + ")" if names else "")
                   + ": they are part of this one attempt and are not counted as attempts of their own.")
    quoted_ = any(x.startswith("The replication's authors write") for x in out)
    o = {"description": " ".join(out)}
    if k == 1:
        e_r = effect(row.get("es_value_r"), row.get("es_type_r"))
        e_o = effect(row.get("es_value_o"), row.get("es_type_o"))
        if e_r:
            o["effect"] = e_r
        if e_o:
            o["original_effect"] = e_o
        p = number(row.get("pval_value_r"))
        if p is not None and 0 <= p <= 1 and (text(row.get("pval_type_r")) or "").lower().startswith("e"):
            o["p_value"] = p
        elif p is not None and 0 < p <= 1 and (text(row.get("pval_type_r")) or "").lower().startswith("l"):
            # FORRT mapper 0.7 (round-2 audit): a p-value FReD gives as "less than" was dropped (fe05450, fe04349)
            o["description"] += f" In the replication, p < {p:g} (FReD's figures)."

    tested_on = {"description": f"The replication's sample{' (' + rep + ')' if rep else ''}"}
    if isinstance(n, int):
        tested_on["sample_size"] = n
        tested_on["sample_unit"] = "participants in the replication's test of this effect"
    elif isinstance(n, list) and n:
        tested_on["description"] += f"; FReD gives {span(n)} participants in the tests of its {k} effects"

    if k == 1:
        labels = {"effect_uid": uids[0], "reported_success": text(row.get("reported_success"))}
        for key in ("fred_id", "discipline", "es_type_r", "es_value_r", "pval_value_r", "pval_type_r", "journal_r",
                    "author_overlap_pct", "reported_success_quote_source"):
            v = text(row.get(key))
            if v is not None:
                labels[key] = v
    else:
        labels = {"effect_uid": uids, "reported_success": text(row.get("reported_success"))}
        for key in ("fred_id", "discipline", "journal_r", "author_overlap_pct", "reported_success_quote_source"):
            vs = {text(r.get(key)) for r in rows} - {None}
            if len(vs) == 1:
                labels[key] = next(iter(vs))
        labels["effects"] = [{key: text(r.get(key)) for key in ("effect_uid", "n_r", "es_type_r", "es_value_r", "pval_value_r", "pval_type_r")
                              if text(r.get(key)) is not None} for r in rows]
        if named_effects:
            for e, r in zip(labels["effects"], rows):
                e["description"] = text(r.get("description"))
    if sites:
        labels["sites"] = [{key: text(r.get(key)) for key in ("effect_uid", "description", "n_r", "es_type_r", "es_value_r",
                                                             "pval_value_r", "reported_success") if text(r.get(key)) is not None}
                           for r in sites]
    if others:
        labels["not_counted"] = [{"effect_uid": text(r.get("effect_uid")), "reported_success": text(r.get("reported_success"))} for r in others]

    fld, fld_from = field_name(row.get("discipline")), "FReD's discipline"
    if not fld and fields:
        hit = fields.get(("doi", (doi_o or "").lower()))
        if hit:
            fld, fld_from = hit
    changes = (f"Rewritten into this format by the {MAPPER}: claim from {claim_from}; "
               "summary sentence written by DeepFind; tier set by DeepFind (published when the replication report is a "
               "journal article or peer-reviewed proceedings, from the venue FReD names, the report's reference and OpenAlex's "
               "type for it; registry otherwise)"
               + (f"; FReD's {len(sites)} per-site rows for this replication are part of this record" if sites else "")
               + (f"; FReD's {k} effect rows for this finding in this study ({', '.join(uids)}) are one record, one attempt" if k > 1 else "")
               + (f"; field from {fld_from}" if fld and fld_from != "FReD's discipline" else "")
               + ("; a bracket FReD's description leaves open is closed" if balanced(desc) != desc else "")
               + ("; the replication authors' outcome statement quoted as FReD records it" if quoted_ else "")
               + (f". FReD release {release.get('version')} ({release.get('doi')})." if release.get("version") else "."))

    rid = nrr.id_make(draft_number(uids[0]))
    rec = {
        "format_version": "0.1", "id": rid, "url": nrr.URL_PREFIX + rid, "version": 1, "status": "active",
        "record_licence": "CC-BY-4.0", "summary": summary, "claim": claim, "tested_on": tested_on,
        "method": method, "outcome": o, "failure_type": "failed_replication",
    }
    if mixed:
        rec["failure_degree"], rec["failure_degree_by"] = "partial", "source"
    elif quoted_ and says_opposite(o["description"].split("The replication's authors write", 1)[-1]):
        # format answer 1: the kind of attempt is the failure type; the authors' own words that the effect went the other
        # way give the degree
        rec["failure_degree"], rec["failure_degree_by"] = "contradicted", "source"
    rec |= {
        "counts_against_claim": "unclear" if mixed else "yes",   # FORRT mapper 0.6
        "transferability": {"scope": "unknown", "does_not_apply_when": None},
        "confidence_tier": "published" if is_pub else "registry",
    }
    if fld:
        rec["field"] = fld
    rec["tags"] = tags
    if links:
        rec["links"] = links
    rec["source"] = {
        "name": SOURCE_NAME, "record_id": ", ".join(uids),
        "url": release.get("url") or "https://doi.org/10.5281/zenodo.24461606",
        "licence": SOURCE_LICENCE, "retrieved": retrieved, "changes": changes, "original_labels": labels,
    }
    rec |= {"origin": "import", "depositor": {"kind": "import", "name": "DeepFind"}, "performed_by": "humans",
            "dates": {"added": added, "result": str(year_r)}}
    rec["content_hash"] = nrr.content_hash(rec)
    return rec, None


def map_fred(rows: list, *, retrieved: str, added: str, release: dict, fields: dict | None = None,
             kinds: dict | None = None) -> tuple[list, list]:
    """Every FReD row: (records, left out). The rows for one finding in one study of one replication report become one
    record; a report that tested the same finding in several studies names the study in each summary.
    Mapper 0.4 (Day 7 review): manipulation checks, rows that give only a project code, and 'failed' rows FReD's own
    figures contradict are left out with their reason; a multi-site replication's site rows are part of the record of
    its pooled result."""
    left = []
    kept = []
    by_quote = collections.defaultdict(set)              # 0.8.1 (L-forrt-31): how many original findings a quote is given for
    for row in rows:
        q = re.sub(r"\s+", " ", text(row.get("reported_success_quote")) or "").strip()
        if q:
            by_quote[q].add(first_doi(row.get("doi_o")) or text(row.get("title_o")) or text(row.get("effect_uid")))
    shared_q = {q: len(v) for q, v in by_quote.items()}
    for row in rows:
        outcome = (text(row.get("reported_success")) or "").lower()
        d = text(row.get("description")) or ""
        if outcome in TAKEN and MANIPULATION_CHECK.search(d):
            left.append((row, "a manipulation check: it tests whether the replication's set-up took, not the finding"))
        elif outcome in TAKEN and CODE_ONLY.search(d):
            left.append((row, "FReD gives only a project code for the effect, so the claim would have to be guessed"))
        elif contradicted_failed(row):
            left.append((row, HELD_CONTRADICTED))
        elif mixed_but_held(row):
            left.append((row, HELD_MIXED_HELD))
        elif failed_but_significant(row):  # FORRT mapper 0.7
            left.append((row, HELD_FAILED_SIGNIFICANT))
        elif mixed_but_confirmed(row):  # FORRT mapper 0.7
            left.append((row, HELD_MIXED_CONFIRMED))
        elif original_null_failed(row):  # FORRT mapper 0.8.1
            left.append((row, HELD_ORIGINAL_NULL))
        elif mixed_but_replicated(row):  # FORRT mapper 0.8.1
            left.append((row, HELD_MIXED_REPLICATED))
        else:
            kept.append(row)
    # FORRT mapper 0.6.2 (loop run 1, round 2): one record stands for every effect FReD gives for a finding in one study of
    # one replication report, so when one of them is held for a person, the whole attempt is. Before, the others stayed a
    # record without it (fe05449 replicates by FReD's figures; fe05450 alone then read "had a mixed result").
    held_groups = {group_key(r) for r, why in left if why in (HELD_CONTRADICTED, HELD_MIXED_HELD, HELD_FAILED_SIGNIFICANT, HELD_MIXED_CONFIRMED,
                                                              HELD_ORIGINAL_NULL, HELD_MIXED_REPLICATED)}
    rows = []
    for row in kept:
        if group_key(row) in held_groups:
            left.append((row, HELD_WITH_ATTEMPT))
        else:
            rows.append(row)
    # Sites of a multi-site replication (Many Labs 4: a pooled row of 1,550 and 17 rows "- Lab 1" to "- Lab 17") are one
    # attempt: they go with the pooled row, never into records of their own.
    attempts = collections.defaultdict(list)
    for row in rows:
        attempts[group_key(row)[:-1]].append(row)
    site_rows, sites_of = set(), {}
    for grp in attempts.values():
        sites = [r for r in grp if SITE_SUFFIX.search(text(r.get("description")) or "")]
        pooled = [r for r in grp if not SITE_SUFFIX.search(text(r.get("description")) or "") and whole(r.get("n_r"))]
        if sites and pooled:
            big = max(pooled, key=lambda r: whole(r.get("n_r")))
            if whole(big.get("n_r")) >= max(whole(r.get("n_r")) or 0 for r in sites):
                sites_of[id(big)] = sites
                site_rows |= {id(r) for r in sites}
    pooled_ok = {id(r): (text(r.get("reported_success")) or "").lower() in TAKEN for r in rows if id(r) in sites_of}
    for big_id, sites in sites_of.items():
        if not pooled_ok.get(big_id):
            for r in sites:
                left.append((r, "a site of a multi-site replication whose pooled result FReD does not code as failed or mixed"))
    rows = [r for r in rows if id(r) not in site_rows]
    groups, order = {}, []
    for row in rows:
        k = group_key(row)
        if k not in groups:
            groups[k] = []
            order.append(k)
        groups[k].append(row)
    studies = collections.Counter(k[:3] + k[4:] for k in order)
    jobs, pending = [], []                           # pending: rows not taken beside rows that were, by group
    for k in order:
        grp = groups[k]
        taken, others = [], []
        for row in grp:
            uid = text(row.get("effect_uid"))
            outcome = (text(row.get("reported_success")) or "").lower()
            if not uid:
                left.append((row, "no FReD effect ID"))
            elif outcome in TAKEN:
                taken.append(row)
            else:
                others.append(row)
        if not taken:
            for row in others:
                outcome = (text(row.get("reported_success")) or "").lower()
                left.append((row, NOT_TAKEN.get(outcome, f"outcome not coded ({outcome or 'empty'})")))
            continue
        # failed and mixed for one finding in one study would be two records (FReD 2026.11.2 has none)
        by_code = {}
        for row in taken:
            by_code.setdefault((text(row.get("reported_success")) or "").lower(), []).append(row)
        for code, rs in by_code.items():
            rest = others + [r for c, x in by_code.items() if c != code for r in x]
            jobs.append({"rows": rs, "others": rest, "study_named": studies[k[:3] + k[4:]] > 1 and bool(k[3]), "key": k,
                         "sites": [x for r in rs for x in sites_of.get(id(r), [])] or None})
        pending.append((k, others))

    def run(job):
        rec, why = map_group(job["rows"], job["others"], retrieved=retrieved, added=added, release=release, fields=fields,
                             study_named=job["study_named"], study_o_named=job.get("study_o_named", False),
                             summary_desc=job.get("summary_desc"), middle=job.get("middle", False), note=job.get("note"),
                             kinds=kinds, sites=job.get("sites"), shared_quotes=shared_q)
        job["rec"], job["why"] = rec, why

    for job in jobs:
        run(job)
    # Two records must never share a sentence: a reader, or a model, could not tell them apart. Where they do, the
    # sentence takes what differs: the part of FReD's description that differs, then the original's study number.
    for _ in range(5):
        seen = collections.defaultdict(list)
        for job in jobs:
            if job["rec"]:
                seen[job["rec"]["summary"]].append(job)
        clash = [js for js in seen.values() if len(js) > 1]
        if not clash:
            break
        for js in clash:
            level = max(j.get("level", 0) for j in js) + 1
            for j in js:
                j["level"] = level
            descs = [(text(j["rows"][0].get("description")) or "").strip(' "\u201c\u201d').rstrip(". ") for j in js]
            if len(set(descs)) > 1:
                if level == 1:
                    for j in js:
                        j["middle"] = True
                elif level == 2:
                    for j, d in zip(js, telling_apart(descs)):
                        j["summary_desc"], j["middle"] = d, False
            if level >= 3:                                   # last resort, never reached by FReD 2026.11.2: FReD's own effect IDs
                for j in js:
                    j["note"] = "FReD's effect " + ", ".join(text(r.get("effect_uid")) for r in j["rows"])
            if len({text(j["rows"][0].get("study_o")) for j in js}) > 1:
                for j in js:
                    j["study_o_named"] = True
            if len({text(j["rows"][0].get("study_r")) for j in js}) > 1:
                for j in js:
                    j["study_named"] = True
            for j in js:
                run(j)
    records, made = [], set()
    for job in jobs:
        if job["rec"] is None:
            left += [(r, job["why"]) for r in job["rows"] + (job.get("sites") or [])]
        else:
            records.append(job["rec"])
            made.add(job["key"])
    # A success beside failures of the same finding in the same study is said on that record ("did not hold for 2 of
    # the 3 effects tested"), and the review list says so; when no record was made for the group (all 9 such groups in
    # FReD 2026.11.2 give no description of the effect), the review list must not claim a record says it.
    for k, others in pending:
        for row in others:
            outcome = (text(row.get("reported_success")) or "").lower()
            why = NOT_TAKEN.get(outcome, f"outcome not coded ({outcome or 'empty'})")
            left.append((row, why + (" (said on the record for the same finding in the same study)" if k in made else "")))
    return records, left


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
    if not ref or ref.lstrip().startswith("("):
        return None              # FORRT mapper 0.8: no authors before the year (FLORA-000996 "(2010). Genome-wide ...")
    # 0.8.1 (L-forrt-33): a leading comma dropped the first author (", Silic, M., Barlow, J., Back, A., & . (2018)"), and a
    # "Jr." split a name in two ("McKelvie, A., Brattström, A., & Dennis Jr., W. J.")
    ref = re.sub(r"\s+(Jr|Sr|II|III)\.?,", ",", ref.lstrip(" ,;&"))
    head = ref.split(" (")[0]
    parts = [x for x in re.split(r"\.,\s*(?:&\s*)?|\s*&\s*|\.\.\.\s*", head) if "," in x]
    names = [x.split(",")[0].strip() for x in parts if x.split(",")[0].strip()]
    if not names or any(BROKEN_NAME.search(n) for n in names[:2]):
        return None
    name = names[0] if len(names) == 1 else f"{names[0]} and {names[1]}" if len(names) == 2 else f"{names[0]} et al."
    return f"{name} {year}" if year else name


def report_words(quote) -> str | None:
    """FORRT mapper 0.7 (round-2 audit): the first of several quotes FLoRA joins with "||" is the replication's own words
    (FLORA-000356: "... however, unexpectedly miR-34a expression was lost in vivo. || “We found the microRNA ..." was
    dropped whole); a quote over QUOTE_MAX is cut at a word, not dropped (REPL-001692, FLORA-002415)."""
    q = text(quote)
    if not q:
        return None
    q = re.sub(r"\s+", " ", q.split("||")[0]).strip()
    q = CODER_BRACKET.sub("", q).strip()                    # FORRT mapper 0.8 (FLORA-001159)
    if len(q) > QUOTE_MAX:  # never more than QUOTE_MAX of the authors' words (FORRT 0.1: long quotes are not copied)
        c = q[:QUOTE_MAX - 1]
        if c.rfind(" ") < 40:
            return None
        q = c[:c.rfind(" ")].rstrip(" ,;:") + "\u2026"
    return q or None


RESULT_WORDS = re.compile(r"(?i)\bfail\w*|\bunable to\b|\bnot (able to |)(replicat|reproduc|support|find|found|confirm|observ|detect)\w*|\bdid not (\w+ )?(replicat|reproduc|find|show|support|observ|confirm|differ|predict|combine|generali[sz]|reach|yield|"
                          r"produc|hold|emerge|match|improv|affect|influenc|increas|decreas|reduc|moderat|chang|work)\w*|\bdid not(?=[.,;]|$)|"
                          r"\bno (evidence|support|effect|significant|difference)\b|\bunlikely\b|\bcould not\b|\bcannot\b|\bcontrary\b|"
                          r"\bopposite\b|\binconsistent\b|\bnon-?significant\b|\bnot significant\b|\bweaker\b|\bsmaller\b|\bonly a weak\b|"
                          r"\bnull\b|\bdifferent results\b")


def fit_words(words: str, room: int | None) -> str:
    """FORRT mapper 0.7: the authors' words cut to fit keep what the replication found. Cut from the start, 101 of 766 FLoRA
    first lines quoted only the set-up ("We conducted two studies to test the effect of repeated flexion…") or a success before
    the failure ("we could successfully replicate the original results of DKEZ in study…", FLoRA codes it mixed); the quote
    then starts at the clause that holds the result, after an ellipsis."""
    if not room or len(words) <= room:
        return words
    m = RESULT_WORDS.search(words)
    if not m or m.end() <= room - 2:
        return cut_at_word(words, room)
    k = m.start()
    # where the quote starts: the earliest sentence that still keeps the result words in the room, else the clause that holds
    # them, else as many words before them as fit
    end, fits = m.end(), lambda a: m.end() - a <= room - 4 and words[a:k].count("(") >= words[a:k].count(")")
    sentences = [x.end() for x in re.finditer(r"[.;?!] ", words[:k]) if fits(x.end())]
    clauses = [x.end() for x in re.finditer(r"[,:] | - ", words[:k]) if fits(x.end())]
    if sentences:
        start = min(sentences)
    elif clauses:
        start = max(clauses)
    else:
        # a third of the room before the result words, the rest after them
        start = words.find(" ", max(0, k - min(40, room // 3)) - 1) + 1 if k > min(40, room // 3) else 0
        start = min(start, k)
        while start < k and words[start:k].count("(") < words[start:k].count(")"):  # never from inside a bracket
            nxt = words.find(" ", start, k)
            start = nxt + 1 if nxt >= 0 else k
    piece = words[start:]
    if len(piece) > room - 1:
        piece = cut_at_word(piece, room - 1)
    return ("\u2026" + piece) if start > 0 else piece


def cut_at_word(words: str, room: int) -> str:
    """At most room characters with the ellipsis, back to the last whole word unless the cut already falls at a word's end."""
    cut = words[:room - 1]
    if words[room - 1] not in " ,;:.)]" and " " in cut:
        cut = cut[:cut.rfind(" ")]
    return cut.rstrip(" ,;:.") + "\u2026"


def full_title(title: str | None, bibtex: str | None) -> str | None:
    """FORRT mapper 0.7 (round-2 audit): FLoRA's title_o can stop before the subtitle that states the finding ("With a Clean
    Conscience", "Turning the Hands of Time"); the reference's title gives it whole ("... : Cleanliness Reduces the Severity of
    Moral Judgments")."""
    if not title or not bibtex:
        return title
    m = re.search(r"(?is)\btitle\s*=\s*[{\"](.+?)[}\"]\s*,\s*\n?\s*\w+\s*=", bibtex)
    full = re.sub(r"[{}]", "", re.sub(r"\s+", " ", m.group(1))).strip() if m else ""
    t = title.strip().rstrip(".")
    return full.rstrip(".") if full.lower().startswith(t.lower()) and len(full) > len(t) + 3 else title


# 0.8.1 (L-forrt-29): FLoRA's own summary of a reproduction report, not the authors' words ("per-claim Reproduction outcome
# statements + [TABLE 13] and [TABLE 22] threshold tables"; "Both claims reported 'did not reproduce' but real comparable numbers
# were obtained")
CODER_SOURCE = re.compile(r"(?i)per-claim|statements|threshold|\+|\[table")


def quoted(quote, src) -> str | None:
    q, s = report_words(quote), text(src) or ""
    if q and q.upper() != "NA" and CODER_SOURCE.search(s):
        return f"FLoRA's own summary of the report ({s}), not the authors' words: \"{q.strip(chr(34))}\""
    if (q and QUOTE_FROM_REPORT.search(s) and not NOT_THE_AUTHORS.search(s)
            and not a_note(q, s)):
        if no_words(q):
            return f"The statistic the replication's authors report ({s}): {q.strip(chr(34))}"
        return f"The replication's authors write ({s}): \"{q.strip(chr(34))}\""
    # FORRT mapper 0.6: FLoRA's own record of the outcome, where it does not say which page it is from (332 records had
    # dropped it; FLORA-000018 "replicating four of Buffardi's five significant correlational findings")
    if q and q.upper() != "NA" and not NOT_THE_AUTHORS.search(q) and not no_words(q):
        return f"As FLoRA records the replication's outcome: \"{q.strip(chr(34))}\""
    return None


# FORRT mapper 0.8 (round-3 audit, DF920000055730): words FLoRA gives for three or more original papers describe a project
# ("There was a substantial decrease in the published effect size estimate magnitudes when replicated", Murphy et al. 2025,
# for every study of the sports-science project), not what this replication found
SHARED_ORIGINALS = 3

HELD_FLORA_NO_WORDS = ("held for a person: FLoRA codes the replication as failed but holds none of the replication's words for this "
                       "study, so the first line could name only the paper's title, which does not say which finding was retested "
                       "or which way it ran (DF920000241582, DF920000103745)")


def own_words(row, shared: dict | None = None) -> str | None:
    """The replication's own words about this study, as report_words gives them, or None: not a coder's note, not a bare
    statistic, and not words FLoRA gives for SHARED_ORIGINALS or more original papers (FORRT mapper 0.8)."""
    w = report_words(row.get("outcome_quote"))
    if not w or w.upper() == "NA" or a_note(w, text(row.get("outcome_quote_source"))) or no_words(w):
        return None
    if shared and shared.get(w, 0) >= SHARED_ORIGINALS:
        return None
    if re.match(r"(?i)(conclusions?|results|background|objectives?|methods)\b\s+[A-Z]", w) and shared and \
            shared.get(("report", norm_doi(row.get("doi_r")) or norm_title(row.get("title_r"))), 0) >= SHARED_ORIGINALS:
        return None   # an abstract's own heading in the words of a report on many studies: the project's conclusion (FLORA-000557)
    return w


def shared_words(rows: list) -> dict:
    """How many original papers FLoRA gives each replication quote for (FORRT mapper 0.8)."""
    by = collections.defaultdict(set)
    for r in rows:
        orig = norm_doi(r.get("doi_o")) or norm_title(r.get("title_o")) or text(r.get("id"))
        w = report_words(r.get("outcome_quote"))
        if w:
            by[w].add(orig)
        rep = norm_doi(r.get("doi_r")) or norm_title(r.get("title_r"))
        if rep:
            by[("report", rep)].add(orig)          # how many original studies one report covers
    return {w: len(v) for w, v in by.items()}


def main_title(title: str) -> str | None:
    """A title's main part, before its subtitle, when it has one."""
    m = re.match(r"(.{12,}?)[:?]\s+\S", title)
    return m.group(1).rstrip(" :") if m else None


def is_published_doi(doi) -> bool:
    return bool(doi) and not doi.lower().startswith(PREPRINT_DOI)


def replication_kind(title_r: str | None) -> tuple[str, str | None]:
    """FORRT mapper 0.8.1 (L-forrt-30): what kind of replication the report's own title says it is: ("a conceptual replication",
    None), ("a partial replication", None), ("a replication", "Experiment 3"), or ("a replication", None)."""
    t = title_r or ""
    if re.search(r"(?i)\bconceptual replication", t):
        return "a conceptual replication", None
    if re.search(r"(?i)\bpartial replication", t):
        return "a partial replication", None
    m = re.search(r"\b(Experiment|Study|Exp\.)\s*(\d+[a-z]?)\b", t)
    if m:
        return "a replication", ("Experiment" if m.group(1) == "Exp." else m.group(1)) + " " + m.group(2)
    return "a replication", None


def quote_tries(title: str, orig: str | None, rep: str | None, attempt: str, words: str | None, coded: str, how: str,
                part: str | None = None, whole_only: bool = False) -> list:
    """FORRT mapper 0.8: first lines that lead with the replication's own words: the whole title, then its main part, then
    none (the claim holds it); the words cut to fit keep what was found (fit_words)."""
    if not words:
        return []
    w = words.replace('"', "'").rstrip(".")
    t = title.rstrip(".")
    heads = [f"\"{t}\"{' (' + orig + ')' if orig else ''}: "]
    if part:                                     # "a replication of its Experiment 3"; bare: "A replication of Experiment 3 of X"
        att_t, bare = f"{attempt} of its {part}", f"{attempt[0].upper() + attempt[1:]} of {part}{' of ' + orig if orig else ''}"
    else:
        att_t, bare = attempt, f"{attempt[0].upper() + attempt[1:]}{' of ' + orig if orig else ''}"
    bare += f"{' by ' + rep if rep else ''}"
    mt = main_title(t)
    if mt:
        heads.append(f"\"{mt}\"{' (' + orig + ')' if orig else ''}: ")
    # the replication's words whole come before the title: a cut quote lost the point more often than a missing title
    # (round-3 audit: 21 of 40 FORRT records; the title stays whole in the claim)
    tries = []
    with_title = lambda room: [f"{h}{att_t}{' by ' + rep if rep else ''} reports \"{fit_words(w, room)}\", {coded} ({how})." for h in heads]
    no_title = lambda room: [f"{bare} reports \"{fit_words(w, room)}\", {coded} ({how}; the title is in the claim)."]
    # the title, whole or its main part, says what the study was about; without it a first line can say nothing of the subject
    # ("A replication of Vosgerau 2010 ... reports 'we were unable to replicate previous results'"). Words cut short lost the
    # point more often (round-3 audit: 21 of 40), so the title gives way before the words go below 140 characters
    rooms = (None,) if whole_only else (None, 200, 140, 100, 70, 50)    # 0.8.1 (L-forrt-32): a mixed result whole or not at all
    for room in [r for r in (None, 200, 140) if r in rooms]:
        tries += with_title(room)
    for room in [r for r in (None, 200) if r in rooms]:
        tries += no_title(room)
    for room in [r for r in (100, 70) if r in rooms]:
        tries += with_title(room)
    for room in [r for r in (140, 100, 70, 50) if r in rooms]:
        tries += no_title(room)
    for room in rooms:                               # a long note telling reports apart leaves no room for that phrase
        tries.append(f"{bare} reports \"{fit_words(w, room)}\", {coded} ({how}).")
    return tries


def map_flora_row(row: dict, *, retrieved: str, added: str, release: dict, fred_pairs: set,
                  fields: dict | None = None, note: str | None = None, kinds: dict | None = None,
                  shared: dict | None = None) -> tuple[dict | None, str | None]:
    """NOTE, when given, names what tells this report apart from another FLoRA report on the same paper (its title's
    own words, or its DOI): two records must never share a sentence."""
    fid = text(row.get("id"))
    if not fid:
        return None, "no FLoRA ID"
    if fred_keys(row) & fred_pairs:
        return None, "already in FReD, which states each effect: the FReD records stand for this pair"
    kind = (text(row.get("type")) or "").lower()
    year_o, year_r = whole(row.get("year_o")), whole(row.get("year_r"))
    title = full_title(text(row.get("title_o")), text(row.get("bibtex_ref_o")))
    if not title:
        return None, "no title for the original study, so the claim would have to be guessed"
    if not year_r:
        return None, "no year for the report"
    orig, rep = apa_authors(row.get("apa_ref_o"), year_o), apa_authors(row.get("apa_ref_r"), year_r)
    doi_o, doi_r = first_doi(row.get("doi_o")), first_doi(row.get("doi_r"))
    url_o, url_r = first_url(row.get("url_o")), first_url(row.get("url_r"))
    # mapper 0.4 (Day 7 review, format answer 3): a DOI alone does not make a report a peer-reviewed paper (FLORA-000308
    # is "Unpublished", FLORA-001002 a thesis); the reference and OpenAlex's type for the report decide
    is_pub, pub_why = peer_reviewed(doi_r, text(row.get("oa_work_id_r")), text(row.get("apa_ref_r")), kinds)
    how = ("published " if is_pub else "") + kind + (" report, not peer reviewed" if not is_pub else "")
    if note:
        how += f": {note}"
    degree, out = None, []
    if kind == "replication":
        outcome = (text(row.get("outcome")) or "").lower()
        if outcome not in TAKEN:
            return None, NOT_TAKEN.get(outcome, f"outcome not coded ({outcome or 'empty'})")
        mixed = outcome == "mixed"
        failure, counts = "failed_replication", ("unclear" if mixed else "yes")   # FORRT mapper 0.6
        if TITLE_AGAINST.search(title or ""):
            return None, HELD_TITLE_AGAINST
        degree = "partial" if mixed else None
        if not mixed and (quoted(row.get("outcome_quote"), row.get("outcome_quote_source")) or "") and \
                says_opposite(text(row.get("outcome_quote"))):
            degree = "contradicted"       # format answer 1: VAL-000385 "biases were consistently in the opposite direction"
        words = own_words(row, shared)
        # FORRT mapper 0.8 (round-3 audit, L-forrt-16 and L-forrt-8): the replication's own words lead the first line; they say
        # what was retested and what was found (FLORA-001037 retested only the behavioural study; FLORA-002415 found the
        # association the original had not). The title is whole, or its main part, or left to the claim: a cut title lost the
        # point (cut_headline; "Voluntary Muscle Relaxation Can…"). A failure with none of the replication's words is held.
        attempt, part = replication_kind(text(row.get("title_r")))
        tries = quote_tries(title, orig, rep, attempt, words, f"which the FLoRA replication database codes as {outcome}", how,
                            part=part, whole_only=mixed)
        if mixed:
            att = f"{attempt} of its {part}" if part else attempt
            tries += [f"\"{title.rstrip('.')}\"{' (' + orig + ')' if orig else ''}: {att}{' by ' + rep if rep else ''} had a "
                      f"mixed result, as the FLoRA replication database codes it ({how}).",
                      f"A study{' by ' + orig if orig else ''}: {att}{' by ' + rep if rep else ''} had a mixed result, "
                      f"as the FLoRA replication database codes it ({how}; the title is in the claim)."]
        elif not words:
            return None, HELD_FLORA_NO_WORDS
        out.append(f"The FLoRA replication database codes the outcome as {outcome}.")
        if not words and own_words(row):          # words FLoRA gives for several original papers
            out.append(f"FLoRA gives the same words for {shared.get(own_words(row), 0)} original studies of this report, so they "
                       "are not shown as this study's result.")
        else:
            q = quoted(row.get("outcome_quote"), row.get("outcome_quote_source"))
            if q:
                out.append(q)
    elif kind == "reproduction":
        comp = (text(row.get("outcome_computation")) or "").lower()
        rob = (text(row.get("outcome_robustness")) or "").lower()
        failure = "failed_reproduction"
        if rob == "robustness challenges":
            # FORRT mapper 0.8 (round-3 audit, FLORA-002775, L-forrt-19): FLoRA's category says robustness checks challenged
            # results, not that the conclusions failed (the authors: "the results in the original paper are robust ... However,
            # some of the original results that explain the underlying mechanisms are sensitive"); unclear, as a mixed result is
            counts, degree = "unclear", "unstable"
            what = "robustness checks challenged its results"
        elif comp == "computational issues":
            counts = "no" if rob == "robust" else "unclear"
            # 0.8.1 (L-forrt-29): FLoRA's category names a kind of problem, not its size ("Of 32 claims, 30 were explicitly
            # stated to have reproduced"); "did not give the reported results" said more
            what = ("re-running the original data or code met computational issues, and the conclusions held up"
                    if rob == "robust" else "re-running the original data or code met computational issues")
        elif comp == "technical failure":
            return None, "the reproduction could not be run (technical failure): it says nothing about the claim or the results"
        else:
            return None, f"the reproduction's authors report no failure (computation: {comp or 'not coded'}; robustness: {rob or 'not coded'})"
        # FORRT mapper 0.8 (L-forrt-17): the category is FLoRA's coding, not "as its authors report"
        # the category says what was found; a quote picked from a reproduction report could read the other way ("We are happy to
        # report that the reproduction was largely successful" for "computational issues"), so it stays in the outcome
        tries = [f"\"{title.rstrip('.')}\"{' (' + orig + ')' if orig else ''}: {what}, in a reproduction"
                  f"{' by ' + rep if rep else ''}, as the FLoRA replication database codes it ({how}).",
                  f"A study{' by ' + orig if orig else ''}: {what}, in a reproduction{' by ' + rep if rep else ''}, "
                  f"as the FLoRA replication database codes it ({how}; the title is in the claim)."]
        out.append(f"Computational reproducibility, as the FLoRA replication database codes it: {comp or 'not coded'}. "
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
    if kind == "replication":                 # 0.8.1 (L-forrt-30): the kind of replication its own title says
        att, part = replication_kind(text(row.get("title_r")))
        bits = [att[2].upper() + att[3:] + (f" of the original study's {part}." if part else " of the original study.")]
    else:
        bits = ["Reproduction (the original data, analysed again) of the original study."]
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
    # FORRT mapper 0.8 (L-forrt-16): "the central finding" named the whole paper when one study or one measure was retested
    claim = (f"The original study's finding that the replication retested holds (\"{title.rstrip('.')}\"{', ' + orig if orig else ''})."
             if kind == "replication" else
             f"The original study's results hold when its data are analysed again (\"{title.rstrip('.')}\"{', ' + orig if orig else ''}).")
    rid = nrr.id_make(flora_number(fid))
    rec = {
        "format_version": "0.1", "id": rid, "url": nrr.URL_PREFIX + rid, "version": 1, "status": "active",
        "record_licence": "CC-BY-4.0", "summary": summary, "claim": claim,
        "tested_on": {"description": "The replication's own sample (FLoRA does not give its size)" if kind == "replication"
                      else "The original study's data, analysed again"},
        "method": {"description": " ".join(bits), "design": kind},
        "outcome": {"description": " ".join(out)}, "failure_type": failure,
    }
    if degree:
        rec["failure_degree"], rec["failure_degree_by"] = degree, "source"
    rec |= {"counts_against_claim": counts, "transferability": {"scope": "unknown", "does_not_apply_when": None},
            "confidence_tier": "published" if is_pub else "registry"}
    # FLoRA has no field. It is taken from FReD's discipline for the same original paper, or else from OpenAlex's
    # classification of the original paper, and the record says which (format rule 1: nothing unsourced).
    fld, fld_from = None, None
    if fields:
        for key in (("doi", (doi_o or "").lower()), ("openalex", text(row.get("oa_work_id_o")) or "")):
            if key in fields:
                fld, fld_from = fields[key]
                break
    if fld:
        rec["field"] = fld
    rec["tags"] = [kind]
    if links:
        rec["links"] = links
    rec["source"] = {
        "name": FLORA_NAME, "record_id": fid, "url": release.get("url") or "https://doi.org/10.5281/zenodo.24477135",
        "licence": SOURCE_LICENCE, "retrieved": retrieved,
        "changes": (f"Rewritten into this format by the {MAPPER}: claim names the original paper by its title (FLoRA holds no "
                    "description of the effect); summary sentence written by DeepFind; tier set by DeepFind "
                    f"({'published' if is_pub else 'registry'}: {pub_why})"
                    + (f"; field from {fld_from}" if fld else "")
                    + ("; the authors' words quoted as FLoRA records them" if len(out) > 1 else "")
                    + (f". FLoRA release {release.get('version')} ({release.get('doi')})." if release.get("version") else ".")),
        "original_labels": labels,
    }
    rec |= {"origin": "import", "depositor": {"kind": "import", "name": "DeepFind"}, "performed_by": "humans",
            "dates": {"added": added, "result": str(year_r)}}
    rec["content_hash"] = nrr.content_hash(rec)
    return rec, None


def field_lookup(fred_rows: list, openalex: dict | None) -> dict:
    """Where a field can come from when the row has none: FReD's discipline for the same original paper (by DOI), when
    FReD gives that paper one discipline only; else OpenAlex's subfield of the paper's primary topic (OpenAlex's own
    classification, CC0), found by its OpenAlex ID or its DOI. Values: (field, where it came from)."""
    out, seen = {}, {}
    for r in fred_rows:
        d, f = (first_doi(r.get("doi_o")) or "").lower(), field_name(r.get("discipline"))
        if d and f:
            seen.setdefault(d, set()).add(f)
    for d, fs in seen.items():
        if len(fs) == 1:
            out[("doi", d)] = (next(iter(fs)), "FReD's discipline for the same original paper")
    for w in (openalex or {}).get("works", {}).values():
        sub = w.get("subfield")
        if not sub:
            continue
        why = f"OpenAlex's classification of the original paper ({w['id']}: primary topic's subfield)"
        if w.get("id"):
            out.setdefault(("openalex", w["id"]), (sub, why))
        if w.get("doi"):
            out.setdefault(("doi", w["doi"].lower()), (sub, why))
    return out
