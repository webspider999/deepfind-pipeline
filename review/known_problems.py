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


def names(study):
    """every treatment a trial names, from its arms and its intervention list (older entries have no arms)"""
    ai = (study or {}).get("protocolSection", {}).get("armsInterventionsModule", {})
    out = {re.sub(r"^[A-Za-z ]+: ", "", n).strip().lower() for a in ai.get("armGroups", []) for n in a.get("interventionNames", [])}
    out |= {(i.get("name") or "").strip().lower() for i in ai.get("interventions", [])}
    parts = {p.strip() for n in out for p in re.split(r"\s+and\s+|\s+plus\s+|\s*[+,/;]\s*|\s+with\s+", n)}  # "TAK-559 and metformin"
    return {n for n in parts if len(n) > 2 and not re.search(r"(?i)placebo|sham|saline|vehicle|standard of care|usual care", n)}


# A stop reason that says only a common reason ("Lack of efficacy", "Stopped for futility") is shared by many unrelated
# trials; sharing it says nothing about whose evidence it was, so it never flags a record by itself.
GENERIC = re.compile(r"^(?:the )?(?:study |trial )?(?:was |has been |is )?(?:stopped |terminated |withdrawn |halted |discontinued )?"
                     r"(?:early )?(?:due to |for |because of |based on )?(?:a |an |the )?(?:lack of efficacy|futility|toxicity|"
                     r"extreme toxicity|safety concerns?|safety reasons|safety|efficacy|poor efficacy|insufficient efficacy|"
                     r"(?:interim )?futility analysis)$")


# an opening every kind of stop shares is never a programme's own words (A-92: "the study was terminated due to " matched
# an itacitinib trial to a corticosteroid one)
GENERIC_OPENING = re.compile(r"^(?:the )?(?:study|trial|protocol)? ?(?:was |has been |is )?(?:stopped|terminated|withdrawn|halted|"
                             r"discontinued|closed)(?: early| prematurely)?(?: due to| because of| for| based on)?(?: the| a| an)? ?")


def text_keys(w):
    t = norm_text(w)
    if len(t) < 12 or GENERIC.match(t):
        return []
    rest = GENERIC_OPENING.sub("", t)
    # a typo or a shortened copy of one programme's text still matches, by its own words past any common opening
    return [t] + ([rest[:32]] if len(rest) >= 32 else [])


STOPPED = {"TERMINATED", "WITHDRAWN", "SUSPENDED"}
WINDOW = 6          # months: trials of one drug and sponsor stopped this close together read as one decision (A-91)


def org(study):
    return norm_text(((study or {}).get("protocolSection", {}).get("identificationModule", {}).get("organization") or {})
                     .get("fullName") or "")


def ended(study):
    """(year, month) the registry gives the trial's completion (or primary completion), or None"""
    sm = (study or {}).get("protocolSection", {}).get("statusModule", {})
    d = (sm.get("completionDateStruct") or sm.get("primaryCompletionDateStruct") or {}).get("date") or ""
    m = re.match(r"(\d{4})-(\d{2})", d)
    return (int(m.group(1)), int(m.group(2))) if m else None


class Ctx:
    def __init__(self, studies):
        self.studies = studies
        self.by_text = collections.defaultdict(set)
        self.stopped_by_name = collections.defaultdict(set)
        self.orgs_by_name = collections.defaultdict(set)
        for nct, s in studies.items():
            sm = s["protocolSection"].get("statusModule", {})
            for k in text_keys(sm.get("whyStopped") or ""):
                self.by_text[k].add(nct)
            for n in names(s):
                self.orgs_by_name[n].add(org(s))
                if sm.get("overallStatus") in STOPPED:
                    self.stopped_by_name[n].add(nct)


# A stop for running reasons says nothing of a decision about the drug; one naming a regulator or a market withdrawal does.
RUNNING = re.compile(r"(?i)accru|enrol|recruit|fund|budget|supply|manufactur|logistic|staff|investigator|\bPI\b|no (?:patients|"
                     r"participants|subjects)|eligib")
REGULATOR = re.compile(r"(?i)(?:withdrawn|removed) from the market|market withdrawal|demands? (?:by|of) (?:certain )?(?:national )?"
                       r"health authorit|suspen\w+ (?:of )?(?:its |the )?(?:marketing|licen[cs]e|authori[sz]ation)|"
                       r"\b(?:EMEA|EMA|FDA)\b\W+(?:\w+\W+){0,4}(?:suspen|withdr)\w*")
SINGLE_SPONSOR = 3   # a treatment named by trials of at most this many organisations is one sponsor's drug, not a common one


