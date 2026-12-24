"""The issued records with known problems: every class a read or an audit has found, measured on all issued records, for
the record store's `known-problems.json` (5 Dec 2026, Web: "go"; the first item of the fix round after the fifth blind
read and the lesson audit, `claude/loop/lesson-audit.md` in the Deepfind.com project).

Each class is a check on the issued record and, where it needs them, the registry entry it was made from and the run's
other trials. Mechanical classes (a cut shown by "…", a quote that is not the registry's words, a claim that says the
trial measured only safety) are exact. Classes that need judgement (a stop that rests on another trial of the same drug,
a result shown for another outcome) are flagged by a scan and read before each record's version 2; the file says which.

  python -I review/known_problems.py --store <deepfind-records checkout> --run <decrypted run dir> --out known-problems.json

Prints counts and IDs only, never record text.
"""
import argparse
import collections
import gzip
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ctgov import mapper  # noqa: E402  the mapper's own outcome tests, so the class and the claim agree

ELL = "…"
CLASSES = collections.OrderedDict()


def cls(key, lesson, kind, says, answer=None):
    """kind: "exact" (a check that cannot be wrong about what it finds) or "flagged" (read before version 2). answer: what
    the format's own rule gives for `counts_against_claim` where the class says the record's "yes" is wrong (sixth blind
    read, A-90: a reader of one record could not learn that the store itself calls its answer wrong)."""
    def deco(f):
        CLASSES[key] = dict(check=f, lesson=lesson, kind=kind, says=says, answer=answer)
        return f
    return deco


def why(r):
    return (r["source"].get("original_labels") or {}).get("whyStopped") or ""


def quote(r):
    m = re.search(r'reason given: "([^"]*)"', r["summary"])
    return m.group(1) if m else None


def measure(r):
    m = re.search(r", measuring (.+?), was ", r["summary"])
    # mapper 0.13 adds " (one of N primary outcomes)", which is DeepFind's note, not the measure's words
    return re.sub(r" \(one of \d+ primary outcomes\)$", "", m.group(1)) if m else None


def title(r):
    m = re.search(r'trial, "(.*?)"(?: \(|,)', r["summary"])
    return m.group(1) if m else None


def claim_kind(c):
    if " can be used safely" in c:
        return "safety"
    if " shows a benefit" in c or " meets this" in c:
        return "efficacy"
    return "other"


def norm_text(t):
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


class Ctx:
    """The run's registry entries, {NCT: study}, for the classes that read a record's own entry."""
    def __init__(self, studies):
        self.studies = studies


# A stop that names a regulator's demand or a market withdrawal rests on a decision beyond the trial (rimonabant, 2009).
REGULATOR = re.compile(r"(?i)(?:withdrawn|removed) from the market|market withdrawal|demands? (?:by|of) (?:certain )?(?:national )?"
                       r"health authorit|suspen\w+ (?:of )?(?:its |the )?(?:marketing|licen[cs]e|authori[sz]ation)|"
                       r"\b(?:EMEA|EMA|FDA)\b\W+(?:\w+\W+){0,4}(?:suspen|withdr)\w*")


# What a stop's own reason must say for it to rest on evidence beyond the trial (A-93, 6 Dec 2026: reading the registry
# entries showed that "terminated by the Sponsor", "decided to terminate" and "voluntarily terminated" say who stopped a
# trial, not on what, and that trials of one drug stopped alike were each stopped on their own data among the rest)
OTHER_STUDY = re.compile(r"(?i)\b(?:other|another|separate|parallel|sister|parent|related|companion|previous|preceding|earlier|"
                         r"lead|pivotal|core|main|phase (?:2|3|ii|iii)|global) (?:[A-Z]*\d[\w-]* )?(?:stud(?:y|ies)|trials?)\b|\bresults? (?:of|from|in) "
                         r"(?:the |a )?(?:\w+ ){0,2}(?:stud(?:y|ies)|trials?) (?:[A-Z]{2,}|\w*\d)")
OUTSIDE = re.compile(r"(?i)" + OTHER_STUDY.pattern[4:] + r"|\b(?:the |its |this )?(?:clinical |development )?program(?:me)?s? "
                     r"(?:was |were |has been |is )?(?:discontinu|terminat|stopp|halt|end|clos|cancel)\w*|\b(?:discontinu|terminat|"
                     r"stopp|halt|end|clos|cancel)\w* (?:of )?(?:the |its )?(?:entire |whole |clinical )?(?:development )?program(?:me)?\b"
                     r"|\bdevelopment of \S+(?: \S+)? (?:was |has been |is )?(?:discontinu|terminat|stopp|halt|end|cancel)\w*"
                     r"|\b(?:discontinu|terminat|stopp|halt|end|cancel)\w* (?:the )?(?:clinical )?development\b|\ball (?:ongoing |other |"
                     r"current )?(?:stud(?:y|ies)|trials)\b|\bacross (?:the )?(?:stud(?:y|ies)|trials)\b")


@cls("stop_may_rest_on_another_trial", "L-ctgov-62", "flagged",
     "Counts against its claim on a stop whose own reason names evidence or a decision beyond this trial: another or a "
     "parent trial, the programme or the drug's development being stopped, every trial of the drug, or a regulator's "
     "demand or a market withdrawal; or it extends earlier trials of the drug, stopped for lack of efficacy, and its "
     "reason names nothing of its own. The format says evidence from outside a trial never counts against its claim, so if "
     "the stop rests on such evidence the record's answer is unclear, not yes.", answer="unclear")
def c_programme(r, ctx):
    return outside_evidence(r, ctx) is not None


EXTENSION = re.compile(r"(?i)\b(?:open[- ]label extension|extension (?:study|trial|phase)|roll-?over|continuation (?:study|trial)|"
                       r"(?:who|that) (?:have |had )?completed (?:a |the |an )?(?:previous|prior|parent|earlier|preceding|"
                       r"lead-in|core)\b|completed (?:previous|prior|earlier) [\w-]+ stud)")


# 23 Dec 2026 (L-writer-9): a randomised trial with its own later extension phase is not an extension of another trial.
# NCT02956486 ("24 Month Study With an Open-Label Extension Phase") and NCT03289143 ("An optional 96-week open-label
# extension period was available to participants who completed the double-blind treatment period") stopped on their own
# placebo-controlled part.
OWN_EXTENSION = re.compile(r"(?i)\b(?:with|and|plus|followed by|optional|consists? of)\b[^.;]{0,60}\bextension(?: \(\w+\))? (?:phase|period|part)\b")
EARLIER_TRIAL = re.compile(r"(?i)\b(?:extension|roll-?over|continuation) (?:study|trial)\b|\bcompleted (?:participation in )?(?:a |the |an )?"
                           r"(?:[\w./-]+ ){0,4}(?:study|studies|trials?)\b")


def extension_stopped_for_efficacy(r, ctx) -> bool:
    """An extension of earlier trials stopped for lack of efficacy: its verdict on efficacy rests on the parent trials
    (A-92: DF000000009507, basiliximab maintenance "in subjects who completed previous basiliximab studies")."""
    s = (ctx.studies.get(r["source"]["record_id"]) or {}).get("protocolSection", {})
    text = " ".join([s.get("identificationModule", {}).get(k) or "" for k in ("briefTitle", "officialTitle")] +
                    [s.get("descriptionModule", {}).get("briefSummary") or ""])
    if OWN_EXTENSION.search(text) and not EARLIER_TRIAL.search(text) and \
            ((s.get("designModule") or {}).get("designInfo") or {}).get("allocation") == "RANDOMIZED":
        return False
    return "Negative" in (r.get("stop_reasons") or []) and bool(EXTENSION.search(text))


def _list(ncts, most=2):
    ncts = sorted(ncts)
    return ", ".join(ncts[:most]) + (f" and {len(ncts) - most} more" if len(ncts) > most else "")


OWN_EVIDENCE = re.compile(r"(?i)\b(?:data|results?|analys[ie]s|findings?|efficacy|observations?)\s+(?:from|of|in|within)\s+"
                          r"(?:this|the present|the current|our)\s+(?:study|trial)\b|\b(?:this|the present|the current|our)\s+"
                          r"(?:study|trial)(?:'s)?\s+(?:own\s+)?(?:data|results?|interim|analys[ie]s|findings?)\b"
                          # A-93: the trial's own committee, analysis, data, part or people
                          r"|\b(?:DMC|DSMB|DSMC|IDMC|iDMC|data (?:and safety )?monitoring (?:committee|board))\b|\binterim (?:analys[ie]s|"
                          r"evaluation|review|look|data)\b|\bdata collected\b|\bin (?:the|this) (?:study|trial)\b|\b(?:the|these) "
                          r"(?:subjects|patients|participants)\b|\bthe first \w+ (?:patients|subjects|participants)\b|\bpatients? "
                          r"enrolled\b|\bpart (?:[1-9]|[ivx]+|[a-c])\b")


def own_names(study) -> list:
    """the trial's own acronym and its sponsor's study codes: a reason naming them names this trial (A-93: PASSPORT,
    251PP301, B7911002 were read as other studies)"""
    im = ((study or {}).get("protocolSection") or {}).get("identificationModule") or {}
    out = [im.get("acronym") or "", (im.get("orgStudyIdInfo") or {}).get("id") or ""]
    out += [x.get("id") or "" for x in im.get("secondaryIdInfos") or []]
    return [x for x in out if len(x) >= 4]


# Web, 6 Dec 2026 ("Trial's own unless it says otherwise"): a stop that names the programme, the drug's development, every
# trial or a regulator is outside evidence unless the reason shows this trial's own committee, analysis or data; its
# people alone ("cardiac toxicities in the subjects", NCT00277316) do not show whose data the decision rested on
OWN_PEOPLE = re.compile(r"(?i)\b(?:the|these) (?:subjects|patients|participants)\b|\bthe first \w+ (?:patients|subjects|"
                        r"participants)\b|\bpatients? enrolled\b")


def _own_beyond_people(w: str) -> bool:
    return any(not OWN_PEOPLE.fullmatch(m.group(0)) for m in OWN_EVIDENCE.finditer(w))


# mapper 0.13.4 (A-114, Web 11 Dec 2026): a stop reason that sends the reader to the Detailed Description ("(See Detailed
# Description)", "Please see Detailed Description for termination reason.") is read with the part of it that gives the
# stop: the paragraphs that name it, and the paragraph before one that begins by pointing back to it ("For this reason")
POINTS_TO_DESCRIPTION = re.compile(r"(?i)\bsee\b[^.;]{0,25}\b(?:detailed|study)?\s*description\b|\bsee (?:the )?details below\b"
                                   r"|\bsee below\b")