def same_programme(r, ctx) -> list:
    """Other stopped trials of the treatment the record's claim names, ended within WINDOW months of it, that read as one
    decision about the drug (seventh blind read, A-91: the two ancrod trials, both "Futility" and both ended 2008-12, were
    left out because "Futility" alone is common): by the same organisation, of a drug few organisations test, stopped for
    a reason that is not about running the trial; or by anyone, stopped naming a regulator or a market withdrawal
    (rimonabant, 2008-09). Common treatments given beside it (cisplatin, rituximab) never match."""
    nct = r["source"]["record_id"]
    me = ctx.studies.get(nct)
    when, who = ended(me), org(me)
    if not when:
        return []
    claim = r["claim"].lower()
    tested = {n for n in names(me) if re.search(r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])", claim)}
    out = set()
    for n in tested:
        own_drug = len(ctx.orgs_by_name.get(n, ())) <= SINGLE_SPONSOR
        for o in ctx.stopped_by_name.get(n, ()):
            s = ctx.studies[o]
            w = ended(s)
            if o == nct or not w or abs((w[0] - when[0]) * 12 + w[1] - when[1]) > WINDOW:
                continue
            reason = (s["protocolSection"].get("statusModule", {}).get("whyStopped") or "").strip()
            # a trial that gives no reason says nothing of a decision (A-92: DF000000021341, DF000000003008 matched only so)
            if REGULATOR.search(reason) or (own_drug and who and org(s) == who and reason and not RUNNING.search(reason)):
                out.add(o)
    return sorted(out)


OUTSIDE = re.compile(r"(?i)\b(program(?:me)?s?\b|development (?:of|program|plan)|(?:other|another|separate|parallel|sister|parent|"
                     r"related|companion) (?:stud|trial)|(?:sponsor|company|corporate|business)(?:'s)? decision|all (?:ongoing |other )?"
                     r"(?:stud|trial)|across (?:the )?(?:stud|trial)|(?:terminated|stopped|discontinued|withdrawn|halted) by the "
                     r"(?:sponsor|company)|(?:sponsor|company) (?:has )?(?:decided|chose|elected) to|decided to (?:terminate|stop|"
                     r"discontinue|end)|voluntar(?:y|ily) (?:terminat|stop|discontinu|withdr)|(?:terminat|stop|discontinu)\w* "
                     r"(?:the \w+ )?voluntarily)")


@cls("stop_may_rest_on_another_trial", "L-ctgov-62", "flagged",
     "Counts against its claim on a stop that may rest on another trial of the same drug or on the programme's decision, "
     "not on this trial's own result: its stop names the programme, the sponsor's or company's decision or other trials; "
     "or, within six months of it, another trial of the same drug, one few organisations test, gives the same uncommon "
     "stop reason; or, within six months of it, the same organisation "
     "stopped another trial of the same drug, one few organisations test, for a reason that is not about running the "
     "trial, or anyone stopped a trial of it naming a regulator or a market withdrawal; or it extends earlier trials of the "
     "drug and stopped for lack of efficacy. The format says evidence from outside a trial never "
     "counts against its claim, so if the stop rests on such evidence the record's answer is unclear, not yes.", answer="unclear")
def c_programme(r, ctx):
    return outside_evidence(r, ctx) is not None


def same_reason(r, ctx, others) -> list:
    """Other trials giving the same uncommon stop reason that read as one decision about the drug (A-92: a 2010
    chemotherapy-and-bevacizumab trial was matched to a 2013 dovitinib trial by "Drug toxicity" and paclitaxel):
    word for word the same reason and a drug few organisations test (the six bardoxolone methyl trials stopped on
    "IDMC recommendation for safety concerns", a year apart by their completion dates); word for word the same long
    reason and any treatment in common ("Extreme toxicity of Pertuzumab and Erlotinib combination"); or a shortened copy,
    ended within WINDOW months, sharing a drug few organisations test."""
    me = ctx.studies.get(r["source"]["record_id"])
    when = ended(me)
    claim = r["claim"].lower()
    mine = names(me)
    own = {n for n in mine if len(ctx.orgs_by_name.get(n, ())) <= SINGLE_SPONSOR
           and re.search(r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])", claim)}
    text = norm_text(why(r))
    out = []
    for o in sorted(others):
        s = ctx.studies.get(o)
        theirs = names(s)
        same = norm_text(s["protocolSection"].get("statusModule", {}).get("whyStopped") or "") == text
        w = ended(s)
        near = bool(when and w and abs((w[0] - when[0]) * 12 + w[1] - when[1]) <= WINDOW)
        if (same and own & theirs) or (same and len(text) >= 40 and mine & theirs) or (near and own & theirs):
            out.append(o)
    return out