STOP_WORDS = re.compile(r"(?i)\b(?:terminat|discontinu|stopp|halt|clos(?:e|ed|ing|ure)\b|withdr|cancel|ended\b|end (?:the|its)\b)")
BACK_REFERENCE = re.compile(r"(?i)^\s*(?:for this reason|for these reasons|therefore|as a result|consequently|thus|hence|"
                            r"accordingly)\b")


def described_stop(study) -> str:
    """the Detailed Description's paragraphs that give the stop, joined; empty when none names it"""
    dd = (((study or {}).get("protocolSection") or {}).get("descriptionModule") or {}).get("detailedDescription") or ""
    paras = [x.strip() for x in re.split(r"\n\s*\n", dd) if x.strip()]
    keep = []
    for i, x in enumerate(paras):
        if STOP_WORDS.search(x):
            if BACK_REFERENCE.search(x) and i and paras[i - 1] not in keep:
                keep.append(paras[i - 1])
            keep.append(x)
    return " ".join(keep)


def stop_text(r, study=None) -> tuple[str, bool]:
    """the stop's own reason, and with it the Detailed Description's account of the stop when the reason points there"""
    w = why(r)
    if POINTS_TO_DESCRIPTION.search(w):
        d = described_stop(study)
        if d:
            return w + " " + d, True
    return w, False


def stated_outside(r, study=None):
    """Mapper 0.13.1 (A-93): the evidence beyond the trial that a stop counting against its claim names in its own reason
    (another or a parent study, the programme or the drug's development stopped, every trial of the drug, a regulator's
    demand or a market withdrawal), as a clause for the record's outcome; None when its reason names no such thing or
    names this trial's own committee, analysis, data, part or people. Only what the reason says: 0.13 also read the
    registry's other entries (trials of the drug stopped alike, the same organisation's trials, extensions) and A-93 found
    14 of the 47 issued records it moved rested on their own data and 21 named each other, so the evidence counted
    nowhere."""
    if r.get("counts_against_claim") != "yes":
        return None
    w, described = stop_text(r, study)
    m = OUTSIDE.search(w) or REGULATOR.search(w)
    if not m:
        return None
    named_other = OTHER_STUDY.search(w) and not any(n.lower() in w.lower() for n in own_names(study))
    own = _own_beyond_people(w) if not OTHER_STUDY.search(w) else OWN_EVIDENCE.search(w)
    if not named_other and (own or any(n.lower() in w.lower() for n in own_names(study))):
        return None
    if described and m.start() >= len(why(r)):
        return (f"its stop reason sends the reader to the registry's Detailed Description, which names evidence or a "
                f"decision beyond this trial (\"{m.group(0).strip()}\")")
    return f"its stop reason names evidence or a decision beyond this trial (\"{m.group(0).strip()}\")"


def outside_evidence(r, ctx):
    """The class's reading: what the stop's own reason names (stated_outside), and an extension of earlier trials
    stopped for lack of efficacy whose reason names nothing of its own (flagged, to be read: whether the drug works may
    have been judged in the parent trials, A-92)."""
    study = ctx.studies.get(r["source"]["record_id"]) if ctx else None
    s = stated_outside(r, study)
    if s:
        return s
    if r.get("counts_against_claim") == "yes" and extension_stopped_for_efficacy(r, ctx) and not OWN_EVIDENCE.search(why(r)) \
            and not any(n.lower() in why(r).lower() for n in own_names(study)):     # GRADUATE I names itself, WN29922
        return ("it continues earlier trials of the drug for people who completed them, so whether the drug works may "
                "have been judged in those trials")
    return None


SAFETY_ONLY_NOTE = re.compile(r"primary outcomes measure only (?:safety and drug levels in the body|safety|drug levels in the body)")


def efficacy_measures(study) -> list:
    """the trial's registered outcomes, primary and secondary, that are about whether it works, by the mapper's own tests"""
    om = (study or {}).get("protocolSection", {}).get("outcomesModule", {})
    ms = [o.get("measure") or "" for k in ("primaryOutcomes", "secondaryOutcomes") for o in om.get(k, [])]
    return [m for m in ms if m and not mapper._is_safety(m) and not mapper._is_pk(m)]


@cls("efficacy_claim_on_a_safety_only_trial", "L-ctgov-63", "flagged",
     "Counts an efficacy stop against a trial that registered no outcome about whether the drug works, primary or "
     "secondary (only safety or drug levels): nothing it was registered to measure could show it, so the judgment behind "
     "its stop may rest on another study (an extension's parent study, the programme) or on what its own investigators "
     "saw. The format says evidence from outside a trial never counts against its claim, so if the stop rests on another "
     "study the record's answer is unclear, not yes.", answer="unclear")
def c_safety_only(r, ctx):
    # A-91 follow-up, 6 Dec 2026: 12 of the first 15 registered efficacy as a secondary outcome (response rate, PFS,
    # DAS28), so their stop may rest on their own result; only a trial with no efficacy measure at all is in this class
    return (r["counts_against_claim"] == "yes" and bool(SAFETY_ONLY_NOTE.search(r["claim"]))
            and not efficacy_measures(ctx.studies.get(r["source"]["record_id"])))


@cls("posted_result_for_another_outcome", "L-ctgov-65", "flagged",
     "Shows a posted result for a different outcome than the one its claim names (for a safety claim, an efficacy "
     "result), which a reader may take as the result for the claim.")
def c_other_outcome(r, ctx):
    o = r["outcome"]["description"]
    m = re.search(r'Posted result for the first primary outcome(?:, which is not the outcome the claim names)? \("([^"]*)"', o)
    if not m:
        return False
    posted = m.group(1).strip().rstrip(".").lower()
    if "which is not the outcome the claim names" in o:      # mapper 0.13 says so itself
        return False
    if claim_kind(r["claim"]) == "safety":
        return not re.search(r"(?i)adverse|toxicit|safety|side effect|tolerab|dose-limiting|DLT|death|mortality|laboratory|vital", posted)
    mc = re.search(r"primary outcome: (.+?)(?: \(and \d+ more primary outcomes?\))?\.?$", r["claim"])
    if not mc:
        return False
    named = mc.group(1).strip().rstrip(".").strip('"').lower()
    return not (posted.startswith(named[:40]) or named.startswith(posted[:40]))


@cls("harm_read_as_lack_of_efficacy_only", "L-ctgov-55", "flagged",
     "Its stop reason names harm as well as a lack of effect, but the record reads it as lack of efficacy only, so a "
     "search for safety stops misses it.")
def c_harm(r, ctx):
    w = why(r)
    harm = re.search(r"(?i)toxicit|adverse|side[- ]effect|tolerab|safety (?:concern|issue|signal)|death|\bdied\b|serious|intoleran", w)
    denied = re.search(r"(?i)\bno (?:new |serious |significant |major )?(?:safety|adverse|toxicit|side)|not (?:due to|related to|because "
                       r"of|based on) (?:safety|toxicit)|without (?:safety|toxicit)|no .{0,30}safety (?:concern|issue|signal)", w)
    eff = re.search(r"(?i)efficac|futil|benefit|did not (?:meet|reach|achieve|show|demonstrate)|no (?:significant )?(?:improvement|"
                    r"response|effect)|ineffective|not effective", w)
    return r["counts_against_claim"] == "yes" and bool(harm and not denied and eff) and set(r["stop_reasons"]) == {"Negative"}


@cls("comparison_read_as_test_against_nothing", "L-ctgov-7", "flagged",
     "A randomised comparison of treatments with no placebo or untreated arm, read as if one treatment were tested "
     "against nothing.")
def c_head_to_head(r, ctx):
    if ", compared with " in r["claim"]:                  # mapper 0.13 names what it was compared with
        return False
    s = ctx.studies.get(r["source"]["record_id"]) or {}
    dm = s.get("protocolSection", {}).get("designModule", {}).get("designInfo") or {}
    if dm.get("allocation") != "RANDOMIZED" or dm.get("interventionModel") == "CROSSOVER":
        return False
    ai = s["protocolSection"].get("armsInterventionsModule", {})
    arms = ai.get("armGroups", [])
    if any(a.get("type") in ("PLACEBO_COMPARATOR", "SHAM_COMPARATOR", "NO_INTERVENTION") for a in arms):
        return False
    control = re.compile(r"(?i)placebo|sham|saline|vehicle|standard of care|usual care|control|observation|no intervention")
    sets = [{re.sub(r"^[A-Za-z ]+: ", "", n).strip().lower() for n in a.get("interventionNames", [])} for a in arms]
    sets = [x for x in sets if x and not any(control.search(n) for n in x)]
    if len(sets) < 2:
        return False
    return all(not (sets[i] & sets[j]) for i in range(len(sets)) for j in range(i + 1, len(sets)))


@cls("stop_reason_quote_cut", "L-ctgov-64", "exact",
     "The stop reason quoted in its first line is cut (marked …); words the reading rests on may be among those cut. "
     "The full reason is in the record's outcome and on its page.")
def c_quote_cut(r, ctx):
    q = quote(r)
    return bool(q and ELL in q)


@cls("stop_reason_quote_not_verbatim", "L-ctgov-59", "exact",
     "The stop reason in its first line is not the registry's words exactly (a character added inside the quotation "
     "marks).")
def c_not_verbatim(r, ctx):
    q, w = quote(r), why(r)
    if not q or not w:
        return False
    w2 = re.sub(r"\s+", " ", w).strip().replace('"', "'")
    return any(len(p.strip()) >= 3 and re.sub(r"\s+", " ", p).strip() not in w2 and re.sub(r"\s+", " ", p).strip().rstrip(".") not in w2
               for p in q.split(ELL))


@cls("measure_cut", "L-ctgov-64", "exact",
     "The outcome named in its first line is cut (marked …), so it may read as a different outcome; the registry "
     "entry gives it whole.")
def c_measure_cut(r, ctx):
    m = measure(r)
    return bool(m and ELL in m)


@cls("measure_cut_unmarked", "L-ctgov-46", "flagged",
     "The outcome named in its first line is shorter than the registry's with no mark of the cut, so it can read as a "
     "different outcome.")
def c_measure_silent(r, ctx):
    m = measure(r)
    s = ctx.studies.get(r["source"]["record_id"]) or {}
    po = s.get("protocolSection", {}).get("outcomesModule", {}).get("primaryOutcomes", [])
    if not m or not po or ELL in m or m.startswith(("only", "mainly")):
        return False
    m2 = m.rstrip(",").strip()
    alls = [p.get("measure", "").strip().rstrip(".") for p in po]
    return not any(a == m2 or (a.startswith(m2) and len(a) <= len(m2) + 1) for a in alls)


@cls("title_cut", "L-ctgov-64", "exact",
     "The trial's title quoted in its first line is cut (marked …).")
def c_title_cut(r, ctx):
    t = title(r)
    return bool(t and ELL in t)