EXTENSION = re.compile(r"(?i)\b(?:open[- ]label extension|extension (?:study|trial|phase)|roll-?over|continuation (?:study|trial)|"
                       r"(?:who|that) (?:have |had )?completed (?:a |the |an )?(?:previous|prior|parent|earlier|preceding|"
                       r"lead-in|core)\b|completed (?:previous|prior|earlier) [\w-]+ stud)")


def extension_stopped_for_efficacy(r, ctx) -> bool:
    """An extension of earlier trials stopped for lack of efficacy: its verdict on efficacy rests on the parent trials
    (A-92: DF000000009507, basiliximab maintenance "in subjects who completed previous basiliximab studies")."""
    s = (ctx.studies.get(r["source"]["record_id"]) or {}).get("protocolSection", {})
    text = " ".join([s.get("identificationModule", {}).get(k) or "" for k in ("briefTitle", "officialTitle")] +
                    [s.get("descriptionModule", {}).get("briefSummary") or ""])
    return "Negative" in (r.get("stop_reasons") or []) and bool(EXTENSION.search(text))


def _list(ncts, most=2):
    ncts = sorted(ncts)
    return ", ".join(ncts[:most]) + (f" and {len(ncts) - most} more" if len(ncts) > most else "")


OWN_EVIDENCE = re.compile(r"(?i)\b(?:data|results?|analys[ie]s|findings?|efficacy|observations?)\s+(?:from|of|in|within)\s+"
                          r"(?:this|the present|the current|our)\s+(?:study|trial)\b|\b(?:this|the present|the current|our)\s+"
                          r"(?:study|trial)(?:'s)?\s+(?:own\s+)?(?:data|results?|interim|analys[ie]s|findings?)\b")


def outside_evidence(r, ctx):
    """Mapper 0.13 (round 5): what the registry's other entries show a stop counting against its claim may rest on, in a
    clause for the record's outcome (format 0.1.3: DeepFind's named rules may read the same source's other entries, and
    their reading is Another Study, naming the evidence); None when nothing does. One definition for the mapper's run
    and for this class, so a record the mapper reads so is never listed here, and one it does not read so is."""
    if r.get("counts_against_claim") != "yes":
        return None
    w = why(r)
    m = OUTSIDE.search(w)
    if m:
        return f"its stop reason names a decision beyond this trial (\"{m.group(0)}\")"
    if OWN_EVIDENCE.search(w):
        # mapper 0.13 (round 5, gold NCT00994214): a reason that names this trial's own data rests on it, whatever other
        # trials of the drug did ("Preliminary data from this study does not support expected inhibition of GH")
        return None
    nct = r["source"]["record_id"]
    others = set().union(*[ctx.by_text.get(k, set()) for k in text_keys(w)]) - {nct}
    same = same_reason(r, ctx, others)
    if same:
        return (f"another trial of the same drug, {_list(same)}, gave the same reason in the registry, so the stop may be "
                f"one decision about the drug across trials")
    prog = same_programme(r, ctx)
    if prog:
        reg = [o for o in prog if REGULATOR.search(ctx.studies[o]["protocolSection"].get("statusModule", {}).get("whyStopped") or "")]
        if reg:
            return (f"a trial of the same drug, {_list(reg)}, was stopped naming a regulator's demand or a market "
                    f"withdrawal, so the stop may be one decision about the drug")
        return (f"within six months of its end the same organisation stopped {_list(prog)}, another trial of the same drug, "
                f"for a reason not about running it, so the stop may be one decision about the drug across trials")
    if extension_stopped_for_efficacy(r, ctx):
        return ("it continues earlier trials of the drug for people who completed them, so whether the drug works was "
                "judged in those trials")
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
    harm = re.search(r"(?i)toxicit|adverse|side[- ]effect|tolerab|safety (?:concern|issue|signal)|death|died|serious|intoleran", w)
    denied = re.search(r"(?i)\bno (?:new |serious |significant |major )?(?:safety|adverse|toxicit|side)|not (?:due to|related to|because "
                       r"of) (?:safety|toxicit)|without (?:safety|toxicit)|no .{0,30}safety (?:concern|issue|signal)", w)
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
     "The full reason is in the record (source.original_labels.whyStopped) and on its page.")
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
     "The outcome named in its first line is cut (marked …), so it may read as a different outcome; the claim and "
     "the registry give it whole.")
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