def shows_results(text: str) -> bool:
    """The record shows the registry's posted numbers: the mapper's "Posted result", or a group's size beside its value,
    as the records a model writes give them ("lornoxicam -0.05 (n=93)", NCT01117948; L-writer-9)."""
    # a finished trial's record can also give the counts themselves ("valproate 25 of 153, placebo 29 of 160", NCT00071721)
    # or an effect with its p-value or interval, always introduced as the primary result (NCT00742417, NCT05063539)
    return "Posted result" in text or bool(re.search(r"-?\d[\d.,]* \(n=[\d,]+\)", text)) or bool(
        re.search(r"(?i)\bposted (?:co-)?primary (?:efficacy )?results?\b[^.]*:.{0,400}\d", text)) or bool(
        re.search(r"(?i)\bpublished paper reports the (?:\w+ )?primary (?:outcomes?|results?)\b.{0,400}\d", text))


@cls("posted_result_not_shown", "L-ctgov-19", "exact",
     "The registry holds posted results that the record does not show.")
def c_results(r, ctx):
    if not (r["source"].get("original_labels") or {}).get("hasResults") or shows_results(r["outcome"]["description"]):
        return False
    # mapper 0.13: only where the registry holds numbers to show (a primary outcome with participants analysed, or the
    # adverse-event table); an entry whose posted primary outcomes analysed nobody says so in the record
    rs = (ctx.studies.get(r["source"]["record_id"]) or {}).get("resultsSection") or {}
    oms = [o for o in (rs.get("outcomeMeasuresModule") or {}).get("outcomeMeasures") or [] if o.get("type") == "PRIMARY"]
    analysed = any(o.get("classes") and any(str(c.get("value") or "0").strip() not in ("0", "") for dd in (o.get("denoms") or [])[:1]
                                            for c in dd.get("counts") or []) for o in oms)
    ae = any(isinstance(g.get("seriousNumAtRisk"), int) and g["seriousNumAtRisk"] > 0
             for g in (rs.get("adverseEventsModule") or {}).get("eventGroups") or [])
    return analysed or (ae and claim_kind(r["claim"]) == "safety")


@cls("treatments_behind_and_n_more", "L-ctgov-20", "exact",
     "Its claim names some treatments and counts the rest (\"and N more\"); the one that changes the reading may be "
     "among those counted.")
def c_more(r, ctx):
    return bool(re.search(r"\(and \d+ more interventions?\)", r["claim"]))


@cls("groups_or_rows_hidden", "L-ctgov-51", "exact",
     "Its posted result shows some groups or rows and counts the rest; the one that carries the signal may be hidden.")
def c_groups(r, ctx):
    return bool(re.search(r"\(and \d+ more (?:groups?|rows?|categories)\)", r["outcome"]["description"] + r["summary"]))


@cls("phase_not_named", "L-ctgov-61", "exact",
     "Its first line says \"A trial\" where the registry gives the trial's phase.")
def c_phase(r, ctx):
    ph = [p for p in (r["source"].get("original_labels") or {}).get("phases") or [] if p != "NA"]
    return r["summary"].startswith(("A trial", "A withdrawn trial")) and bool(ph)


HARM_MEASURE = re.compile(r"(?i)adverse|toxicit|\bTEAEs?\b|side effects?|dose-limiting|\bDLTs?\b|tolerab|\bsafety\b|"
                          r"\bgrade [0-5](?:\s*(?:-|to|or)\s*[0-5])?\b")
OPERATION = re.compile(r"(?i)surg|resection|radiation|radiotherapy|irradiation|transplant|\boperation")
TOGETHER = re.compile(r"(?i)\bin combination\b|\bcombined with\b|\bco-?administ|\bgiven together\b|\bused together\b")


# 5 Dec 2026, the lesson audit's fix round: every open gold item names a scan for its own class, and three of the
# L-ctgov-45 classes (the gate's escapes, found by the blind audits A-65 and A-66) had none
@cls("harm_measure_as_an_outcome_met", "L-ctgov-45", "flagged",
     "The claim says a treatment 'meets' a primary outcome that measures harm or safety, or the trial measured mainly "
     "safety; a stop then says nothing about whether the treatment works.")
def c_harm_measure(r, ctx):
    c, s = r["claim"], r["summary"]
    if r.get("counts_against_claim") != "yes" or " meets this trial" not in c:
        return False
    m = re.search(r"primary outcome: (.+?)(?: \(and \d+ more primary outcomes?\))?\.?$", c)
    return bool(m and HARM_MEASURE.search(m.group(1))) or ", measuring mainly safety," in s or \
        ", measuring only safety," in s


@cls("operation_named_in_a_safety_claim", "L-ctgov-45", "flagged",
     "The safety claim names an operation or radiation as one of the treatments tested beside drugs, so a stop for the "
     "drugs' toxicity reads as the operation's.")
def c_operation(r, ctx):
    c = r["claim"]
    if r.get("counts_against_claim") != "yes" or " can be used safely" not in c:
        return False
    front = c.split(" can be used safely")[0].split('", ', 1)[-1].lower().split(", given with ")[0]   # mapper 0.13
    ops = [e for e in r.get("entities", []) if e.get("type") == "method" and OPERATION.search(e.get("name") or "")
           and (e.get("name") or "").lower() in front]
    drugs = [e for e in r.get("entities", []) if e.get("type") in ("drug", "biological") and
             (e.get("name") or "").lower() in front]
    # A-92: DF000000002038 tests the transplant alone; DF000000003687's stop names chemoradiotherapy's toxicity itself
    return bool(ops and drugs) and not OPERATION.search(why(r))


@cls("combination_read_as_separate_arms", "L-ctgov-45", "flagged",
     "The record says the treatments were given in arms of their own, but the registry describes them given together: "
     "what was tested is the combination.")
def c_combination(r, ctx):
    if "(each in arms of its own)" not in r["claim"]:
        return False
    s = ctx.studies.get(r["source"]["record_id"]) or {}
    ps = s.get("protocolSection", {})
    text = " ".join([ps.get("identificationModule", {}).get(k) or "" for k in ("briefTitle", "officialTitle")] +
                    [ps.get("descriptionModule", {}).get("briefSummary") or ""])
    return bool(TOGETHER.search(text))


SINGULAR = re.compile(r" (meets this|shows a benefit)")   # every singular verb the claim templates use (A-95, 6 Dec 2026:
                                                          # " shows a benefit" was missed, so five records went unlisted)


@cls("two_treatments_read_as_one", "L-ctgov-61", "exact",
     "The claim joins two treatments with a singular verb (\"X and Y meets\", \"X and Y shows\"), so it can read as one "
     "combined treatment or as each on its own; the registry's arms say which was given.")
def c_plural(r, ctx):
    c = r["claim"]
    m = SINGULAR.search(c)
    if not m:
        return False
    fs = c[:m.start()].split('", ', 1)[-1]
    if fs.startswith("the combination of ") or "(each in arms of its own)" in fs:   # mapper 0.13 says which
        return False
    fs = re.sub(r'^in its arm "[^"]*", ', "", fs)                                          # mapper 0.13's cohort scope
    fs = re.sub(r'"[^"]*"', "X", fs.split(" added to ")[0].split(", compared with ")[0])   # a quoted name is one name
    return bool(re.search(r" and |, ", fs))


@cls("registry_entry_named_in_the_sentence", "L-ctgov-61", "exact",
     "The first line ends with the registry entry's number in brackets, \"(registry entry NCT...)\", which belongs in "
     "the source field, not in the sentence.")
def c_entry_tail(r, ctx):
    return "(registry entry NCT" in r["summary"]


@cls("one_measure_of_several_named_alone", "L-ctgov-64", "exact",
     "The first line names one of the trial's several primary outcomes as what it measured, without saying there are "
     "others; for a safety claim the outcome left out may be the safety one (the registry lists them all).")
def c_one_of_several(r, ctx):
    m = measure(r)
    s = ctx.studies.get(r["source"]["record_id"]) or {}
    po = s.get("protocolSection", {}).get("outcomesModule", {}).get("primaryOutcomes", [])
    return (bool(m) and len(po) > 1 and not m.startswith(("only", "mainly")) and "more primary outcome" not in r["summary"]
            and not re.search(r"\(one of \d+ primary outcomes\)", r["summary"]))


@cls("stop_of_one_cohort_read_as_the_trial", "L-ctgov-44", "flagged",
     "Its stop covered one cohort or part of the trial, and the record reads it as the whole trial's.")
def c_one_cohort(r, ctx):
    # first read by a person (DF000000010477); mapper 0.13 scopes the claim to the arm ("in its arm ...")
    return (r.get("counts_against_claim") == "yes" and 'in its arm "' not in r["claim"]
            and bool(mapper.PART_FAILED.search(why(r))))


SHARED = collections.Counter()


@cls("two_records_share_a_claim", "L-ctgov-61", "exact",
     "Two records state the same claim word for word, so a reader cannot tell them apart by it.")
def c_shared_claim(r, ctx):
    return SHARED[r["claim"]] > 1