@cls("posted_result_not_shown", "L-ctgov-19", "exact",
     "The registry holds posted results that the record does not show.")
def c_results(r, ctx):
    if not (r["source"].get("original_labels") or {}).get("hasResults") or "Posted result" in r["outcome"]["description"]:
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


@cls("two_treatments_read_as_one", "L-ctgov-61", "exact",
     "The claim joins two treatments with a singular verb (\"X and Y meets\"), so it can read as one combined treatment "
     "or as each on its own; the registry's arms say which was given.")
def c_plural(r, ctx):
    c = r["claim"]
    fs = c.split(" meets this")[0].split('", ', 1)[-1]
    if fs.startswith("the combination of ") or "(each in arms of its own)" in fs:   # mapper 0.13 says which
        return False
    fs = re.sub(r'^in its arm "[^"]*", ', "", fs)                                          # mapper 0.13's cohort scope
    fs = re.sub(r'"[^"]*"', "X", fs.split(" added to ")[0].split(", compared with ")[0])   # a quoted name is one name
    return " meets this trial" in c and bool(re.search(r" and |, ", fs))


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


NAMED = {}  # findings read by a person or a blind read that no scan above covers: (lesson, IDs, says)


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
    missing = [r["id"] for r in issued if r["source"]["record_id"] not in ctx.studies]
    if missing:
        sys.exit(f"the run holds no registry entry for {len(missing)} issued records: {missing[:5]}")
    out = collections.OrderedDict()
    for key, c in CLASSES.items():
        ids = [r["id"] for r in issued if c["check"](r, ctx)]
        if not ids:                                    # a class with no issued record says nothing here (A-90)
            continue
        out[key] = {"lesson": c["lesson"], "found_by": "scan, exact" if c["kind"] == "exact" else "scan, to be read",
                    "says": c["says"], "ids": ids}
        if c.get("answer"):
            out[key]["answer_if_confirmed"] = c["answer"]
    for key, (lesson, ids, says) in NAMED.items():
        out[key] = {"lesson": lesson, "found_by": "read by a person or a blind read", "says": says, "ids": ids}
    # A listed record leaves a class only with its version 2 or by a withdrawal with its reason, kept in the file for good
    # (A-91 follow-up: 12 of the first 15 safety-only listings were wrong; the store refuses a pair that leaves silently)
    prev_path = os.path.join(a.store, "known-problems.json")
    prev = json.load(open(prev_path, encoding="utf-8")) if os.path.exists(prev_path) else {"classes": {}}
    withdrawn = list(prev.get("withdrawn_listings", []))
    given = json.load(open(a.withdrawn, encoding="utf-8"))["withdrawn"] if os.path.exists(a.withdrawn) else []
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
    silent = sorted(gone - allowed)
    if silent:
        sys.exit(f"{len(silent)} listed records would leave their class with no withdrawal and its reason: {silent[:5]}")
    allids = sorted({i for v in out.values() for i in v["ids"]})
    doc = {
        "about": "Issued DeepFind records with a known problem, by class: what a reader may get wrong (says), how it was "
                 "found, and, where the class may make the record's answer wrong, the answer the format gives if a "
                 "reading of the record confirms it (answer_if_confirmed): the format says evidence from outside a trial "
                 "never counts against its claim. The record itself still carries its first answer, which the format's "
                 "validator works out from the classifier's stop reasons. Version 2 of each listed record says what the "
                 "reading found; where the stop rests on another trial or the programme, it records that as format "
                 "0.1.3 lets DeepFind's named rules do (the stop reason Another Study, replacing the classifier's, with "
                 "the evidence named in the outcome), which the validator works out as unclear. This file is also served at https://deepfind.com/known-problems.json. withdrawn_listings "
                 "gives every listing found wrong and taken out, with why. lesson is an ID in DeepFind's internal lesson "
                 "banks; says is complete without it. Every listed record gets version 2 once serving earlier versions is built; until then read a listed "
                 "record with its problem in mind. A record not listed has no known problem, which is not proof it has "
                 "none.",
        "made_by": "deepfind-pipeline review/known_problems.py",
        "records_with_a_known_problem": len(allids),
        "issued": len(issued),
        "classes": out,
    }
    if withdrawn:
        doc["withdrawn_listings"] = withdrawn
    json.dump(doc, open(a.out, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    open(a.out, "a").write("\n")
    for k, v in out.items():
        print(f"{len(v['ids']):4} {k}")
    print(f"{len(allids)} of {len(issued)} issued records have at least one known problem")


if __name__ == "__main__":
    main()