NAMED = {  # findings read by a person, a blind read or the gate that no scan above covers: (lesson, IDs, says)
    # the gate under brief v5.2, 6 Dec 2026: the posted group carries the starting dose, every patient's dose was raised
    "posted_group_named_by_its_starting_dose": ("L-ctgov-74", ["DF000000012611"],
        "Its posted result names the group as the registry does (\"Desipramine HCl 25 mg\"), but every patient started at "
        "25 mg and the dose was raised weekly over 6 weeks, up to 450 mg or the most each could take, so the result is "
        "not for a 25 mg dose.", "read by the model check", None),
    # Web, 6 Dec 2026 ("Trial's own unless it says otherwise"): blind read A-93 had withdrawn this listing; Web's rule
    # lists it again, by name, since a scan never overturns a reading (main(): withdrawn pairs stay out of scan classes)
    "stop_names_the_drugs_development_stopped": ("L-ctgov-62", ["DF000000001747"],
        "Counts against its claim on a stop whose reason says the drug's development was stopped (\"Development of XL999 "
        "was stopped due to cardiac toxicities in the subjects\"): a decision beyond this trial. DeepFind reads such a stop "
        "as outside evidence unless the reason names this trial's own committee, analysis or data (6 Dec 2026), and the "
        "format says evidence from outside a trial never counts against its claim, so the record's answer is unclear, "
        "not yes.", "read by a person or a blind read", "unclear"),
    # the gate under brief v5.1 held these on grounds brief v5.2 did not change, and v5.2 passed them: the hold stands
    # (L-ctgov-74)
    "how_the_treatment_was_given_not_said": ("L-ctgov-74", ["DF000000014454"],
        "The claim names the treatment as \"V404 (Methotrexate)\" and the record never says it was a sustained-release "
        "methotrexate implant placed in the eye (the registry's arms: \"Sustained intravitreal delivery of methotrexate "
        "(0.6 mg)\" and \"(2.3 mg)\"), so its safety stop can read as one about methotrexate however it is given.",
        "read by the model check", None),
    "pilot_with_no_bar_read_as_failing_its_outcome": ("L-ctgov-74", ["DF000000014842"],
        "Counts against its claim on the stop reason \"Unfavorable results\" alone, in a single-group pilot with no "
        "comparator that posted no results: the registry does not say which result was unfavourable, so the record cannot "
        "show that the allograft failed on the range of movement its claim names: the record's answer is unclear, not yes.",
        "read by the model check", "unclear"),
    # blind reads A-94 and A-95, 6 Dec 2026: what the version-2 candidates were held for, in records the scans miss
    "background_drugs_named_as_tested": ("L-ctgov-75", ["DF000000012514"],
        "The claim names abiraterone acetate, BEZ235 and prednisone as what \"can be used safely as tested\", but the "
        "registry's arm escalated BEZ235 on fixed standard doses of abiraterone and prednisone (\"to determine the maximum "
        "tolerated dose (MTD) of BEZ235 given in combination with continuous fixed doses of Abiraterone Acetate and "
        "prednisone\"), so the dose-limiting toxicities its stop reason names bear on BEZ235 added to them, not on each "
        "drug.", "read by a person or a blind read", None),
    "supportive_drug_named_and_sequence_read_as_together": ("L-ctgov-75", ["DF000000006791"],
        "The claim names pegfilgrastim (a G-CSF, by the registry's other names for it) among what \"can be used safely as "
        "tested\" and calls the regimen a combination; the registry's arm gave doxorubicin and cyclophosphamide in cycles "
        "1 to 4, then paclitaxel and gemcitabine in cycles 5 to 8, with bevacizumab from cycle 5, and the reason given for "
        "this record's version 2 says the treatments were given together.", "read by a person or a blind read", None),
    # A-114 (a clinical-trials specialist with the registry entries open, 8 Dec 2026), read again against the registry on
    # 11 Dec 2026 (Web, 10 Dec: unclear, as recommended): the stop reason sends the reader to the Detailed Description,
    # which names the drug's development ended, the decision DF000000001747's class reads as outside evidence
    "stop_points_to_the_drugs_development_ended": ("L-ctgov-62", ["DF000000011835", "DF000000012223", "DF000000012320"],
        "Counts against its claim on a stop reason about potential liver safety concerns that sends the reader to the "
        "registry's Detailed Description (\"See Detailed Description\"), which says that, on balance, the benefits of "
        "fasiglifam (TAK-875) did not outweigh its potential risks and that Takeda decided to end the drug's development: "
        "a decision beyond this trial, naming no committee, analysis or data of its own. DeepFind reads such a stop as "
        "outside evidence unless the reason names this trial's own committee, analysis or data (6 Dec 2026), and the "
        "format says evidence from outside a trial never counts against its claim, so the record's answer is unclear, "
        "not yes.", "read by a person or a blind read", "unclear"),
    # A-114 (8 Dec 2026): the fault background_drugs_named_as_tested lists for DF000000012514, in four more records
    "dose_escalated_for_one_of_the_drugs_named": ("L-ctgov-75", ["DF000000007858", "DF000000010671", "DF000000015909",
                                                         "DF000000019304"],
        "The claim names together drugs the trial gave together while it searched for the dose of only one of them (a "
        "dose-escalation design, by the registry's title, summary or arms), so the stop speaks to that drug given with "
        "the others, not to each drug the claim names on its own; a search by any of the other drugs' names lists this "
        "record among its attempts.", "read by a person or a blind read", None),
    "posted_zeros_beside_a_toxicity_stop": ("L-ctgov-75", ["DF000000015230"],
        "The posted result shown is the phase I count of dose-limiting toxicities, 0 at each of four doses (the registry's "
        "second primary outcome, the first about safety), beside a stop for \"Interim analysis - toxicity\": a reader can "
        "take the zeros as no toxicity, which the stop reason contradicts; the zeros count dose-limiting toxicities in the "
        "phase I dose finding only.", "read by a person or a blind read", None),
}


def load_run(run):
    studies = {}
    for line in gzip.open(os.path.join(run, "ctgov", "studies.jsonl.gz"), "rt"):
        s = json.loads(line)
        studies[s["protocolSection"]["identificationModule"]["nctId"]] = s
    return studies


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--withdrawn", default=os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                        "known-problems-withdrawn.json"))
    a = ap.parse_args()
    issued = []
    for root, _, files in os.walk(os.path.join(a.store, "records")):
        for f in files:
            if f.endswith(".json"):
                issued.append(json.load(open(os.path.join(root, f), encoding="utf-8")))
    issued.sort(key=lambda r: r["id"])
    ctx = Ctx(load_run(a.run))
    SHARED.update(r["claim"] for r in issued if r["source"].get("record_id", "").startswith("NCT"))
    # 20 Dec 2026, step 3: every class is a check on a ClinicalTrials.gov record and its registry entry; a record of another
    # source is counted as issued and checked by none of them (the first Null Registry issue stopped here: "the run holds no
    # registry entry for 30 issued records")
    trials = [r for r in issued if r["source"]["name"] == "ClinicalTrials.gov"]
    missing = [r["id"] for r in trials if r["source"]["record_id"] not in ctx.studies]
    if missing:
        sys.exit(f"the run holds no registry entry for {len(missing)} issued records: {missing[:5]}")
    # a listing a reading withdrew stays out of its scan class: a scan never overturns a reading; a new reading lists it
    # again by name (NAMED)
    prev_path = os.path.join(a.store, "known-problems.json")
    prev = json.load(open(prev_path, encoding="utf-8")) if os.path.exists(prev_path) else {"classes": {}}
    given = json.load(open(a.withdrawn, encoding="utf-8"))["withdrawn"] if os.path.exists(a.withdrawn) else []
    read_out = {(w["class"], i) for w in list(prev.get("withdrawn_listings", [])) + given for i in w["ids"]}
    out = collections.OrderedDict()
    for key, c in CLASSES.items():
        ids = [r["id"] for r in trials if c["check"](r, ctx) and (key, r["id"]) not in read_out]
        if not ids:                                    # a class with no issued record says nothing here (A-90)
            continue
        out[key] = {"lesson": c["lesson"], "found_by": "scan, exact" if c["kind"] == "exact" else "scan, to be read",
                    "says": c["says"], "ids": ids}
        if c.get("answer"):
            out[key]["answer_if_confirmed"] = c["answer"]
    current = {r["id"]: r for r in issued}
    for key, (lesson, ids, says, found_by, answer) in NAMED.items():
        # a named record whose new version already gives the class's answer has left it (11 Dec 2026: the fasiglifam
        # three's version saying unclear); its move is kept in left_with_a_new_version below
        ids = [i for i in ids if not (answer and current.get(i, {}).get("counts_against_claim") == answer)]
        if not ids:
            continue
        out[key] = {"lesson": lesson, "found_by": found_by, "says": says, "ids": ids}
        if answer:
            out[key]["answer_if_confirmed"] = answer
    # A listed record leaves a class only with its version 2 or by a withdrawal with its reason, kept in the file for good
    # (A-91 follow-up: 12 of the first 15 safety-only listings were wrong; the store refuses a pair that leaves silently)
    withdrawn = list(prev.get("withdrawn_listings", []))
    for w in given:
        # the same withdrawal (class and IDs) corrected in its words replaces the published one, never stands beside it
        # (A-92: a withdrawal's false sentence had to be corrected, not left next to the true one)
        same = [i for i, x in enumerate(withdrawn) if (x["class"], sorted(x["ids"])) == (w["class"], sorted(w["ids"]))]
        if same:
            withdrawn[same[0]] = w
        else:
            withdrawn.append(w)
    gone = {(k, i) for k, c in prev["classes"].items() for i in c["ids"]} - \
        {(k, i) for k, c in out.items() for i in c["ids"]}
    allowed = {(w["class"], i) for w in withdrawn for i in w["ids"]}
    # round 5 (6 Dec 2026): a record also leaves a class with a new version that the class no longer finds; the store's
    # check_history.py holds that the new version came in the same push, and the move is kept here for good
    left = list(prev.get("left_with_a_new_version", []))
    version = {r["id"]: r["version"] for r in issued}
    moved = sorted(x for x in gone - allowed if version.get(x[1], 1) > 1)
    have = {(x["class"], x["id"], x["version"]) for x in left}
    left += [{"class": k, "id": i, "version": version[i]} for k, i in moved if (k, i, version[i]) not in have]
    allowed |= set(moved)
    silent = sorted(gone - allowed)
    if silent:
        sys.exit(f"{len(silent)} listed records would leave their class with no withdrawal and its reason: {silent[:5]}")
    allids = sorted({i for v in out.values() for i in v["ids"]})
    doc = {
        "about": "Issued DeepFind records with a known problem, by class: what a reader may get wrong (says), how it was "
                 "found, and, where the class may make the record's answer wrong, the answer the format gives if a "
                 "reading of the record confirms it (answer_if_confirmed): the format says evidence from outside a trial "
                 "never counts against its claim. The record itself still carries its first answer, which the format's "
                 "validator works out from the classifier's stop reasons. This file is also served at https://deepfind.com/known-problems.json. withdrawn_listings "
                 "gives every listing found wrong and taken out, with why; left_with_a_new_version every record that left a "
                 "class with a new version of it, which the class no longer finds. lesson is an ID in DeepFind's internal "
                 "lesson banks; says is complete without it. A listed record whose problem a new version of DeepFind's mapper "
                 "fixes gets that version once it passes every check, its earlier version kept at its own address. A listed "
                 "record whose answer a reading confirms is unclear gets a new version that says unclear, with the reason (Web, "
                 "6 Dec 2026). Until then read a listed record with its problem in mind. A record not listed has no known problem, which is not proof it "
                 "has none." + (
                     f" Every class here is a check on ClinicalTrials.gov records; the {len(issued) - len(trials)} issued "
                     f"records of other sources ({', '.join(sorted({r['source']['name'] for r in issued} - {'ClinicalTrials.gov'}))}) "
                     "are checked by none of them, so their not being listed says nothing about them." if len(trials) < len(issued) else ""),
        "made_by": "deepfind-pipeline review/known_problems.py",
        "records_with_a_known_problem": len(allids),
        "issued": len(issued),
        "classes": out,
    }
    if withdrawn:
        doc["withdrawn_listings"] = withdrawn
    if left:
        doc["left_with_a_new_version"] = left
    json.dump(doc, open(a.out, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    open(a.out, "a").write("\n")
    for k, v in out.items():
        print(f"{len(v['ids']):4} {k}")
    print(f"{len(allids)} of {len(issued)} issued records have at least one known problem")


if __name__ == "__main__":
    main()
