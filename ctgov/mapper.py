"""ClinicalTrials.gov stopped trials -> Negative Result Records (mapper 0.3).

Pure mapping: one study (ClinicalTrials.gov API v2 JSON) plus its stop-reason
labels in, one record or a skip reason out. Nothing unsourced: every field
comes from the registry entry, from the classifier's labels (named in
stop_reasons_by), or from fixed DeepFind wording built from those two.

Mapper 0.3: a record counts against its claim only when two independent readers agree,
the classifier (Negative or Safety, score at least YES_MIN_SCORE) and fixed rules on the
registry's own text (signals.py: a failure or harm is stated, no success is stated, the
evidence is from this trial, and the failure is not put down to too few events). Anything
else is held for a person, never published as counting against its claim.

Mapper 0.11 (3 Dec 2026, Web's decision after the round-2 reader audit): the summary sentence and the claim are built on the
registry's own words. The sentence quotes the trial's title and its stop reason and says whose reading the reason is; the claim
names the trial by its title. 0.7 to 0.10.1 rebuilt each trial from its condition list and intervention names, and every audit
found what that lost: the population the title gives, a treatment a generic name hid, a comparison read as an add-on.
"""
from __future__ import annotations

import difflib
import re

from . import signals
from .nrr_import import nrr

MAPPER = "DeepFind ClinicalTrials.gov mapper 0.13.3"
# Mapper 0.7 (Day 7 review): fixed rules on the registry's text may replace the classifier's reading; they are named so.
RULES = "rules:deepfind-ctgov@0.13.2"
STUDY_URL = "https://clinicaltrials.gov/study/"
SUMMARY_MAX = 300

# Suspended trials are left out: they can restart, so "stopped early" could turn out false.
TAKEN_STATUSES = {"TERMINATED": "terminated", "WITHDRAWN": "withdrawn before enrolling anyone"}

CATEGORIES = [
    "Negative", "Safety and Side Effects", "Business or Administrative", "Insufficient Enrolment",
    "Logistics or Resources", "Study Staff Moved", "Covid 19", "Another Study", "Regulatory",
    "Study Design", "Interim Analysis", "Insufficient Data", "Ethical Reason", "No Context",
    "Invalid Reason", "Endpoint Met", "Success",
]
SUCCESS = {"Endpoint Met", "Success"}

# How each category reads inside the summary sentence.
REASON_PHRASE = {
    "Negative": "lack of efficacy or futility",
    "Safety and Side Effects": "safety or side effects",
    "Business or Administrative": "business or administrative reasons",
    "Insufficient Enrolment": "too few participants enrolling",
    "Logistics or Resources": "logistics or resources",
    "Study Staff Moved": "study staff moving",
    "Covid 19": "COVID-19",
    "Another Study": "about another study",  # mapper 0.11: shorter, so the registry's words keep their room
    "Regulatory": "regulatory reasons",
    "Study Design": "study design",
    "Interim Analysis": "an interim analysis",
    "Insufficient Data": "insufficient data",
    "Ethical Reason": "ethical reasons",
    "No Context": "a reason given without context",
    "Invalid Reason": "a statement that gives no reason",
}
# mapper 0.11: what the reading means for the claim, after the registry's own words
# Round 4 (L-ctgov-44, the checker test): an `unclear` record no longer adds ", not showing whether it worked", nor a
# stop read as another study's result ", not on this trial's". Both were false where the other study tested the same
# treatment (NCT05439941 an extension whose parent EDP1815 trial "did not meet the primary endpoint"; NCT01251354 the
# futility analysis of NCT00910091, BN83495 in the same disease): a reader took them as saying nothing about the treatment.
COUNTS_TAIL = {"yes": "", "no": ", not about whether it works", "unclear": ""}


def _first_reader(labelled_by: str) -> str:
    return "an automatic classifier" if labelled_by.startswith("model:") else "the first reading"


def _reading(cats: list[str]) -> str:
    said = [c for c in cats if c not in EMPTY_REASONS] or cats
    return " and ".join(REASON_PHRASE.get(c, c.lower()) for c in said)


def _as_quote(text: str | None) -> str:
    """Source words to quote inside DeepFind's sentence: inner double quotes become single, spaces folded, a closing full stop
    dropped (the record's outcome keeps the registry's words exactly)."""
    t = re.sub(r"\s+", " ", (text or "").replace('"', "'").replace("\u201c", "'").replace("\u201d", "'")).strip()
    return t.rstrip(" .;:,")


# only words that carry nothing alone; "not", "no", "lack" are never cut away (NCT02374853 lost "not show" so)
DANGLING_END = re.compile(r"(?i)\s+(the|a|an|of|in|to|for|with|and|or|by|on|at|from|as|that|than|was|were|is|are|be|been|"
                          r"due|its|their|this|these)$")


def _cut_words(text: str, limit: int | None, verbatim: bool = False) -> str:
    """Cut at a word with an ellipsis, brackets closed; the whole text when it fits. verbatim (mapper 0.13, L-ctgov-59): a
    quotation of the registry's words gains no bracket of DeepFind's; a cut that would leave one open ends before it
    (DF000000016879 "Unacceptable toxicity (nasopharynx necrosis and massive)…"); the bracket stays open inside the quote."""
    if not limit or len(text) <= limit:
        return text
    cut = text[:limit - 1]
    # back to the last whole word, unless the cut already falls at a word's end (mapper 0.11: NCT00086684 "... continuation was
    # futile." lost "futile", NCT01774851 "lack of efficacy." lost "efficacy")
    if text[limit - 1] not in " ,;:.)]" and " " in cut[limit // 2:]:
        cut = cut[:cut.rfind(" ")]
    cut = cut.rstrip(" ,;:-(/.")
    # mapper 0.13: a cut does not end on a word that only leads into the next ("lack of…", "on the Platelet Count and the…";
    # scan reason_dangling)
    while True:
        m = DANGLING_END.search(cut)
        if not m or m.start() < len(cut) // 2:
            break
        cut = cut[:m.start()].rstrip(" ,;:-(/.")
    if verbatim:
        # the quotation marks close what the cut leaves open; DeepFind adds nothing inside them
        return cut + "\u2026"
    return balanced(cut) + "\u2026"


# round 4 (L-ctgov-44): a stop reason that names the part, cohort, arm or stage whose enrolment or dosing stopped
PART_STOP = re.compile(
    r"(?i)\b(?:(?:termination|closure|closing|stopp?(?:ing|ed)?|halt(?:ing|ed)?|suspension|discontinuation|end)\s+of\s+)?"
    r"(?:study\s+)?(?:enrol+ment|recruitment|accrual|dosing|randomi[sz]ation)\s+(?:to|in|into|of|for)\s+(?:the\s+)?"
    r"(?:part|cohort|arm|group|stage)\b[^.;:]{0,30}")


# round 4 (L-ctgov-44): what another study found, with what it is about ("the primary endpoint will not be reached")
FOUND = re.compile(
    r"(?i)(?:\b(?:the\s+)?(?:co-?primary|primary|secondary|main|key)?\s*(?:efficacy\s+)?(?:end\s?-?points?|objectives?|outcomes?|goals?)\s+)?"
    r"\b(?:did|does|do|will|would|could|was|were|has|have|had)\s+not\s+(?:be\s+|been\s+)?"
    r"(?:meet|met|reach|reached|achieve|achieved|show|shown|demonstrate|demonstrated|support|supported)\b[^.;:]{0,45}"
    r"|\b(?:failed|fails)\s+to\s+\w+[^.;:]{0,40}"
    r"|\black\s+of\s+(?:efficacy|benefit|effect|response)\b"
    r"|\bfutil\w*\b")


PROVENANCE = re.compile(r"(?i)\b(?:the )?(?:DMC|DSMB|DSMC|IDMC|iDMC|data (?:and safety )?monitoring (?:committee|board)|interim "
                        r"(?:analys[ie]s|evaluation|review)(?: data)?|data collected|based on (?:the )?(?:data|results?)|"
                        r"part (?:[1-9]|[ivx]+|[a-c])\b|(?:pre-?specified|planned) (?:analys[ie]s|criteria))[^.;:]{0,20}")


def _found(text: str) -> str | None:
    """The stop reason's own words for what was found, the most specific first: a result not met or not reached, then a
    failure, then lack of efficacy or futility."""
    def trim(h: str) -> str:
        # up to what was not met ("would not meet its primary efficacy endpoint"), not on into the next clause; a subject
        # before "not" ("the objectives could not be reached") ends at the verb
        m = re.search(r"(?i)\bnot\s+(?:be\s+|been\s+)?\w+", h)
        if not m:
            return h
        n = re.search(r"(?i)^.*?\b(end ?-?points?|objectives?|outcomes?|goals?|criteri\w*|thresholds?)\b", h[m.end():])
        return h[:m.end()] + (n.group(0) if n and len(n.group(0)) <= 45 else "")
    hits = [trim(m.group(0).strip(" ,")) for m in FOUND.finditer(text)]
    best = sorted(hits, key=lambda h: (0 if " not " in f" {h.lower()} " else 1 if h.lower().startswith("fail") else 2))
    return best[0] if best else None


def _join_key(text: str, a: str | None, b: str | None, most: int = 120) -> str | None:
    """The span of the stop reason from one key's start to the other's end, when it is one sentence and short enough;
    else the second key (what was found) if there is one, else the first."""
    if not a or not b:
        return a or b
    i, j = text.find(a), text.find(b)
    if i < 0 or j < 0:
        return a if i >= 0 else b
    lo, hi = min(i, j), max(i + len(a), j + len(b))
    span = text[lo:hi]
    return span if len(span) <= most and not re.search(r"[.;!?]\s", span) else b


def _cut_reason(text: str, limit: int | None, key: str | None) -> str:
    """Mapper 0.11: a stop reason cut to fit keeps the words its reading rests on. Cut from the start, 237 counts-against
    records quoted no more than "Independent Data Monitoring Committee recommendation to…" (NCT03174522, "futility" further
    on); the quote then starts at the clause that holds those words, after an ellipsis, never inside a bracket."""
    if not limit or len(text) <= limit:
        return text
    k = -1
    if key:  # as a whole word first: NCT00856661's "DIAS" is in "DIAS4" (its own) before "DIAS 3"
        mk = re.search(r"(?<![\w-])" + re.escape(key) + r"(?![\w-])", text)
        k = mk.start() if mk else text.find(key)
    if k < 0 or k + len(key) <= limit - 2:
        return _cut_words(text, limit, verbatim=True)
    kend = k + len(key)
    o = max(text.rfind("(", 0, k), text.rfind("[", 0, k))
    if o >= 0 and not re.search(r"[)\]]", text[o:k]):
        k = o  # NCT03948178 "the REFALS study (3119002; NCT03505021). Study ...": the key's bracket whole

    stray, depth = set(), 0  # closing brackets the registry itself leaves unmatched (NCT02058108 "... for futility.]")
    for i, ch in enumerate(text):
        depth += ch in "(["
        if ch in ")]":
            if depth:
                depth -= 1
            else:
                stray.add(i)

    def no_stray_close(a: int) -> bool:
        depth = 0
        for i in range(a, min(len(text), a + limit)):
            depth += text[i] in "(["
            depth -= text[i] in ")]" and i not in stray
            if depth < 0:
                return False
        return True
    # where the quote starts: the earliest sentence that still keeps the key in the room, else the clause that holds it, else as
    # many words before it as fit; never inside a bracket
    fits = lambda a: kend - a <= limit - 4 and no_stray_close(a)
    sentences = [x.end() for x in re.finditer(r"[.;?!] ", text[:k]) if fits(x.end())]
    clauses = [x.end() for x in re.finditer(r"[,:] | - ", text[:k]) if fits(x.end())]
    if sentences:
        start = min(sentences)
    elif clauses:
        start = max(clauses)
    else:
        back = min(40, limit // 3)  # a third of the room before the key, the rest after it
        start = text.find(" ", max(0, k - back) - 1) + 1 if k > back else 0
        while start < k and not fits(start):
            nxt = text.find(" ", start, k)
            start = nxt + 1 if nxt >= 0 else k
    piece = _cut_words(text[start:], limit - 1, verbatim=True)
    # round 4: a quote does not end on the first word or two of the next sentence ("…endpoint would be met. No…",
    # NCT02964325); it ends at the full stop, the key kept
    ends = [m.end() for m in re.finditer(r"[.;!?](?= )", piece)]
    if piece.endswith("\u2026") and ends and len(piece) - ends[-1] < 25 and (not key or key.lower() in piece[:ends[-1]].lower()):
        piece = piece[:ends[-1]]
    return ("\u2026" + piece) if start > 0 else piece


def _trial_title(ps: dict) -> str:
    """Mapper 0.11 (Web's decision after the round-2 audit, 3 Dec 2026): the registry's own title says what was tested, on whom
    and against what; DeepFind's rebuilt "<treatment> in <conditions>" lost the population in 71 of 212 audited records."""
    brief = signals.clean(_get(ps, "identificationModule", "briefTitle")) or ""
    official = signals.clean(_get(ps, "identificationModule", "officialTitle")) or ""
    t = brief if len(brief) >= 20 or not official else official
    return _as_quote(t or official)
PHASES = {
    "EARLY_PHASE1": "early phase 1", "PHASE1": "phase 1", "PHASE2": "phase 2",
    "PHASE3": "phase 3", "PHASE4": "phase 4",
}
ALLOCATION = {"RANDOMIZED": "randomised", "NON_RANDOMIZED": "non-randomised"}
MODEL = {
    "PARALLEL": "parallel groups", "CROSSOVER": "crossover", "FACTORIAL": "factorial",
    "SEQUENTIAL": "sequential", "SINGLE_GROUP": "single group",
}
MASKING = {"NONE": "open label", "SINGLE": "single-blind", "DOUBLE": "double-blind",
           "TRIPLE": "triple-blind", "QUADRUPLE": "quadruple-blind"}
ENTITY_TYPE = {
    "DRUG": "drug", "BIOLOGICAL": "drug", "COMBINATION_PRODUCT": "drug",
    "PROCEDURE": "method", "BEHAVIORAL": "method", "RADIATION": "method", "DIAGNOSTIC_TEST": "method",
}
# Mapper 0.7: "Placebos" (NCT03535675) and "dummy" are placebos too.
PLACEBO = re.compile(r"\b(placebos?|sham|vehicle|dummy)\b", re.I)
# Fix 1: arms that are not the treatment under test.
COMPARATOR_ARMS = {"PLACEBO_COMPARATOR", "SHAM_COMPARATOR", "ACTIVE_COMPARATOR", "NO_INTERVENTION"}
# Names that are controls, not the treatment: never named as the treatment (fix 1b), and the only
# filter when the registry gives no usable arms (fix 1).
CONTROL_NAME = re.compile(
    r"\b(placebos?|sham|vehicle|dummy)\b|standard of care|usual care|standard care|no intervention|no treatment"
    # Mapper 0.7 (Day 7 review): a diluent or a skin-test control (NCT01292070 "Negative Control - Intradermal Diluent",
    # NCT05216510 "Diluent"), and standard care named after what it is (NCT02725788 "Standard PIV Dressing").
    r"|\bdiluent\b|\b(positive|negative) control\b|\b(standard|usual|routine|conventional) (\w+ )?(dressing|drain|procedure|practice|management|oral care)\b"
    # Mapper 0.5: about 130 claims in the 0.3 run named a control as the treatment ("In Asthma, X and Control meets …"):
    # names that are only a control group, nothing given, waiting or observing, or care as usual.
    r"|^\s*(none|nothing)\b|^\s*controls?\b|\bwait[- ]?list|\bwaiting list|\bwatchful waiting|^\s*observation\b"
    r"|^\s*(best )?supportive care( \(bsc\))?\s*$|^\s*(BSC|SOC|BSoC)\s*$|^\s*(standard|conventional|routine|usual) (therapy|treatment|care|chemotherapy)( only)?\s*$"
    r"|^\s*no (drug|medication|therapy|study drug|additional treatment|active treatment)\s*$", re.I)
# Mapper 0.7 (Day 7 review): an arm is a control by its type, or by a label that names it as one; an EXPERIMENTAL
# arm counts as a control only when its label names a placebo (NCT03535675 "Placebo", NCT05238025 "Group 2: Single dose Placebo").
ARM_CONTROL_LABEL = re.compile(
    r"\b(placebos?|sham|vehicle|dummy)\b|^\s*([\w.]+\s*[:\-]?\s*){0,2}controls?\b|\b(usual|standard|routine|conventional|current)[- ](of[- ])?(oral )?(care|treatment|therapy|practice|management)\b"
    r"|\bno[- ](intervention|treatment)\b|\bwait[- ]?list|\bwaiting list|^\s*observation( only| alone)?\s*$", re.I)
ARM_ACTIVE_LABEL = re.compile(r"\b(experimental|investigational|active|intervention)\b", re.I)
PLACEBO_ARMS = {"PLACEBO_COMPARATOR", "SHAM_COMPARATOR", "NO_INTERVENTION"}
# Mapper 0.7 (Day 7 review): study procedures are never the treatment when something else is named (43 counts-against
# trials named "Laboratory Biomarker Analysis", "Pharmacological Study", "Quality-of-Life Assessment" and the like,
# typed as drugs). When only procedures are named, they are what was tested (a biopsy or imaging trial).
ANCILLARY = re.compile(
    # mapper 0.10.1 (re-audit c1): a test a participant goes through is not what is tested (NCT03745235 venipunctures,
    # NCT05407038 painful test stimuli, NCT04461327 interviews and diaries)
    r"\b(venipunctures?|venepunctures?|blood draws?|blood drawings?|interviews?|diar(y|ies)|cold pressor( test)?|quantitative sensory test\w*"
    r"|photo[- ]?documentation|photograph(s|y|ing)?|swabbing|\d+-day swabbing"
    r"|(experimental |test )?(pain|thermal|heat|cold|pressure|electrical) (stimul\w*|test\w*))\b|"
    r"^\s*(laboratory |correlative )?biomarkers? (analysis|analyses|studies|study|assessment)\s*$"
    r"|^\s*(pharmacological|pharmacokinetic|pharmacogenomic|pharmacodynamic|pharmacogenetic) (study|studies|analysis|sampling|assessment)\s*$"
    r"|\b(quality[- ]of[- ]life|QoL)\b[^.]*\b(assessment|questionnaire|survey|evaluation)\b|\bquestionnaires?\b|^\s*(\w+ )?survey( administration)?\s*$"
    r"|^\s*(bio)?specimen (collection|banking)\b|\bspecimen collection procedure\b"
    r"|^\s*(research |peripheral |optional )?(blood|tissue|tumou?r|serum|plasma) (draws?|samples?|sampling|collection|biopsy|biopsies)\s*$|^\s*research (tumou?r )?biops(y|ies)\s*$"
    # mapper 0.11 (round-2 audit): NCT01045928 "polymorphism analysis", a correlative lab study, named as part of the regimen
    r"|^\s*(gene |genetic |DNA |RNA |single nucleotide )?(polymorphism|genotyping|genotype|mutation|gene expression|sequencing|cytogenetic) (analysis|analyses|testing|assessment|study)\s*$"
    r"|^\s*(medical )?chart review\s*$|^\s*correlative stud(y|ies)\s*$|\bimmunohistochemistry staining method\b|^\s*flow cytometry\s*$|^\s*cytology\s*$"
    r"|^\s*(computed tomography|CT|CT scan|PET|PET scan|PET/CT( scan)?|MRI|SPECT( scan| imaging)?|SPECT/CT( scan| imaging)?|bone scan|ECG|EKG|electrocardiogram|echocardiogram|ultrasound|magnetic resonance imaging)\s*$"
    r"|^\s*positron emission tomography\b"
    # Mapper 0.8 (fix round after the Day 7 runs): biopsies, imaging, surveys and genetic analyses beside a treatment
    # (NCT00408252 "biopsies and SU011248", NCT02901548 "Durvalumab and Cystoscopy with Biopsy", NCT05286827 "Olaparib
    # and CT CAP", NCT02683148 "DHEA and FACT-67 validated survey", NCT00723203 "panobinostat and gene expression analysis")
    r"|^\s*[\w/,()' -]{0,40}\bbiops(y|ies)(\s*/\s*aspirates?)?\s*$|\bwith biops(y|ies)\s*$|^\s*bone marrow (biops(y|ies)|aspirat\w*)"
    r"|^\s*(contrast[- ]enhanced |diagnostic |whole[- ]body |research )?(CT( CAP| scans?)?|MRI( scans?)?|PET( scans?)?|PET[/-]CT( scans?)?"
    r"|FDG[- ]PET(/CT)?|x-?rays?|imaging( stud(y|ies)| assessments?)?|radiographic (assessments?|imaging)|bone scans?|mammogra\w*|DE?XA( scans?)?)\s*$"
    r"|\bsurveys?( administration)?\s*$|^\s*(gene expression|genetic|genomic|molecular|cytogenetic|mutation(al)?) (analysis|analyses|profiling|testing|study|studies)\s*$"
    r"|^\s*((reverse transcriptase[- ])?polymerase chain reaction|(RT-?|q)?PCR|fluorescence in situ hybridi[sz]ation|FISH|mass spectrometry|ELISA"
    r"|immunoenzyme technique|western blot(ting)?|microarray analysis|enzyme-linked immunosorbent assay|nucleic acid sequencing)\s*$"
    r"|^\s*(buccal|nasal|nasopharyngeal|oral|throat) swabs?( collection)?( for [\w ]{1,30})?\s*$|^\s*(saliva|stool|urine|sputum) (samples?|collection|sampling)\s*$"
    # Mapper 0.9 (the 0.8 run read in full): questionnaires, measurements, tests and procedures beside a treatment
    # (NCT02710422 "Amniotic Membrane Placement and EPIC 26 and PSA Measurement and Sexual History Inventory for Men",
    # NCT00608595 "celecoxib and protein expression analysis", NCT04516538 "Mini Mental State Examination",
    # NCT03276819 "Samples collection", NCT06343376 "Echocardiography", "Leukapheresis", "Multigated Acquisition Scan")
    r"|^\s*[\w/.' -]{0,40}\bmeasurements?\s*$|\binventor(y|ies)\b|^\s*EPIC[- ]?\d+\s*$|^\s*[\w' -]{0,40}\bexamination\s*$"
    r"|^\s*(\d+|six)[- ]?minutes?[- ]walk(ing)?[- ](test|distance)\s*$|^\s*timed up and go( test)?\s*$"
    r"|^\s*(pre|post)[- ]?test( administration)?\s*$|\btest administration\s*$|^\s*[\w ]{0,40}\bevaluations?\s*$"
    r"|^\s*(blood |tissue |research |biological |biospecimen )?samples? collection\s*$|^\s*\w+ sampling\s*$"
    r"|^\s*(echocardiography|multigated acquisition( scan)?|MUGA( scan)?|leukapheresis|apheresis)\s*$"
    r"|^\s*(next[- ]generation |whole[- ](exome|genome) )?sequencing\s*$|^\s*bone marrow tests?\s*$"
    r"|^\s*protein expression analys[ie]s\s*$|^\s*[\w ]{0,40}\bfollow[- ]?up\s*$", re.I)
# Mapper 0.8: an intervention "named" by its group, cohort or design ("Cohort 1 (triple-drug group)", NCT07000344; "Open-Label",
# NCT00457951) names no treatment.
GROUP_LABEL = re.compile(
    r"^\s*((cohort|group|arm|part|stage|period)\s*([0-9]+[a-z]?|[A-Z]|[IVX]+)\b\s*(\([^)]*\))?"
    r"|open[- ]label( (arm|phase|period|treatment|cohort|group))?|(treatment|study|intervention|experimental) (arm|group|cohort)"
    # mapper 0.9: NCT01499251 "Ancillary Study"
    r"|(ancillary|main|core|pilot|sub-?) ?stud(y|ies))\s*$", re.I)
# Mapper 0.9: a name that is a group, cohort or phase tag followed only by words about the design or the participants
# (NCT03938337 "Cohort 1 Not Previously Treated", NCT01499251 "Phase 1 Dose Escalation" and "Phase 1b", both counted
# against their claims in the 0.8 run with no treatment named).
GROUP_TAG = re.compile(r"^\s*(cohort|group|arm|part|phase|stage|period|step)\s*([0-9]+[a-z]?|[A-Z]|[IVX]+)\b(?P<rest>.*)$", re.I)
DESIGN_WORDS = set("""a b c and of the with in for dose doses dosing escalation expansion not previously treated untreated pretreated
    pre-treated naive naïve relapsed refractory blinded double-blind double blind open label open-label portion safety run-in lead-in
    randomized randomised non-randomized non-randomised ancillary study sub-study substudy extension main pilot core follow-up
    followup patients participants subjects adult adults pediatric paediatric children healthy volunteers monotherapy combination
    treatment intervention experimental active arm group cohort part phase period stage only first second third initial
    escalating expanded optimization optimisation finding confirmation confirmatory exploratory blind run lead pre non sub follow up
    label""".split())
# Words that say nothing about which treatment a group gets ("Cohort 1 (triple-drug group)").
GENERIC_WORDS = DESIGN_WORDS | set("""drug drugs dual triple single quadruple control standard therapy regimen high low mid medium
    intervention interventions group""".split())
# Mapper 0.9: a part, group or phase tag at the start of a name ("Part 1 Blinded - AL001", NCT04374136; "Group 1: Radiation,
# Paclitaxel, Carbo, Dasatinib days 1-47", NCT00787852), left out of the claim's names.
LEAD_TAG = re.compile(r"^\s*(part|phase|cohort|group|arm|stage|period|step)\s*([0-9]+[a-z]?|[A-Z]|[IVX]+)\b[^:\-\u2013]{0,30}?\s*(:|\s[-\u2013]\s)\s*(?=\S)", re.I)
# Mapper 0.9.2: the same tag with no colon after it ("Part 1 OMS302" and "Part 2 OMS302", NCT02093689; "Arm B-Ipilimumab",
# NCT01984255; "Phase Ib - nivolumab", NCT03307603; "Part B, Cohort 1- VS-4718", NCT02651727), and a design word before the
# name ("Arm A Double-blind Phase: TMC207", NCT01600963). 60 records of the 0.9 run named their treatments with the tag on.
# Mapper 0.9.3: also before a semicolon ("Phase 2; Low Dose MYOBLOC (15,000 Units)", NCT04099667 and NCT04815967).
# Not when what follows joins two names ("Group 1 or Orencia treated group") or names a bacterium's group ("Group B Streptococcus").
BARE_TAG = re.compile(r"^\s*(part|phase|cohort|group|arm|stage|period)\s*([0-9]+[a-z]?|(?-i:[A-Z])|(?-i:[IVX]+)b?)(?![\w])\s*(\([^)]{0,60}\))?\s*"
                      r"([:;,\-\u2013\u2014)]+\s*|\s+(?=[^\W_]))", re.I)
TAG_KEEP = re.compile(r"(?i)^(or|and|vs\.?(?=\s)|versus|plus|with|&|\+|strep\w*|streptococ\w*|meningococ\w*)\b")
DESIGN_LEAD = re.compile(r"(?i)^(double[- ]blind(ed)?|single[- ]blind(ed)?|blinded|open[- ]label|OLE|extension)( (phase|period|part|treatment))?\s*[:\-\u2013]\s*(?=\S)")


def _strip_tags(n: str) -> str:
    """Mapper 0.9.2: a cleaned name without the part, group or arm tags and the design words a registry puts before it."""
    n = LEAD_TAG.sub("", n).strip() or n
    for _ in range(3):
        m = BARE_TAG.match(n)
        if not m:
            break
        rest = n[m.end():].strip()
        if len(rest) < 2 or TAG_KEEP.match(rest):
            break
        n = rest
    return DESIGN_LEAD.sub("", n).strip() or n


# Mapper 0.9.2: an arm that only measures before and after another arm's treatment (NCT03895658: "MRI", "Structural and functional
# neuroimaging pre and post ECT treatment", and "TMS", "... measurements of cortical excitability pre and post ECT treatment",
# both filed as experimental) is not an arm under test.
MEASURE_ARM = re.compile(r"(?i)\b(pre[- ]?(and|&|/)[- ]?post|before and after|prior to and (after|following))\b")
# Mapper 0.8: the words a registry puts in a name to say which part or arm it belongs to, left out of the claim's names
# ("GLWL-01, Part A" and "GLWL-01, Part B" are one treatment), and a prefix naming the arm's role ("Comparator: raltegravir").
PART_TAG = re.compile(r"\s*(\((part|stage|cohort|period) [A-Z0-9]{1,3}\)|[,-]\s*(part|stage|cohort|period) [A-Z0-9]{1,3})\s*$", re.I)
ROLE_PREFIX = re.compile(r"^\s*(experimental|active comparator|comparator|intervention|investigational product)\s*:\s*", re.I)
# Mapper 0.8: an arm under test that gives one of several treatments, chosen for each participant (NCT04531176 "one of the
# following listed 4 drugs"): a claim naming them all, joined by "and", would state a combination nobody took.
CHOICE_ARM = re.compile(
    r"\b(one of the (following|listed|\w+ (listed|approved|available))|one of (these|those|\d+|two|three|four|five|several) \w*\s?(drugs?|medications?|treatments?|agents?|regimens?|options?)"
    r"|any (one )?of the (following|listed)|(physician|investigator|clinician|doctor)'?s'? (choice|discretion)|at the discretion of the (treating )?(physician|investigator|clinician)"
    r"|choice of (\w+ )?(drugs?|medications?|treatments?|agents?|regimens?))", re.I)
LIST_CHOICE = re.compile(r"(?i)\bone of (the (following|listed)|these|those|\d+|two|three|four|five|several)\b|\bany (one )?of the (following|listed)\b")
# Mapper 0.9: "one of the following" that lists cohorts, groups or doses, or follows "randomised to", is no choice of
# treatment (NCT04577963 "enrolled to one of the following expansion cohorts", NCT02367690 "randomized to one of the
# following treatment groups").
NOT_A_TREATMENT_CHOICE = re.compile(
    r"(?i)\b(randomi[sz]ed|assigned|allocated|enrolled|stratified|entered|placed)( in)? ?to (one of|any (one )?of)\b"
    r"|\bone of the (following|listed)\s+(\w+[\s-]+){0,3}?(cohorts?|groups?|arms?|parts?|strat(a|um)|populations?|indications?"
    r"|tumou?r types?|diseases?|dose levels?|doses|schedules?|sites?|cent(er|re)s?|sequences?)\b")
# Mapper 0.7: the stop reason names only part of a trial with several arms under test (NCT03838848 "Cohort D and E",
# NCT01002339 "in the Cyclosporin A group", NCT05567783 "VIR-2482 1200 mg").
PART_OF_TRIAL = re.compile(
    # "Part A" and "Part 2" are stages of one trial ("Insufficient efficacy ... The study stopped after Part B."), not arms
    r"\b(cohorts?|arms?|groups?|strat(a|um)|sub-?stud(y|ies))\s+([A-Z]|\d+|I{1,3}V?|one|two|three)\b"
    r"|\bexpansion cohorts?\b|\b(combination|monotherapy|single[- ]agent) (therapy |treatment )?(arm|group|cohort|phase|portion)\b"
    r"|\b\d+(\.\d+)?\s?(mg|mcg|µg|g|mg/kg|mg/m2|mg/m²)\b|\b(high|low|higher|lower)[- ]dose (arm|group|cohort)s?\b"
    r"|\bin the (?!(both|all|two|three|each|either|treatment and|study and)\b)[\w\-/() ]{1,40}? (group|arm|cohort)\b", re.I)
WHOLE_TRIAL = re.compile(
    r"\b(both|all|either|each|any|across) (\w+ )?(treatment |study |the )?(arms|groups|cohorts|doses|dose levels|parts|arm|group|cohort)\b"
    r"|\bbetween (the )?(\w+ )?(arms|groups|cohorts)\b|\b(as )?monotherapy (or|and) (in )?combination\b|\bcombination (or|and) monotherapy\b", re.I)
EXTENSION_TITLE = re.compile(r"\b(extension|roll-?over|long[- ]term (follow[- ]?up|safety|treatment)|continuation|follow[- ]?on|OLE)\b", re.I)
PARENT_PHRASE = re.compile(
    r"(?<!this )(?<!the present )(?<!the current )\b(phase (i{1,3}|iv|[1-4][ab]?)|parent|core|main|feeder|lead-?in|double[- ]blind|previous|preceding|pivotal|original|initial|prior)"
    r"(\s+(?!of\b|in\b)[\w-]+){0,3}\s+(study|trial|studies|trials)\b", re.I)
# Names in the stop text that may be another study's: hyphenated capitals (HPS2-THRIVE, PARAGON-HF, DAR-312),
# capitals alone (AURORA, ENHANCE) or a code (FLZ3001). Common abbreviations are not study names.
STUDY_TOKEN = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b|\b[A-Z]{4,}[0-9]*\b|\b[A-Z]{2,}\d{3,}[A-Z0-9]*\b")
NOT_A_STUDY_NAME = {
    "DSMB", "DSMC", "DMC", "IDMC", "IDSMC", "IDMEAC", "SMC", "IRB", "IEC", "FDA", "EMA", "MHRA", "NIH", "NINDS", "NICHD",
    "NHLBI", "NIAID", "NCI", "NIA", "NIMH", "NIDA", "NIAAA", "VA", "SAE", "SAES", "AES", "TEAE", "TEAES", "SUSAR",
    "SUSARS", "DLT", "DLTS", "MTD", "RP2D", "ORR", "PFS", "EFS", "DFS", "OS", "COVID", "COVID-19", "SARS-COV-2", "SARS",
    "HIV", "AIDS", "GVHD", "COPD", "NASH", "MASH", "GERD", "IBS", "ALS", "ADHD", "PTSD", "LVEF", "HFREF", "HFPEF",
    "SAFETY", "PART", "DATA", "NOTE", "PHASE", "STUDY", "TRIAL", "FUTILITY", "COHORT", "LACK", "DRUG", "ARM", "INTERIM",
    "PLACEBO", "NONE", "ONLY", "ALSO", "THIS", "THAT", "WITH", "FROM", "WERE", "WILL", "HAVE", "BEEN", "DUE", "AND",
    "THE", "FOR", "NOT", "PER", "USA", "EU", "UK", "HBA1C", "LDL-C", "HDL-C", "NT-PROBNP", "CD4", "CD8", "PD-1", "PD-L1",
    "HER2", "EGFR", "VEGF", "BRAF", "KRAS", "ALK", "BRCA", "IGF-1", "GH", "PK", "PD", "MRI", "CT", "PET", "ECG", "QTC",
    "FTD-GRN", "FTLD-SB", "NACC", "ADAS-COG", "SMARCB1", "BRD9", "INV-EFS", "E-DMC", "NIH-DSMB", "III-IV", "II-III",
    "I-II", "FEB2026", "TIVA", "FOLFIRI", "FOLFOX", "XELOX", "R-CHOP", "FODMAP", "BHLRM", "SPMS", "RRMS", "AML", "CLL",
    "MDS", "NHL", "HCC", "NSCLC", "SCLC", "RCC", "CRPC", "MCRPC", "TNBC", "DLBCL",
}
# A name is used as a study's when the text calls it one ("the AURORA study", "Study DAR-312", "In HPS2-THRIVE, …",
# "the primary endpoint of PARAGON-HF", "futile for FLZ3001"), not when it names a drug ("lack of efficacy of GSK2798745").
STUDY_CONTEXT_AFTER = re.compile(
    r"^\W{0,3}(([\w-]+\s+){0,2}(study|trial|studies|trials|program|programme)\b|((study|trial)('s)?\s+)?(results?|data|findings?|part\s+\w+)\b"
    r"|(was|were) (stopped|terminated|halted|discontinued|negative|not met)\b|(did not|failed to) (meet|show|demonstrate|achieve)\b)", re.I)
STUDY_CONTEXT_BEFORE = re.compile(
    r"(\b(study|trial|protocol)\s+|^\s*in\s+|\b(results? (of|from)|analys[ie]s of|data (of|from)|futile for)\s+(the\s+)?)$", re.I)
TITLE_PARENT = r"(after|completed|completing|completion of|from|extension (study )?(to|of|for)|roll-?over|follow[- ]?up (of|to)|participated in|enrolled in|prior|previous|parent|feeder|core|lead-?in)\b[^.]{0,90}"

# Fix 4: categories that say nothing about why the study stopped.
EMPTY_REASONS = {"Invalid Reason", "No Context"}
# Fix 3: a withdrawn trial never enrolled anyone, so it cannot count against the claim.
HOLD = "held for review"
OUTSIDE_READ = "resting on another study's result"
# mapper 0.13 (round 5, L-ctgov-62, 63, 66, 68): the stop read across the registry's other entries (format 0.1.3): another
# trial of the same drug, the same organisation's decision or an extension's parent trials (ctgov/outside.py)
OUTSIDE_ACROSS_READ = "resting on evidence from outside this trial"
# mapper 0.13 (L-ctgov-45): an operation or radiation named beside drugs in a safety claim
OPERATION_NAME = re.compile(r"(?i)surg|resection|radiation|radiotherapy|irradiation|transplant|\boperation")
# Mapper 0.3 (full-run fixes): why a trial is held for a person instead of mapped.
HOLD_SUCCESS = f"{HOLD}: the stop reason reads like success"
HOLD_WITHDRAWN = f"{HOLD}: withdrawn before enrolling, yet classed as negative or safety"
HOLD_NOBODY = f"{HOLD}: terminated with nobody enrolled, yet classed as negative or safety"
HOLD_OUTSIDE = f"{HOLD}: the stop reason rests on evidence from outside this trial"
HOLD_TOO_FEW = f"{HOLD}: the failure may come from too few events or participants, not the treatment"
HOLD_CONTROL_ARM = f"{HOLD}: the stop reason puts the failure or harm in the control arm"
HOLD_HARM_DENIED = f"{HOLD}: classed as safety, yet the stop reason denies harm"
HOLD_LOW_SCORE = f"{HOLD}: the classifier is not sure enough to count it against the claim"
HOLD_NO_FAILURE = f"{HOLD}: the stop reason does not say the treatment failed or caused harm"
# Mapper 0.7 (Day 7 review).
HOLD_NO_ASSESSMENT = f"{HOLD}: the stop reason says the trial could not assess the effect"
HOLD_HARM_DOUBTED = f"{HOLD}: classed as safety, yet the stop reason doubts the harm"
HOLD_FUTILITY_UNCLEAR = f"{HOLD}: futility is given beside recruitment or feasibility, with no failure of the treatment stated"
HOLD_HEAD_TO_HEAD = f"{HOLD}: the trial compares treatments with each other, so a claim naming them all would misstate it"
HOLD_BACKGROUND = f"{HOLD}: every treatment named is also given in a control arm, so what was tested cannot be told from the registry"
HOLD_PART = f"{HOLD}: the stop reason names only part of a trial with several arms under test"
# Mapper 0.8 (fix round after the Day 7 runs)
HOLD_CHOICE = f"{HOLD}: the arm under test gives one of several treatments, chosen for each participant, so a claim naming them all would misstate it"
HOLD_UNCLAIMED = f"{HOLD}: the stop reason names a treatment the claim does not, so the failure or harm may not be the claimed treatment's"
# mapper 0.10 (baseline reader audit, 1 Dec 2026)
HOLD_FACTORIAL = f"{HOLD}: a factorial trial tests each of its treatments on its own, and the stop reason does not say which failed or did harm"
HOLD_SAME = f"{HOLD}: every arm gets the treatment named; the arms compare doses, routes or schedules of it, so a claim about the treatment would misstate the trial"
HOLD_TITLE = f"{HOLD}: the title names a treatment the registry's interventions do not list, so the claim cannot name what was given"
HOLD_PILOT = f"{HOLD}: the stop reason names a pilot's stop/go or progression criteria, not a failure of the treatment"
HOLD_OWN_STUDY = f"{HOLD}: the stop reason was read as resting on another study, but the study it names is this trial's own"
HOLD_NO_DATA = f"{HOLD}: the trial could not give the finding its stop reason states (it measured only drug levels, or nobody received the treatment)"
HOLD_INVERTED = f"{HOLD}: the comparator arm is named for the treatment the registry's arms give as added, so which was added cannot be told"
HOLD_ADDON_HARM = f"{HOLD}: every arm gets the trial's main treatment, the stop for harm names no treatment, so the harm cannot be put on the one added"
# Fix 3 (full run): below this score the classifier's Negative or Safety is not trusted. In the full run,
# 429 of 3,349 "counts against" records rested on 0.5 to 0.7, where the misreads clustered.
YES_MIN_SCORE = 0.7
YES_CATEGORIES = {"Negative", "Safety and Side Effects"}
# Fix 8 (full run): entries in the registry's conditions field that are really arms, controls or design words.
NOT_A_CONDITION = re.compile(
    r"\b(placebo|sham)\b|^(double|single|triple|quadruple)[- ]blind\b|\b(double|single)[- ]blind (design|study|trial)\b"
    r"|^(randomi[sz]ed|controlled|crossover|open[- ]label|parallel)( (design|study|trial|controlled))?$|-controlled$"
    r"|\b\d+(\.\d+)?\s?(mg|mcg|µg|ug|ml|iu|mg/kg|mg/m2)\b"  # a dose is a product, not a condition
    # Mapper 0.8: a tracer (NCT05023291 lists only "Fluorodeoxyglucose F18"), what the trial measures (NCT00870441
    # "Safety of ASP2151") or a drug interaction (NCT05494866 "CYP3A Inhibitor") is not a condition
    r"|^\s*(\[?18F\]?-?)?(fluorodeoxyglucose|FDG)(\s*\(?(F|F-)?18\)?)?\s*$|^\s*(safety|efficacy|tolerability|pharmacokinetics?|pharmacodynamics?)( (and|of|in)\b.*)?$"
    r"|^\s*CYP\w*\s+(inhibitors?|inducers?|substrates?)\s*$",
    re.I,
)
# Arm labels that name an arm as a control or as the active one, rather than by the people in it.
ARM_WORDS = re.compile(r"(active|experimental|control|sham|placebo|intervention|treatment|usual care|standard care)\b", re.I)
# Fix 5: conditions that mean healthy volunteers.
HEALTHY = re.compile(r"(?i)healthy( (volunteers?|subjects?|participants?|adults?|individuals?|people|controls?))?")


class Reason(str):
    """A skip or hold reason; `detail` holds the words in the source that triggered it, for the reviewer."""
    detail: str | None = None

    def __new__(cls, text: str, detail: str | None = None):
        r = super().__new__(cls, text)
        r.detail = detail
        return r


def norm_label(label: str) -> str:
    words = [w for w in re.split(r"[^a-z0-9]+", label.lower()) if w and w not in ("and", "or")]
    return "".join(words).replace("enrollment", "enrolment")


LABEL_INDEX = {norm_label(c): c for c in CATEGORIES}


def to_categories(raw_labels: list[str]) -> list[str]:
    """Classifier label names -> our category names. An unknown label is an error, never a guess."""
    out = []
    for raw in raw_labels:
        key = norm_label(raw)
        if key not in LABEL_INDEX:
            raise ValueError(f"unknown stop-reason label from classifier: {raw!r}")
        if LABEL_INDEX[key] not in out:
            out.append(LABEL_INDEX[key])
    return out


def _get(d: dict, *path, default=None):
    for p in path:
        if not isinstance(d, dict) or p not in d:
            return default
        d = d[p]
    return d


def balanced(s: str) -> str:
    """Close a bracket a cut left open, so what DeepFind writes after it does not read as inside it (mapper 0.5:
    126 summaries such as "CRT devices with ventricular rate regulation [VRR] (CE… in Atrial Fibrillation")."""
    stack = []
    for ch in s:
        if ch in "([":
            stack.append(")]"["([".index(ch)])
        elif ch in ")]":
            if not stack or stack[-1] != ch:
                return s                             # the registry's own mismatch ("[CCR)") is left as written
            stack.pop()
    return s + "".join(reversed(stack))


def _short(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    for r in range(limit - 1, limit - 8, -1):
        cut = balanced(text[:r].rsplit(" ", 1)[0].rstrip(",;:") + "…")
        if len(cut) <= limit:
            return cut
    return cut


def _quoted(x: str) -> str:
    """Mapper 0.9: a name with a comma in it is quoted, so a sentence shows where it ends ("In Respiratory Distress
    Syndrome, Adult, Albuterol Sulfate meets ...", NCT00434993, could not be read)."""
    return f'"{x}"' if "," in x and '"' not in x else x


def _listing(items: list[str], keep: int, limit: int, noun: str, more: bool = True, quote: bool = False,
             conj: str = "and") -> str:
    """noun is the plural; fix 6: one left over reads '(and 1 more intervention)'.
    more=False leaves out the '(and N more …)' count (the full list stays in the record)."""
    # Each name as a sentence can carry it: a bracket the registry leaves open is closed ("Densiron [(F6H8)") and a
    # trailing comma or colon is dropped ("eicosapentaenoic acid (EPA), in …"); the registry's own lists stay as they are.
    # mapper 0.6: a full stop that ends a name ends nothing in the sentence ("Hematopoietic stem cell transplantation. meets",
    # about 250 sentences in the 0.5 run); an ellipsis from a cut stays
    shown = [balanced(_short(x, limit).rstrip(",;:. ")) for x in items[:keep]]
    if quote:
        shown = [_quoted(x) for x in shown]
    text = f" {conj} ".join(shown) if len(shown) <= 2 else ", ".join(shown[:-1]) + f" {conj} " + shown[-1]
    rest = len(items) - len(shown)
    if not rest or not more:
        return text
    return text + f" ({conj} {rest} more {noun if rest > 1 else noun[:-1]})"


# Mapper 0.7 (Day 7 review): outcome measures that are not about whether the treatment works.
SAFETY_MEASURE = re.compile(
    r"adverse (events?|reactions?|effects?)|\b(T?E?AEs?|SAEs?|TEAEs?)\b|safety|tolerab\w*|dose[- ]limiting|\bDLTs?\b|toxicit\w*"
    r"|maximum(ly)? tolerated|\bMTD\b|side[- ]effects?|treatment[- ]emergent|laborator(y|ies) (tests?|values?|parameters?|abnormalit\w*|assessments?)"
    r"|clinical laboratory|vital signs?|physical exam\w*|\bECGs?\b|electrocardiogra\w*|recommended phase (2|ii) dose|\bRP2D\b"
    # mapper 0.8: NCT03107052 "Potentially Clinically Significant Abnormal Laboratory Results" read as an efficacy measure
    r"|laborator(y|ies) results?|abnormal laborator\w*|clinically significant (abnormal\w*|changes?)|suicid\w*|\bC-SSRS\b"
    r"|injection[- ]site reactions?|anti-?drug antibod\w*"
    # mapper 0.11: NCT01114503 "Number of Participants With Laboratory Clinical Chemistry Abnormalities"
    r"|laborator\w* (\w+ ){0,3}abnormalit\w*"
    # mapper 0.13.1 (A-93): how many stopped or had their dose cut is tolerability, not whether it works (NCT04801641
    # "Number of Dropouts Per Treatment Arm", NCT02630251 "Number of Participants With Dose Delays and Reduction")
    r"|drop-?outs?\b|dose (delays?|reductions?|interruptions?|modifications?)"
    r"|(withdrawn|withdrawals?|discontinu\w*) (due to|because of) (an? )?(adverse|toxicit|side[- ]effect|intoleran|safety)", re.I)
# Mapper 0.11 (round-2 audit): an outcome is about safety when its safety words come before anything it measures for whether
# the treatment works. NCT01866709 "Change in Serum Potassium Levels ..." also names adverse events, and NCT00414869 "The HVPG
# will be evaluated ... after the Maximal Tolerated Dose", were read as measuring only safety.
EFFICACY_CUE = re.compile(
    r"(?i)\b(response|remission|survival|progression|pressure|gradient|HVPG|potassium|glucose|HbA1c|ha?emoglobin|score|scale"
    r"|viral load|healing|pain|symptoms?|relapse|recurrence|weight|FEV1|efficacy|C-reactive|CRP|tumou?r size|cure|eradication)\b")


def _is_safety(m: str) -> bool:
    hit = SAFETY_MEASURE.search(m or "")
    if not hit:
        return False
    cue = EFFICACY_CUE.search(m)
    return not (cue and cue.start() < hit.start())
PK_MEASURE = re.compile(
    r"pharmacokinetic|\bPK\b|\bC ?max\b|\bT ?max\b|\bAUC|area under the (plasma )?(concentration|curve)|half[- ]life|\bt ?1/2\b"
    r"|plasma (concentration|level)s?|serum (concentration|level)s? of (the )?(study )?drug|(drug|plasma|renal|total body|apparent|systemic) clearance"
    r"|bioavailab\w*|trough concentration|\bC ?min\b"
    # mapper 0.13.1 (A-93): NCT01359579 "Measure of blood and urine levels of varespladib", NCT03743246 "Concentration of
    # JCAR017 in Peripheral Blood"
    r"|(blood|urine|urinary|plasma|serum)( and (blood|urine|urinary|plasma|serum))? (levels?|concentrations?) of (?!glucose|"
    r"potassium|sodium|hemoglobin|haemoglobin|cholesterol|creatinine|lactate|bilirubin|calcium|phosph)\w"
    r"|\bconcentrations? of \S+ in (peripheral )?(blood|plasma|serum)", re.I)
# Mapper 0.8: an area under a curve of the body's own response is about whether it works, not the drug's levels
# (NCT00891995 "C-peptide Average Area Under the Curve", NCT01311674 "Anti-HBs Antibody Titers AUC").
RESPONSE_CURVE = re.compile(
    r"c-?peptide|glucose|insulin (secretion|response|sensitivity)|antibod\w*|titers?|titres?|\bresponse\b|pain|symptom|score|\bFEV|lung function"
    r"|biomarker|hormone|\bLH\b|cortisol|\bIg[AEGM]\b|neutrali[sz]\w*|viral load|blood pressure|heart rate", re.I)


def _is_pk(measure: str) -> bool:
    m = PK_MEASURE.search(measure)
    if not m:
        return False
    if re.match(r"(?i)\bAUC|area under", m.group(0)):
        # NCT04628481 "2-hour Area Under the Concentration-time Curve (AUC) of C-peptide": the body's response
        return not RESPONSE_CURVE.search(measure)
    return True


def _claim(title: str, intv_text: str, primaries: list[str], cats: list[str], counts: str, entry: str | None = None) -> str:
    """Mapper 0.7 (Day 7 review, format answer): a stopped trial's claim follows its stop reason.

    In the 0.6 run 273 trials stopped for lack of efficacy had a claim naming a safety measure (so the record read
    as "failed its adverse-event outcome") and 340 stopped for safety named an efficacy measure they may never
    have measured. Lack of efficacy or futility: the first primary outcome that is about whether it works; without
    one, that it shows a benefit. Safety: that it can be used safely as tested. Any other reason: what the trial
    measured, the first primary outcome about whether it works, else its safety."""
    # a measure the registry ends with a full stop must not end the claim with two (2,417 claims in the full run, mapper 0.3)
    measures = [x.rstrip(".:;, ") for x in primaries]
    efficacy = [m for m in measures if not _is_safety(m) and not _is_pk(m)]
    safety_only = bool(measures) and not efficacy and any(_is_safety(m) for m in measures)
    # mapper 0.8: what the primary outcomes measure when none is about whether it works
    has_pk = any(_is_pk(m) and not _is_safety(m) for m in measures)
    only = ("safety and drug levels in the body" if safety_only and has_pk else "safety" if safety_only
            else "drug levels in the body")
    # mapper 0.11: the trial named by its own title, so the claim says who was tested in the registry's words
    # mapper 0.13 (round 5): a trial whose claim would be another's word for word names its registry entry (entry)
    lead = f"In the trial \"{title}\"" + (f" ({entry})" if entry else "") + f", {intv_text}"
    safe = "can be used safely as tested"
    if efficacy:
        # mapper 0.11 (round-2 audit): the count is of every other primary outcome (NCT03635073 said "and 4 more" of 28)
        # round 4 (L-ctgov-43): only the one named leaves the count; NCT03889704 lists two "Jaw Opening" outcomes and a
        # questionnaire, and removing every copy of the name said "and 1 more"
        rest = list(measures)
        rest.remove(efficacy[0])
        works = f"meets this trial's primary outcome: {_listing([efficacy[0]] + rest, 1, 200, 'primary outcomes').rstrip('.:;, ')}"
    elif measures and not safety_only:  # pharmacokinetic measures only: what the trial measured
        works = f"meets this trial's primary outcome: {_listing(measures, 1, 200, 'primary outcomes').rstrip('.:;, ')}"
    elif safety_only:
        works = f"shows a benefit (this trial's primary outcomes measure only {only})"
    else:
        works = "shows a benefit"
    reasons = set(cats)
    if counts == "yes":
        harm = "Safety and Side Effects" in reasons
        fails = "Negative" in reasons
        if fails and measures and not efficacy:
            # mapper 0.8: NCT02041091, stopped for lack of efficacy, had the claim "meets this trial's primary outcome:
            # Pharmacokinetics (PK): Maximum Concentration": a failure to work is not a failure of drug levels
            works = f"shows a benefit (this trial's primary outcomes measure only {only})"
        if harm and fails:
            return f"{lead} {works}, and {safe}." if not works.startswith("shows a benefit (") else f"{lead} shows a benefit and {safe}."
        if harm:
            return f"{lead} {safe}."
        return f"{lead} {works}."
    if safety_only:
        return f"{lead} {safe}."
    return f"{lead} {works}."


def draft_number(nct: str) -> int:
    """Fix 7: the draft ID comes from the NCT number, so the same trial keeps the same draft ID in every run."""
    return nrr.DRAFT_FROM + int(nct[3:])


# An arm label that names only a placebo ("Placebo", "Group 2: Single dose Placebo"); "Placebo-Escitalopram" or
# "K-645 100 mg - Placebo - K-645 10 mg" are crossover sequences, and "Placebo-Controlled …" names the design.
PLACEBO_LABEL = re.compile(
    r"^\s*([\w.]+(\s+\w+)?\s*[:)]\s*)?((single|double)[- ]dose |matching |matched |oral |iv |topical )*(placebos?|sham|vehicle|dummy)"
    r"( (group|arm|comparator|control|only|alone|injections?|infusions?|tablets?|capsules?|solution|cream|gel|procedure))?\s*$", re.I)


def _arm_is_control(a: dict) -> bool:
    """Mapper 0.7: a comparator arm by type, an arm labelled as a control, or an experimental arm labelled as placebo."""
    label = a.get("label") or ""
    if a.get("type") in COMPARATOR_ARMS:
        return True
    if PLACEBO_LABEL.search(label):
        return True
    return a.get("type") != "EXPERIMENTAL" and bool(ARM_CONTROL_LABEL.search(label)) and not ARM_ACTIVE_LABEL.search(label)


def _arm_is_placebo(a: dict) -> bool:
    label = a.get("label") or ""
    return a.get("type") in PLACEBO_ARMS or bool(PLACEBO_LABEL.search(label))


def _label_control(a: dict) -> bool:
    label = a.get("label") or ""
    return bool(ARM_CONTROL_LABEL.search(label)) and not ARM_ACTIVE_LABEL.search(label)


def _drop_ancillary(picked: list[dict], arms: dict | None = None) -> list[dict]:
    """Study procedures are left out when anything else is named; when only procedures are named they stay.
    Mapper 0.9.1: a procedure given only in arms that give no treatment is what those arms test, not an assessment
    (NCT00755599 compares "no-stirrup vaginal examination" with "Vaginal speculum examination done with stirrups";
    NCT04180566 "Ultrasound Examination" with antenatal testing): 0.9 left it out and the comparison read as one treatment.
    A procedure every arm gets beside the treatment is still left out (NCT02710422's EPIC 26 and PSA measurement)."""
    anc = [i for i in picked if ANCILLARY.search(signals.clean(i["name"]) or "") or ANCILLARY.search(_strip_tags(signals.clean(i["name"]) or ""))]
    if not anc or len(anc) == len(picked):
        return picked
    treated = {l for i in picked if i not in anc for l in (i.get("armGroupLabels") or [])}
    # Mapper 0.9.2: not when the treatment is given in an arm filed as experimental and the procedure's own arms are not. In the
    # 0.9.1 run NCT00873886 claimed "Oseltamivir (Tamiflu) and Blood Draws" (blood draws in an "Esterase" arm filed as other),
    # NCT04354025 the donor's leukapheresis beside the recipient's chemotherapy and NK cells, NCT03694548 a survey beside a yoga programme.
    tested = any(((arms or {}).get(l) or {}).get("type") == "EXPERIMENTAL" for l in treated)

    def own_arm(i: dict) -> bool:
        labels = set(i.get("armGroupLabels") or [])
        if not arms or not labels or labels & treated:
            return False
        return not tested or any((arms.get(l) or {}).get("type") == "EXPERIMENTAL" for l in labels)

    own = [i for i in anc if own_arm(i)]
    return [i for i in picked if i not in anc or i in own]


def _measure_arm(a: dict, arms: dict) -> bool:
    """Mapper 0.9.2: the arm's description says it measures before and after another arm's treatment, naming that arm."""
    d = a.get("description") or ""
    if not MEASURE_ARM.search(d):
        return False
    return any(o is not a and o.get("label") and re.search(r"(?i)(?<![\w-])" + re.escape(o["label"]) + r"(?![\w-])", d)
               for o in arms.values())


def _arms(ps: dict) -> dict:
    aim = ps.get("armsInterventionsModule") or {}
    return {a.get("label"): a for a in (aim.get("armGroups") or []) if a.get("label")}


def _arms_of(i: dict, arms: dict) -> list[dict]:
    return [arms[l] for l in (i.get("armGroupLabels") or []) if l in arms]


def treatments(ps: dict) -> tuple[list[dict], str]:
    """Fix 1: the interventions under test, using the registry's arm types.

    Returns (interventions, how): 'arms' when picked from the arms under test, 'names' when the registry
    gives no arm under test (or no usable arms) and controls are dropped by name and by arm.
    Mapper 0.7 (Day 7 review): an arm labelled as placebo or as a control is a control whatever its type;
    when every arm is filed as a comparator (NCT00403806 lists its dexamethasone arms as active comparators),
    what only a placebo arm gets (saline) is never the treatment, and an arm labelled as standard care gives
    way to the others (NCT02326675); study procedures are not treatments when anything else is named."""
    aim = ps.get("armsInterventionsModule") or {}
    interventions = [_bracket_named(i) for i in (aim.get("interventions") or []) if i.get("name") and not PLACEBO.search(i["name"])]
    def _named_control(i: dict) -> bool:
        # mapper 0.9.2: also behind a part tag ("Phase 1 - Control", NCT05449665)
        c = signals.clean(i["name"]) or ""
        return any(CONTROL_NAME.search(x) or GROUP_LABEL.search(x) for x in {c, _strip_tags(c)})
    usable = [i for i in interventions if not _named_control(i) and not _group_only(i["name"])]
    arms = _arms(ps)
    if arms:
        meas = {l for l, a in arms.items() if _measure_arm(a, arms)}
        rest = [i for i in usable if not (i.get("armGroupLabels") and set(i["armGroupLabels"]) <= meas)]
        if meas and rest:
            usable = rest
    if arms and any(i.get("armGroupLabels") for i in interventions):
        # Fix 1b: a control-sounding name is never the treatment, even when the registry files it under an
        # experimental arm (NCT04093557 lists "Typical Standard of Care" as experimental).
        in_test = [i for i in usable if any(not _arm_is_control(a) for a in _arms_of(i, arms))]
        only_test = [i for i in in_test if not any(_arm_is_control(a) for a in _arms_of(i, arms))]
        if only_test:
            return _drop_ancillary(only_test, arms), "arms"
        if in_test:
            return _drop_ancillary(in_test, arms), "arms"
        # no arm under test: leave out what only placebo arms get, then prefer arms not labelled as standard care
        not_placebo = [i for i in usable if not _arms_of(i, arms) or any(not _arm_is_placebo(a) for a in _arms_of(i, arms))]
        preferred = [i for i in not_placebo if _arms_of(i, arms) and all(not _label_control(a) for a in _arms_of(i, arms))]
        # every arm filed as a placebo comparator (NCT00370942 files its three GW823093C arms so) says nothing
        return _drop_ancillary(preferred or not_placebo or usable, arms), "names"
    return _drop_ancillary(usable), "names"


def _group_only(name: str) -> bool:
    """Mapper 0.9: a group, cohort or phase tag followed only by words about the design or the participants."""
    m = GROUP_TAG.match(signals.clean(name) or "")
    if not m:
        return False
    words = re.findall(r"[^\W_]+", m.group("rest").lower())
    return all(w in DESIGN_WORDS or re.fullmatch(r"\d+[a-z]?|[a-z]|[ivx]+", w) for w in words)


def _bracket_named(i: dict) -> dict:
    """Mapper 0.9: a group label whose brackets name the treatment gives the brackets as its name ("Group A (Exparel
    plus supraclavicular block)", NCT04540848; "Part 1 (STI-6129)", NCT05519527): 0.8 left these trials with no treatment.
    Brackets that only describe the group ("Cohort 1 (triple-drug group)") name none."""
    m = re.match(r"(?i)^\s*(cohort|group|arm|part|phase|stage|period)\s*([0-9]+[a-z]?|[A-Z]|[IVX]+)\b\s*\(([^()]+)\)\s*$",
                 signals.clean(i["name"]) or "")
    if not m:
        return i
    inner = m.group(3).strip()
    if all(w in GENERIC_WORDS or w.isdigit() for w in re.findall(r"[^\W_]+", inner.lower())):
        return i
    return {**i, "name": inner}


def _drop_challenge(ps: dict, active: list[dict]) -> list[dict]:
    """Mapper 0.9: a drug the title says induces the condition studied is the challenge, not the treatment (NCT02918266
    "TAK-071 Scopolamine-Induced Cognitive Impairment Study" claimed "Scopolamine and TAK-071"), when anything else is named."""
    idm = ps.get("identificationModule") or {}
    title = " ".join(x for x in (idm.get("briefTitle"), idm.get("officialTitle")) if x)
    rest = []
    for i in active:
        words = re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", signals.clean(i["name"]) or "")
        w = re.escape(words[0]) if words else None
        challenge = (re.compile(rf"(?i)\b{w}[- ]induced\b(?!\s+(\w+\s+)?(response|remission|improvement|benefit))"
                                rf"|\b(induced|caused) by {w}\b|\b{w}[- ]challenge\b") if w else None)
        # a drug the title also names in its own right is the one tested (NCT01809340 "The Effect of Minocycline on
        # Relapse After Successful Intravenous Ketamine/Minocycline-induced Symptoms Response")
        if challenge and challenge.search(title) and not re.search(rf"(?i)\b{w}\b", challenge.sub(" ", title)):
            continue
        rest.append(i)
    return rest if rest and len(rest) < len(active) else active


def _with_or_without(ps: dict, active: list[dict], picked_by: str) -> tuple[list[str], list[str], str] | None:
    """Mapper 0.9: when the arms under test give the same treatments, one of them alone and the others with something
    added, and no arm is filed as the control, the registry cannot say which is new: the shared treatments
    (NCT03323398 mRNA-2416, alone and with durvalumab) or the added one (NCT06571708 fianlimab, added to gemcitabine,
    cisplatin and cemiplimab). 0.8 named them all in registry order, so the claim read "Gemcitabine and Cisplatin (and 2
    more interventions)" for a fianlimab trial; 0.7 dropped the shared ones, so it read "durvalumab" for mRNA-2416. The
    claim says what the arms gave, as these trials' own titles do: "<shared> with or without <added>". Returns (shared
    names, added names, "and" or "or"); None otherwise. Not for a crossover, where every participant gets every arm."""
    if _get(ps, "designModule", "designInfo", "interventionModel") == "CROSSOVER":
        return None
    arms = _arms(ps)
    sets = _test_arm_sets(ps, active, picked_by)
    if len(sets) < 2:
        return None
    common = set.intersection(*sets)
    if not common or not any(x - common for x in sets):
        return None
    alone = [a for a in arms.values() if {i["name"] for i in active if a.get("label") in (i.get("armGroupLabels") or [])} == common
             and not (_arm_is_placebo(a) or _label_control(a))]
    if not (alone and all(a.get("type") in (None, "EXPERIMENTAL", "OTHER") for a in alone)):
        return None
    shared = _claim_names([i for i in active if i["name"] in common])
    adds = []
    for x in sets:
        if x - common and (x - common) not in adds:
            adds.append(x - common)
    first = {n.lower() for n in shared}
    if len(adds) > 1 and all(len(d) == 1 for d in adds):  # each arm adds a different one: "with or without A or B"
        added, conj = _claim_names([next(i for i in active if i["name"] == next(iter(d))) for d in adds]), "or"
    else:
        added, conj = _claim_names([i for i in active if i["name"] not in common]), "and"
    added = [n for n in added if n.lower() not in first]
    # the same drug in another form or dose is no added treatment (NCT02058407 "GSK2793660 capsule" and "GSK2793660 solution")
    if all(_norm_treatment(n) in {_norm_treatment(x) for x in shared} for n in added):
        return None
    return (shared, added, conj) if shared and added else None


def _names_text(names: list[str], split, keep: int, limit: int, more: bool = True) -> str:
    """The treatments as a sentence names them (mapper 0.9: "<shared> with or without <added>" where that applies)."""
    if split:
        shared, added, conj = split
        return (f"{_listing(shared, keep, limit, 'interventions', more, quote=True)} with or without "
                f"{_listing(added, keep, limit, 'interventions', more, quote=True, conj=conj)}")
    return _listing(names, keep, limit, "interventions", more, quote=True)


def _subject(names: list[str], split, background: list[str], factorial: bool, keep: int, limit: int, more: bool = True,
             separate: bool = False, together: bool = False) -> str:
    """Mapper 0.10: the treatments as the claim names them, with what they were added to, and a factorial trial's factors said
    to be tested each on its own. Mapper 0.11 (round-2 audit): treatments no arm gives together are said to be given in arms of
    their own (NCT05812183 "Bariatric surgery and Medical weight loss" read as one combined treatment)."""
    t = _names_text(names, split, keep, limit, more)
    if background:
        t += " added to " + _listing(background, keep, limit, "treatments", more, quote=True)
    if factorial and len(names) > 1:
        t += " (each tested on its own)"
    elif separate and len(names) > 1 and not split and not background:
        t += " (each in arms of its own)"
    elif together and len(names) > 1 and not split and not background and not factorial:
        # mapper 0.13 (L-ctgov-61): treatments one arm gives together are one combination; "X and Y meets" read as either.
        # Only where the registry's arms show it: an entry without arms says nothing of how they were given.
        t = "the combination of " + t
    return t


def _together_arms(ps: dict, active: list[dict]) -> bool:
    """Mapper 0.13: one arm gives every claimed treatment, by the registry's own arm labels; or the entry lists no arms
    and files the trial as one group (DF000000002717, "Etoposide, Oxaliplatin and Capecitabine", single group)."""
    arms = _arms(ps)
    if len(active) < 2:
        return False
    if not arms:
        return _get(ps, "designModule", "designInfo", "interventionModel") == "SINGLE_GROUP"
    together = [lab for lab in arms if all(lab in (i.get("armGroupLabels") or []) for i in active)]
    # mapper 0.13.1 (A-93): an arm that gives one or another of them gives no combination (NCT01009346 "cisplatin/
    # carboplatin", "cisplatin or carboplatin")
    words = [re.escape(signals.clean(i.get("name") or "").split(" ")[0]) for i in active]
    for lab in together:
        text = " ".join([lab, arms[lab].get("description") or "", _get(ps, "identificationModule", "officialTitle") or ""])
        if any(re.search(r"(?i)" + a + r"\w*\s*(?:/|\bor\b|\beither\b)\s*" + b, text) for a in words for b in words if a != b):
            return False
    return bool(together)


# mapper 0.13 (round 5): a stop for lack of effect or for harm in one cohort, part or arm of the trial (DF000000010477,
# "Lack of efficacy in Cohort 2; slow enrollment in Cohort 1")
PART_FAILED = re.compile(r"(?i)(?:lack of (?:efficacy|activity|response|benefit|effect)|futil\w*|ineffective\w*|toxicit\w*|"
                         r"no (?:efficacy|activity|response|benefit)|safety (?:concerns?|issues?|signals?))\s+(?:in|for|of|within)\s+"
                         r"(?:the\s+)?((?:cohort|part|arm|group|stage|stratum)\s*[0-9A-Z]{1,3})\b")


def _failed_part(ps: dict, why: str) -> str | None:
    """The trial's own arm label for the cohort, part or arm whose stop the reason names, where the arms name it."""
    m = PART_FAILED.search(why or "")
    arms = _arms(ps)
    if not m or len(arms) < 2:
        return None
    part = re.sub(r"\s+", " ", m.group(1)).lower()
    hits = [lab for lab in arms if re.match(re.escape(part) + r"(?![0-9A-Za-z])", re.sub(r"\s+", " ", lab).lower())]
    return hits[0] if len(hits) == 1 else None


NOT_A_COMPARATOR = re.compile(r"(?i)placebo|sham|saline|vehicle|standard of care|usual care|control|observation|no intervention"
                              r"|no treatment|best supportive care|watchful")


def _compared_with(ps: dict, active: list[dict]) -> list[str]:
    """Mapper 0.13 (L-ctgov-7): what a randomised trial with no placebo, sham or untreated arm compared its treatment with:
    the treatments only its other arms give. "Tissue Adhesive meets this trial's primary outcome" read as tested against
    nothing (DF000000016685, against sterile strips)."""
    if _get(ps, "designModule", "designInfo", "allocation") != "RANDOMIZED" or \
            _get(ps, "designModule", "designInfo", "interventionModel") == "CROSSOVER":
        return []
    arms = _arms(ps)
    if any(a.get("type") in ("PLACEBO_COMPARATOR", "SHAM_COMPARATOR", "NO_INTERVENTION") for a in arms.values()):
        return []
    mine = {lab for i in active for lab in (i.get("armGroupLabels") or [])}
    names = {signals.clean(i.get("name") or "") for i in active}
    if not mine:
        return []
    # only arms that give a treatment in place of the one tested: not an arm that measures another arm's people
    # (a "Blood Draws" or an MRI arm), nor a study procedure
    theirs = {lab for lab, a in arms.items() if lab not in mine and a.get("type") in ("ACTIVE_COMPARATOR", "OTHER")
              and not _measure_arm(a, arms)}
    others = []
    for i in (ps.get("armsInterventionsModule") or {}).get("interventions") or []:
        labs = set(i.get("armGroupLabels") or [])
        n = signals.clean(i.get("name") or "")
        if labs and labs <= theirs and n and n not in names and n not in others and not ANCILLARY.search(n):
            others.append(n)
    # a named control ("None", "Observation") is never a comparator; a standard treatment named as one is
    # (DF000000016394, "Standard PIV Dressing")
    # mapper 0.13.1 (A-93): never where the title or the tested arm gives a comparator with the treatment ("Doxorubicin vs.
    # Trabectedin Plus Doxorubicin", arm 2 "Docetaxel+Mw"), nor where comparator arms give different things (magrolimab
    # against venetoclax or 7+3 chemotherapy, the physician's choice)
    sets = {frozenset(signals.clean(i.get("name") or "") for i in (ps.get("armsInterventionsModule") or {}).get("interventions") or []
                      if lab in (i.get("armGroupLabels") or [])) for lab in theirs}
    if len(sets) > 1:
        return []
    title = " ".join([_get(ps, "identificationModule", "briefTitle") or "", _get(ps, "identificationModule", "officialTitle") or ""])
    mine_text = " ".join(" ".join([lab, arms[lab].get("description") or ""]) for lab in mine if lab in arms)
    for n in others:
        head = re.escape(n.split(" ")[0])
        if re.search(r"(?i)(?<![\w-])" + head + r"(?![\w-])", mine_text) or (
                re.search(r"(?i)(?<![\w-])" + head + r"(?![\w-])", title)
                and re.search(r"(?i)\bplus\b|\+|\bcombin\w*|\badd(ed|ing|-on)\b|\bwith or without\b", title)):
            return []
    if not others or any(NOT_A_COMPARATOR.search(n) or PLACEBO.search(n) or
                         (CONTROL_NAME.search(n) and not re.search(r"(?i)^standard\s+(?!of care|care|therapy|treatment)\w", n))
                         for n in others):
        return []
    return others


def _separate_arms(ps: dict, active: list[dict]) -> bool:
    """Every arm gives at most one of the claimed treatments, and at least two arms give one each."""
    arms = _arms(ps)
    if len(active) < 2 or len(arms) < 2:
        return False
    per_arm = [sum(1 for i in active if lab in (i.get("armGroupLabels") or [])) for lab in arms]
    return max(per_arm) <= 1 and sum(1 for n in per_arm if n == 1) >= 2


def _norm_treatment(name: str) -> str:
    """A treatment's name without its dose or regimen, to tell dose arms of one drug from different drugs."""
    n = re.sub(r"\([^)]*\)", " ", (name or "").lower())
    n = re.sub(r"\b\d+(\.\d+)?\s?(mg|mcg|µg|ug|g|ml|iu|mg/kg|mg/m2|%|units?)\b|\b(low|high|medium|mid|standard)[- ]dose\b|\bdose\b", " ", n)
    words = re.findall(r"[a-z][a-z0-9-]+", n)
    return words[0] if words else n.strip()


STRATEGY_WORDS = re.compile(
    r"\b(continu\w*|cessation|discontinu\w*|withdraw\w*|withhold\w*|stop\w*|early|late|delayed|immediate|deferred|restrictive"
    r"|liberal|conservative|aggressive|intensive|intensified|reduced|short|long|proactive|reactive|guided)\b", re.I)


def _strategy(name: str) -> tuple:
    """Mapper 0.8: a treatment's first word with the strategy words in its name ("ace-i", {"continuation"})."""
    low = re.sub(r"\b(low|high|medium|mid|standard)[- ]dose\b", " ", (name or "").lower())
    return (_norm_treatment(name), frozenset(w[:6] for w in STRATEGY_WORDS.findall(low)))


def _claim_names(active: list[dict]) -> list[str]:
    """Mapper 0.8: the treatments' names as the claim says them: without the part or arm a registry tags them with
    ("GLWL-01, Part A" and "GLWL-01, Part B" are one treatment), without an arm-role prefix ("Comparator: raltegravir"),
    each once ("dexamethasone" and "Dexamethasone", NCT00403806)."""
    names = []
    for i in active:
        n = signals.clean(i["name"]).strip()
        n = ROLE_PREFIX.sub("", PART_TAG.sub("", n)).strip() or n
        n = _strip_tags(n)  # mapper 0.9: "Part 1 Blinded - AL001"; 0.9.2: "Part 1 OMS302", "Arm B-Ipilimumab"
        # mapper 0.10: a tag at the end ("Ofatumumab and Bendamustine infusions (Arm A)", "Erector spinae plane block (Group E)")
        # and a dose level in front ("Dose level 1 ONC201 625mg", NCT03791398)
        n = DOSE_LEVEL.sub("", TRAIL_TAG.sub("", n)).strip() or n
        # mapper 0.10: an other name that adds what the name leaves out reads in its place (NCT03791398 lists "ONC201 + Nivolumab"
        # as the other name of each ONC201 dose level; nivolumab is in no intervention's name)
        core = DOSE_TOKENS.sub(" ", n).split()
        ext = next((o.strip() for o in (i.get("otherNames") or []) if core and core[0].lower() in o.lower()
                    and re.search(r"(?i)\s(\+|plus|and|with)\s|\+", o) and len(o) <= 80), None) if core else None
        if ext:
            n = ext
        # mapper 0.11 (round-2 audit): "Dose Group 1", "Treatment A" name nothing; the registry's other name does (MN-221)
        if re.match(r"(?i)^(dose|group|arm|cohort|treatment|part|level|regimen|study drug|active|experimental|investigational product)\b", n):
            other = next((o.strip() for o in (i.get("otherNames") or []) if o.strip() and not re.match(r"(?i)^(dose|group|arm|cohort|treatment)\b", o.strip())), None)
            if other:
                n = other
        # mapper 0.10: a code the registry also gives a name for reads with it ("DS102 (epeleuton)")
        if CODE_NAME.match(n):
            other = next((o.strip() for o in (i.get("otherNames") or []) if INN.match(o.strip() or "") and o.strip().lower() not in n.lower()), None)
            if other:
                n = f"{n} ({other})"
        if n.lower() not in [x.lower() for x in names]:
            names.append(n)
    # mapper 0.10: doses of one treatment are one treatment ("Atropine 0.1% Ophthalmic Solution" and "Atropine 0.01% ...")
    bare = [re.sub(r"\s+", " ", DOSE_TOKENS.sub(" ", re.sub(r"\([^)]*\d[^)]*\)", " ", x))).strip(" ,-") for x in names]
    if len(names) > 1 and len({b.lower() for b in bare}) == 1 and bare[0]:
        return [bare[0]]
    return names


def _test_arm_sets(ps: dict, active: list[dict], picked_by: str) -> list[set]:
    """The treatments named from `active` that each arm under test gives (arms with none left out)."""
    arms = _arms(ps)
    out = []
    for a in arms.values():
        if _arm_is_placebo(a) or _label_control(a) or (picked_by == "arms" and _arm_is_control(a)):
            continue
        got = {i["name"] for i in active if a.get("label") in (i.get("armGroupLabels") or [])}
        if got:
            out.append(got)
    return out


SEQUENCE_WORDS = re.compile(r"(?i)\b(then|followed by|switch\w*|cross\w*|open[- ]label|extension|OLE|delayed[- ]start|re-?randomi[sz]ed|roll-?over|deferred)\b")


def _background_arm(a: dict) -> bool:
    """Mapper 0.8: an arm that gives the background with a placebo (NCT00430677 "Placebo+Corticosteroids+MMF", filed as
    experimental), or a comparator arm labelled as a control; not a placebo-then-drug arm, whose later drug is the one tested."""
    text = (a.get("label") or "") + " " + (a.get("description") or "")
    if SEQUENCE_WORDS.search(text):
        return False
    label = a.get("label") or ""
    return (_arm_is_placebo(a) or bool(re.search(r"(?i)\b(placebos?|sham|vehicle|dummy)\b", label))
            or (a.get("type") != "EXPERIMENTAL" and _label_control(a)))


def _drop_background(ps: dict, active: list[dict]) -> list[dict]:
    """Mapper 0.8: what a placebo or control arm also gets is the background, when anything else is named. In the 0.7 run
    NCT00430677 (abatacept in lupus nephritis) claimed "Corticosteroids and Mycophenolate mofetil", the background its
    placebo arm, filed as experimental, also got."""
    arms = _arms(ps)
    bg_arms = [a for a in arms.values() if _background_arm(a)]
    if not bg_arms:
        return active
    labels = {a.get("label") for a in bg_arms}
    rest = [i for i in active if not (set(i.get("armGroupLabels") or []) & labels)]
    return rest if rest and len(rest) < len(active) else active


def _drop_shared(ps: dict, active: list[dict], picked_by: str) -> list[dict]:
    """Mapper 0.7: a treatment every arm under test gives is the background when the arms differ by something else
    ("Simvastatin" beside "Extended release niacin + Simvastatin"): the claim names what the arms differ by.
    Mapper 0.8: not when an experimental arm gives the shared treatment alone; it is then the new treatment, tested alone
    and with something added. In the 0.7 run NCT01034657 claimed "Epoetin Alfa" for LBH589 alone or with epoetin alfa,
    stopped for "lack of efficacy of single agent LBH589"; NCT03135028 claimed daunorubicin and cytarabine for
    entospletinib; NCT03323398 durvalumab for mRNA-2416. An arm filed as a comparator that gives it alone still makes it
    the background (NCT01464671 bivalirudin against heparin, both filed as comparators)."""
    arms = _arms(ps)
    sets = _test_arm_sets(ps, active, picked_by)
    if len(sets) < 2:
        return active
    common = set.intersection(*sets)
    if not common or not any(x - common for x in sets):
        return active
    alone = [a for a in arms.values() if {i["name"] for i in active if a.get("label") in (i.get("armGroupLabels") or [])} == common
             and not (_arm_is_placebo(a) or _label_control(a))]
    if alone and all(a.get("type") in (None, "EXPERIMENTAL", "OTHER") for a in alone):
        return active
    return [i for i in active if i["name"] not in common]


def _design_problem(ps: dict, active: list[dict], picked_by: str) -> tuple[str, str] | None:
    """Mapper 0.7 (Day 7 review): (hold reason, detail) when a claim naming `active` would misstate the trial.

    Head to head: randomised arms under test that share no named treatment and have no placebo or control arm
    (NCT02595840 afatinib against pemetrexed): futility there means no difference found, not that both failed.
    Background: every treatment named is also given in a control arm, and the control arm is not a placebo-then-drug
    design (NCT00423189 names ranibizumab, given in both arms; photodynamic therapy was tested)."""
    arms = _arms(ps)
    if not arms:
        return None
    names = {i["name"] for i in active}
    controls = [a for a in arms.values() if _arm_is_control(a)]
    # mapper 0.8: an arm under test that gives one of several treatments, chosen for each participant (NCT04531176)
    for a in arms.values():
        if _arm_is_control(a):
            continue
        given = [i for i in active if a.get("label") in (i.get("armGroupLabels") or [])]
        if len({_norm_treatment(i["name"]) for i in given}) < 2:
            continue
        # the choice is among the arm's treatments: "one of the following" lists them; "at the discretion of the treating
        # physician" counts only in a sentence naming two of them (NCT02907918's discretion is over dose changes)
        for sentence in re.split(r"(?<=[.;])\s+", a.get("description") or ""):
            chosen = CHOICE_ARM.search(sentence)
            if not chosen:
                continue
            if NOT_A_TREATMENT_CHOICE.search(sentence):
                continue
            listed = sum(1 for i in given if _name_words(i) & {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{3,}", sentence)})
            # mapper 0.9: discretion offers a choice only between alternatives (NCT04882072's "glucocorticoid taper at
            # the investigator's discretion" offers none; NCT04971187's "carboplatin or cisplatin" does)
            if LIST_CHOICE.search(sentence) or (listed >= 2 and re.search(r"(?i)\b(or|either)\b", sentence)):
                return HOLD_CHOICE, chosen.group(0)
    design = _get(ps, "designModule", "designInfo") or {}
    aim = ps.get("armsInterventionsModule") or {}
    # background (only when there are arms under test; with none, the registry filed every arm as a comparator)
    # mapper 0.8: not in a single-group design, whose "comparator" arms are cohorts of one regimen (NCT04287894 files
    # cohort 2B, given the same drugs, as an active comparator)
    groups = design.get("interventionModel") != "SINGLE_GROUP"
    if picked_by == "arms" and groups and controls and all(any(_arm_is_control(a) for a in _arms_of(i, arms)) for i in active):
        # mapper 0.8: "then", "followed by" and "after week" explain a control arm only beside a placebo, a sham or a wait:
        # NCT01450696's standard-dose trastuzumab arm reads "a loading dose of 8 mg/kg ... followed by 6 mg/kg"
        crossover = re.compile(r"(?i)\b(switch\w*|cross\w*|open[- ]label|extension|OLE|delayed[- ]start|delayed|deferred|differed|wait[- ]?list\w*|re-?randomi[sz]ed|roll-?over)\b")
        sequence = re.compile(r"(?i)\b(then|followed by|after week)\b")
        waiting = re.compile(r"(?i)\b(placebos?|sham|vehicle|dummy|no (treatment|intervention)|control period|observation)\b")
        explained = []
        for i in active:
            ctl = [a for a in _arms_of(i, arms) if _arm_is_control(a)]
            explained.append(all(
                crossover.search((a.get("label") or "") + " " + (a.get("description") or ""))
                or (sequence.search((a.get("label") or "") + " " + (a.get("description") or ""))
                    and waiting.search((a.get("label") or "") + " " + (a.get("description") or "")))
                or any(PLACEBO.search(n) for n in (a.get("interventionNames") or []))
                for a in ctl))
        if not all(explained):
            return HOLD_BACKGROUND, "; ".join(sorted(names))[:200]
    # head to head
    # an arm filed as an active comparator is one of the treatments compared; a placebo arm or an arm labelled as
    # standard care is a control
    true_controls = [a for a in arms.values() if _arm_is_placebo(a) or _label_control(a)]
    if design.get("allocation") == "RANDOMIZED" and not true_controls and not any(
            PLACEBO.search(i.get("name") or "") for i in (aim.get("interventions") or [])):
        per_arm = _test_arm_sets(ps, active, picked_by)
        if len(per_arm) >= 2 and len({frozenset(x) for x in per_arm}) >= 2 and not set.intersection(*per_arm):
            # dose arms of one drug are not head to head; mapper 0.8: continuing a drug and stopping it are
            # (NCT01867047 "ACE-I Continuation group" against "ACE-I Cessation group")
            if len({_norm_treatment(n) for n in names}) >= 2 or len({_strategy(n) for n in names}) >= 2:
                return HOLD_HEAD_TO_HEAD, " / ".join(" + ".join(sorted(x)) for x in per_arm)[:200]
    return None


def _part_of_trial(ps: dict, active: list[dict], why: str) -> str | None:
    """Mapper 0.7: the words naming one arm, cohort, part or dose, when several arms under test hold different
    treatments; None when the stop reason speaks of the whole trial."""
    arms = _arms(ps)
    test_arms = [a for a in arms.values() if not _arm_is_control(a)]
    given = _get(ps, "armsInterventionsModule", "interventions") or []
    sets = {frozenset(i.get("name") for i in given if a.get("label") in (i.get("armGroupLabels") or []))
            or frozenset(a.get("interventionNames") or []) for a in test_arms}
    if len(test_arms) < 2 or len(sets) < 2:
        return None
    if WHOLE_TRIAL.search(why):
        return None
    m = PART_OF_TRIAL.search(why)
    if m and len({_norm_treatment(n) for x in sets for n in x}) < 2:
        # dose cohorts of one drug: the failure is the drug's, unless the stop names one dose ("VIR-2482 1200 mg", NCT05567783)
        return m.group(0) if re.search(r"\d\s?(mg|mcg|µg|g|mg/kg|mg/m2)\b", m.group(0)) else None
    return m.group(0) if m else None


def _outside_named(ps: dict, why: str) -> str | None:
    """Mapper 0.7 (Day 7 review): the stop reason names another study, or an extension trial's stop rests on its
    parent study. A name in the stop text is this trial's own when it is its acronym, a sponsor or secondary ID,
    a drug it gives, or in its title or summary other than as a study it follows on from."""
    idm = _get(ps, "identificationModule") or {}
    own_ids = " ".join([idm.get("acronym") or "", (idm.get("orgStudyIdInfo") or {}).get("id") or ""]
                       + [x.get("id") or "" for x in (idm.get("secondaryIdInfos") or [])]).upper()
    own_tokens = set(re.split(r"[\s,;/()]+", own_ids))
    title = " ".join(filter(None, [idm.get("briefTitle"), idm.get("officialTitle")]))
    summary = " ".join(filter(None, [_get(ps, "descriptionModule", "briefSummary"), _get(ps, "descriptionModule", "detailedDescription")]))
    drugs = " ".join((i.get("name") or "") + " " + " ".join(i.get("otherNames") or [])
                     for i in (_get(ps, "armsInterventionsModule", "interventions") or [])).upper()
    conds = " ".join(_get(ps, "conditionsModule", "conditions") or []).upper()
    if EXTENSION_TITLE.search(" ".join(filter(None, [idm.get("briefTitle"), idm.get("officialTitle")]))):
        m = PARENT_PHRASE.search(why)
        if m:
            return m.group(0)
    for m in STUDY_TOKEN.finditer(why):
        tok = m.group(0)
        up = tok.upper()
        if up in NOT_A_STUDY_NAME or up.replace("-", "") in NOT_A_STUDY_NAME or up in own_tokens:
            continue
        if re.search(r"(?<![\w-])" + re.escape(up) + r"(?![\w-])", drugs) or up.replace("-", "") in drugs.replace("-", "") \
                or re.search(r"(?<![\w-])" + re.escape(up) + r"(?![\w-])", conds):
            continue
        before, after = why[:m.start()], why[m.end():]
        if not (STUDY_CONTEXT_AFTER.search(after) or STUDY_CONTEXT_BEFORE.search(before)):
            continue
        name = r"(?<![\w-])" + re.escape(tok).replace("\\-", "[- ]?") + r"(?![\w-])"  # "AIM HIGH" in a title is AIM-HIGH
        in_title = re.search(name, title, re.I)
        in_summary = re.search(name, summary, re.I)
        parent = re.search(TITLE_PARENT + name, title + " " + summary, re.I)
        if (in_title or in_summary) and not parent:
            continue
        return tok
    return None


# Mapper 0.8: words for the treatment under test that name no drug ("the study fiber had given subjects more adverse events",
# NCT02144753), and words that make a treatment named in the stop reason the reference, not the subject ("no efficacy
# improvement over aspirin", NCT02313909).
STUDY_TREATMENT_WORDS = re.compile(
    r"(?i)\b(study|investigational|experimental|trial|test|active) (drug|medication|medicine|product|fib(er|re)|device|vaccine|agent|compound|treatment|arm|group|intervention)s?\b"
    r"|\b(IMP|IP)\b|\bthe (drug|product|device|vaccine|intervention|combination|regimen|compound|molecule)\b|\btreatment (arm|group)\b|\b(both|all) (arms|groups|doses)\b")
REFERENCE_BEFORE = re.compile(
    r"(?i)\b(over|versus|vs\.?|compared (to|with)|than|relative to|against|non-?inferior(ity)? (to|of)|superior(ity)? (to|of)|instead of|as with|like)\s+(the\s+)?([\w-]+\s+){0,2}$")
NAME_STOP = {"drug", "drugs", "tablet", "tablets", "capsule", "capsules", "injection", "injections", "oral", "dose", "doses", "placebo",
             "matching", "solution", "group", "therapy", "treatment", "standard", "care", "daily", "weekly", "infusion", "intravenous",
             "subcutaneous", "extended", "release", "low", "high", "with", "plus", "and", "alone", "only", "arm", "cohort", "part",
             "study", "combination", "regimen", "procedure", "device", "vaccine", "control", "usual", "best", "supportive",
             "patients", "with", "management", "chemotherapy", "radiation", "radiotherapy", "surgery", "other", "behavioral",
             "biological", "dietary", "supplement", "hydrochloride", "sodium", "acid", "sulfate", "mesylate", "phosphate",
             "analysis", "laboratory", "biomarker", "assessment", "questionnaire", "administration", "quality", "life",
             "following", "sample", "samples", "collection", "imaging", "scan", "biopsy", "saline", "normal", "water",
             "solution", "monoclonal", "antibody", "human", "recombinant", "humanized", "chimeric", "inhibitor", "anti"}
DRUG_STEM = re.compile(
    r"(?i)^[a-z][a-z-]{3,}(mab|cept|coxib|pril|sartan|statin|azole|mycin|cillin|parin|xaban|gatran|olol|dipine|platin|taxel|rubicin|tinib"
    r"|lisib|ciclib|parib|zomib|dronate|glitazone|gliptin|gliflozin|lukast|setron|prazole|navir|previr|buvir|vudine|citabine|trexate"
    r"|sone|solone|floxacin|cycline|glutide|relin|grastim)$")


def _name_words(i: dict) -> set[str]:
    """The words that name a treatment: from its name and its other names (an "other name" that is a sentence, as
    NCT00738699's "... over 1 hour following administration of FAR.", names nothing)."""
    words = set()
    for x in [i.get("name") or ""] + [o for o in (i.get("otherNames") or []) if len((o or "").split()) <= 5]:
        x = signals.clean(x) or ""
        for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{3,}", x):
            if w.lower() not in NAME_STOP:
                words.add(w.lower())
    return words


def _unclaimed_named(ps: dict, active: list[dict], why: str) -> str | None:
    """Mapper 0.8: a treatment of this trial named in the stop reason as the subject of the failure or harm, when the claim
    does not name it and the stop reason names nothing the claim does. In the 0.7 run: NCT00967226 "Serious adverse events
    with prednisolone" (the comparator) counted against propranolol; NCT04341493 "Concerns about safety of
    Hydroxychloroquine" against nitazoxanide; NCT00005777 "adverse events related to dexamethasone" against a ventilation
    strategy (a factorial trial); NCT00494338 "celecoxib safety issues" against docetaxel (the registry lists only docetaxel;
    its title names both)."""
    text = why or ""
    if STUDY_TREATMENT_WORDS.search(text):
        return None
    claimed = set()
    for i in active:
        claimed |= _name_words(i)
    # an "other name" that is another intervention's own name is not the claimed treatment's (NCT04341493 gives
    # hydroxychloroquine as an other name of nitazoxanide, and as an intervention of its own)
    active_names = {i.get("name") for i in active}
    for i in _get(ps, "armsInterventionsModule", "interventions") or []:
        if i.get("name") not in active_names:
            own = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{3,}", signals.clean(i.get("name")) or "")}
            claimed -= own - {w.lower() for a in active for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{3,}", signals.clean(a.get("name")) or "")}
    idm = _get(ps, "identificationModule") or {}
    title = " ".join(filter(None, [idm.get("briefTitle"), idm.get("officialTitle")]))
    # another name the title gives a claimed treatment: "PC945 (Opelconazole)" (NCT05238116), "Opelconazole (PC945)"
    for w in list(claimed):
        for m in re.finditer(r"(?i)(?<![\w-])" + re.escape(w) + r"(?![\w-])\s*\(\s*([A-Za-z][\w-]{3,})\s*\)", title):
            claimed.add(m.group(1).lower())
        for m in re.finditer(r"(?i)([A-Za-z][\w-]{3,})\s*\(\s*" + re.escape(w) + r"\s*\)", title):
            claimed.add(m.group(1).lower())
    def named(w):
        return re.search(r"(?i)(?<![\w-])" + re.escape(w) + r"(?![\w-])", text)
    if any(named(w) for w in claimed):
        return None
    conds = " ".join(_get(ps, "conditionsModule", "conditions") or []).lower()
    others = set()
    for i in _get(ps, "armsInterventionsModule", "interventions") or []:
        name = signals.clean(i.get("name")) or ""
        if PLACEBO.search(name) or CONTROL_NAME.search(name) or ANCILLARY.search(name) or GROUP_LABEL.search(name):
            continue
        others |= _name_words(i)
    for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{3,}", title):
        if DRUG_STEM.match(w):
            others.add(w.lower())
    for w in sorted(others - claimed, key=len, reverse=True):
        if w in conds:
            continue
        for m in re.finditer(r"(?i)(?<![\w-])" + re.escape(w) + r"(?![\w-])", text):
            if not REFERENCE_BEFORE.search(text[:m.start()]):
                return m.group(0)
    return None


def _conditions(ps: dict) -> tuple[list[str], list[str]]:
    """Fix 8 (full run): (conditions, left out). Left out: placebo, sham and design words (NCT03237754 lists
    "Double-blind Design"); entries naming an intervention (NCT06140420 lists "Placebo" and the drug); entries
    naming a control arm, or an arm labelled as active or experimental ("Active tDCS" beside "Sham tDCS",
    NCT03647943). An arm label alone does not disqualify a condition: many trials label arms by condition."""
    aim = ps.get("armsInterventionsModule") or {}
    intervention_names = {(signals.clean(i.get("name")) or "").strip().lower() for i in (aim.get("interventions") or [])}
    control_arms = set()
    for a in aim.get("armGroups") or []:
        label = (a.get("label") or "").strip().lower()
        bare = re.sub(r"^[\w ]{2,30}:\s*", "", label)  # "placebo comparator: placebo" -> "placebo"
        if a.get("type") in COMPARATOR_ARMS or ARM_WORDS.match(bare):
            control_arms |= {label, bare}
    raw = [signals.clean(c).strip() for c in (_get(ps, "conditionsModule", "conditions") or [])]
    raw = [c for c in raw if c]
    shams = {m.group(2).lower() for c in raw for m in [re.match(r"(?i)(sham|placebo)\s+(.+)", c)] if m}
    keep, dropped = [], []
    for c in raw:
        low = c.lower()
        active = re.match(r"(?i)active\s+(.+)", c)
        out = (NOT_A_CONDITION.search(c) or low in intervention_names or low in control_arms
               or (active and active.group(1).lower() in shams))
        (dropped if out else keep).append(c)
    return keep, dropped


def _named_control_group(ps: dict, why: str) -> str | None:
    """The stop reason places harm or failure in a group named after this trial's comparator, e.g.
    "higher rate of acute rejection in the Cyclosporin A group" when Cyclosporin A is the comparator."""
    aim = ps.get("armsInterventionsModule") or {}
    arm_type = {a.get("label"): a.get("type") for a in (aim.get("armGroups") or []) if a.get("label")}
    names = set()
    for i in aim.get("interventions") or []:
        types = {arm_type.get(l) for l in (i.get("armGroupLabels") or [])}
        if types and types <= COMPARATOR_ARMS:
            names.add((signals.clean(i.get("name")) or "").strip())
    names |= {re.sub(r"^[\w ]{2,30}:\s*", "", l).strip() for l, t in arm_type.items() if t in COMPARATOR_ARMS}
    for n in sorted(names, key=len, reverse=True):
        found = re.search(r"\bin (the )?" + re.escape(n) + r"( \w+){0,2} (group|arm|cohort)s?\b", why, re.I) if len(n) >= 4 else None
        if found:
            return found.group(0)  # the source's own words
    return None


def _yes_score(cats: list[str], scores: dict | None) -> float | None:
    """The classifier's score behind the categories that make a record count against its claim."""
    if not scores:
        return None
    by_cat = {}
    for raw, v in scores.items():
        key = norm_label(raw)
        if key in LABEL_INDEX:
            by_cat[LABEL_INDEX[key]] = v
    vals = [by_cat[c] for c in cats if c in YES_CATEGORIES and c in by_cat]
    return max(vals) if vals else None


def _phase(phases: list[str] | None) -> str:
    named = [PHASES[p] for p in (phases or []) if p in PHASES]
    if not named:
        return ""
    if len(named) == 2 and all(n.startswith("phase ") for n in named):
        return f"phase {named[0][6:]}/{named[1][6:]}"
    return " / ".join(named)


def _registered_in_advance(first_submit: str | None, start: str | None) -> bool | None:
    """True if registered before the study started, False if after, None if the dates cannot tell."""
    if not first_submit or not start:
        return None
    if len(start) == 10:
        return first_submit <= start
    if len(start) == 7:  # month only
        sub_month = first_submit[:7]
        if sub_month < start:
            return True
        if sub_month > start:
            return False
        return None
    return None


# ----- mapper 0.10 (baseline reader audit, 1 Dec 2026) -----
TRAIL_TAG = re.compile(r"\s*([\(\[]\s*(arm|group|cohort|part|stage|level)\s*[A-Z0-9]{1,3}[a-z]?(\s*(and|&|,|/)\s*[A-Z0-9]{1,3}[a-z]?)*\s*[\)\]]"
                       r"|\s[-–]\s*(arm|group|cohort|part)\s*[A-Z0-9]{1,3})\s*$", re.I)
DOSE_LEVEL = re.compile(r"(?i)^\s*(dose\s+)?level\s*\d+[a-z]?\s*[:\-–]?\s*(?=\S)")
DOSE_TOKENS = re.compile(r"(?i)\b\d+(\.\d+)?\s?(mg|mcg|µg|ug|g|ml|iu|mg/kg|mg/m2|%|units?|ug/kg|mcg/kg|x ?10\S*|vg)\b|\b(low|high|medium|mid|middle|standard|starting)[- ]dose\b|\bdose\b|\bdoses\b")
CODE_NAME = re.compile(r"^[A-Z]{1,6}[- ]?\d[\w-]*$|^[A-Z]{2,6}$")  # 0.10.1: "OCA" (obeticholic acid) too
INN = re.compile(r"^[A-Za-z][a-z]{4,}(\s[a-z]{3,})?$")
COMPARE_TITLE = re.compile(r"(?i)\b(routes?|schedules?|intermittent|regimens? of|two doses|three doses|dosing (strateg|regimen|schedule)\w*"
                           r"|(high|low|standard)[- ]dose\b[^.]{0,30}\b(versus|vs\.?|compared|or)\b|comparing|comparison)\b")
TITLE_RT = {"SBRT", "SABR", "IMRT", "SRS", "WBRT", "TACE", "HIPEC", "ASCT", "HSCT", "PCI", "IORT", "PRRT"}
CANCER_WORDS = re.compile(r"(?i)cancer|carcinoma|tumou?r|neoplas|malignan|oncolog|lymphoma|leuk(a)?emia|sarcoma|melanoma|myeloma|metasta")
SPLIT_NAME = re.compile(r"\s+(?:and|plus|with|\+)\s+|\s*\+\s*", re.I)
NAME_GENERIC = {"therapy", "treatment", "standard", "current", "stable", "usual", "dose", "doses", "oral", "tablet", "tablets",
                "injection", "infusion", "solution", "capsule", "regimen", "combination", "combined", "based", "care", "drug",
                "only", "alone", "plus", "with"}


def _own_ids(ps: dict) -> set[str]:
    """The trial's own names and IDs, upper case: acronym, sponsor ID, secondary IDs, NCT number, and (mapper 0.11, round-2
    audit) a name its title gives in brackets, letters only: NCT05263999 "... Graft Versus Host Disease (EQUATOR)", stopped
    "based on the EQUATOR study data". Not a bracketed abbreviation of the words before it ("(COPD)"), a condition or a
    treatment, and nothing with digits: titles bracket drug classes and other trials' numbers, "(PDE3-I)", "(NCT00152464)"."""
    idm = _get(ps, "identificationModule") or {}
    ids = [idm.get("nctId"), idm.get("acronym"), (idm.get("orgStudyIdInfo") or {}).get("id")] + [x.get("id") for x in (idm.get("secondaryIdInfos") or [])]
    ids += _title_acronyms(ps)
    return {re.sub(r"[^A-Z0-9]", "", x.upper()) for x in ids if x and len(re.sub(r"[^A-Z0-9]", "", x.upper())) >= 4}


SMALL_WORDS = {"of", "the", "and", "with", "in", "for", "a", "an", "to", "on", "or", "at", "by"}


def _title_acronyms(ps: dict) -> list[str]:
    """Names a title gives in brackets that are the trial's own (see _own_ids)."""
    idm = _get(ps, "identificationModule") or {}
    listed = " ".join((_get(ps, "conditionsModule", "conditions") or []) + (_get(ps, "conditionsModule", "keywords") or [])
                      + [(i.get("name") or "") + " " + " ".join(i.get("otherNames") or [])
                         for i in (_get(ps, "armsInterventionsModule", "interventions") or [])]).upper()
    out = []
    for t in (idm.get("briefTitle"), idm.get("officialTitle")):
        for m in re.finditer(r"\(([A-Z]{4,12})\)", t or ""):
            tok = m.group(1)
            words = [w for w in re.findall(r"[A-Za-z]+", t[:m.start()]) if w.lower() not in SMALL_WORDS]
            if "".join(w[0] for w in words).upper().endswith(tok):
                continue  # an abbreviation of the words before it
            if re.search(r"(?i)\b(study|trial|protocol)\s+[A-Z0-9][\w-]*\s*$|\b(extension|follow-?up|continuation|roll-?over)"
                         r"\s+(of|from|to)\b[^()]{0,60}$|\bcompleted\b[^()]{0,40}$", t[:m.start()]):
                continue  # NCT00853762 "Extension of Study 28063 (ATAMS)": the study it follows on from
            if re.search(r"(?<![A-Z0-9])" + tok + r"(?![A-Z0-9])", listed):
                continue
            out.append(tok)
    return out


def _names_own(ps: dict, text: str) -> str | None:
    """An ID of this trial's own that the text names (NCT03285646 "dosing in R475-PN-1612 was stopped", its sponsor ID)."""
    flat = re.sub(r"[^A-Z0-9 ]", "", (text or "").upper())
    words = set(flat.split()) | {re.sub(r"[^A-Z0-9]", "", w) for w in (text or "").upper().split()}
    for own in _own_ids(ps):
        if own in words:
            return own
    # mapper 0.11 (round-2 audit): NCT00973024 "lack of efficacy in PAI2003", its own secondary ID being 42160443PAI2003. The end
    # of an ID only: its start is often the drug's code ("NMRA-335140" in NMRA-335140-501, "AKST4290" in AKST4290-231), which
    # other trials of the drug share
    for w in words:
        if len(w) >= 6 and re.search(r"[A-Z]", w) and re.search(r"\d", w):
            for own in _own_ids(ps):
                if len(own) > len(w) and own.endswith(w):
                    return own
    return None


THIS_TRIAL = re.compile(r"(?i)\b(this|the present|the current) (study|trial)\b")
OTHER_NAMED = re.compile(r"\b[A-Z][A-Z0-9]{2,}(?:-[A-Z0-9]+)+\b|\b[A-Z]{4,}\b")  # PARAGON-HF, SKYLINE, B9991010-like names


# What participants are undergoing, in the title's words (mapper 0.10.1): "Undergoing Radiation Therapy", "During ... Donor Stem
# Cell Transplant", "cisplatin-induced". Reaches the title's last word.
SETTING_DROP = re.compile(r"(?i)\b(undergoing|receiving|during|after|following|treated with|caused by)\s+(an?\s+|the\s+)?(([\w-]+(\s+|$)){1,6})"
                          r"|\b[\w-]+[- ]induced\b")


def _drop_setting(ps: dict, active: list[dict]) -> list[dict]:
    """Mapper 0.10.1: in a supportive-care or prevention trial, a treatment the title names only as what participants are
    undergoing is the setting, not what is tested (NCT02528877 ruxolitinib "in Preventing Acute Graft-versus-Host Disease
    During ... Donor Stem Cell Transplant" claimed the transplant first; NCT00031798 methylphenidate "in Patients Undergoing
    Radiation Therapy" claimed "methylphenidate hydrochloride and radiation therapy")."""
    if _get(ps, "designModule", "designInfo", "primaryPurpose") not in ("SUPPORTIVE_CARE", "PREVENTION"):
        return active
    title = " ".join(x for x in (_get(ps, "identificationModule", "briefTitle"), _get(ps, "identificationModule", "officialTitle")) if x)
    spans = " ".join(m.group(0) for m in SETTING_DROP.finditer(title)).lower()
    if not spans:
        return active
    outside = SETTING_DROP.sub(" ", title).lower()
    stems = {w[:7] for w in re.findall(r"[a-z][a-z-]{3,}", spans) if w not in {"undergoing", "receiving", "during", "after", "following", "treated", "caused", "induced"}}
    if re.search(r"surgery|resection|ectomy|operation", spans):  # NCT00014651 "conventional surgery" in "Undergoing ... Resection"
        stems |= {"surgery", "surgica", "convent", "resecti", "operati"}
    arms = _arms(ps)
    rest = []
    for i in active:
        words = [w for w in re.findall(r"[a-z][a-z-]{3,}", (signals.clean(i["name"]) or "").lower()) if w not in NAME_GENERIC]
        setting_words = words and all(w[:7] in stems or w in {"allogeneic", "autologous", "donor", "reduced", "intensity", "external", "beam"}
                                      for w in words) and any(w[:7] in stems for w in words)
        # what everybody undergoes: given in every arm (NCT00260208 "Receiving Either Cyclosporine ... or Tacrolimus" compares
        # them), and not named in the title in its own right (NCT00014651 "Vapreotide in Treating Patients Undergoing ...")
        everyone = not arms or set(arms) <= set(i.get("armGroupLabels") or [])
        own_right = any(re.search(r"(?<![a-z])" + re.escape(w[:7]), outside) for w in words if w[:7] in stems)
        if setting_words and everyone and not own_right:
            continue
        rest.append(i)
    return rest if rest and len(rest) < len(active) else active


# Words a treatment's name can share with a title without the title naming that treatment (round-2 audit: NCT05812183 "Gastric
# Sleeve-Induced Weight Loss" put "Medical weight loss", the comparison, first).
TITLE_GENERIC = NAME_GENERIC | {"weight", "loss", "medical", "surgical", "surgery", "stem", "cell", "cells", "infusion", "transplant",
                                "transplantation", "management", "program", "programme", "intervention", "control", "usual",
                                "group", "arm", "cohort", "level", "levels", "phase", "part", "study", "trial", "healthy", "patients"}


def _title_order(ps: dict, names: list[str]) -> list[str]:
    """Mapper 0.10.1: the treatments the title names come first, in its order (re-audit c1: NCT00539838 claimed "Prednisone,
    Methylprednisolone and Ocrelizumab" for "A Study to Evaluate Two Doses of Ocrelizumab"). Mapper 0.11 (round-2 audit): a
    treatment counts as named only by a word that is its own (not "weight loss", "stem cell"), and a second form of a treatment
    already placed goes after the other treatments the title names (NCT02963051 "Copper Loading With Oral Disulfiram" hid
    disulfiram behind "Copper and Copper gluconate")."""
    title = " ".join(x for x in (_get(ps, "identificationModule", "briefTitle"), _get(ps, "identificationModule", "officialTitle")) if x).lower()

    def own(n):
        return [w for w in _toks(n) if w not in TITLE_GENERIC]

    def pos(n):
        ws = [m.start() for w in own(n) for m in [re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", title)] if m]
        return min(ws) if ws else 10 ** 6
    order = sorted(names, key=pos)
    first, later, seen = [], [], set()
    for n in order:
        words = set(own(n))
        (later if words & seen and pos(n) < 10 ** 6 else first).append(n)
        seen |= words
    return [n for n in first if pos(n) < 10 ** 6] + later + [n for n in first if pos(n) >= 10 ** 6]


VARIANT_WORDS = re.compile(r"(?i)^(\s|dose|doses|dosing|level|levels|selected|low|high|medium|mid|middle|standard|starting|cohort|arm|group|"
                           r"\d+(\.\d+)?|mg|mcg|µg|ug|g|ml|iu|mg/kg|mg/m2|%|units?|x|qd|bid|tid|once|twice|daily|weekly|[a-d]|[ivx]+|"
                           r"auto-?injectors?|pre-?filled|syringes?|pens?|vials?|capsules?|tablets?|solution|suspension|formulation|"
                           r"oral|iv|sc|subcutaneous|intravenous|intramuscular|im|[(),;:+/-])+$")
GENERIC_HEAD = re.compile(r"(?i)^(dose|doses|dosing|group|arm|cohort|treatment|part|level|regimen|drug|study|active|experimental|"
                          r"investigational|product|therapy|intervention|period|stage|phase|schedule)$")


def _variants(names: list[str]) -> list[str]:
    """Mapper 0.10.1: dose levels or forms of one treatment are one treatment (re-audit c1: NCT05063734 "THR-687 dose level 1,
    THR-687 dose level 2 and THR-687 selected dose level" and NCT02041091 "Tabalumab Auto-Injector and Tabalumab Prefilled
    Syringe" read as given together). Mapper 0.11 (round-2 audit): the treatment is named alone, without a count of dose levels
    (counts were wrong four times: an induction and its maintenance, cohorts never dosed), and a generic word is never the
    treatment (NCT00683449 "Dose Group 1 to 3" became "Dose (3 dose levels)"; the drug is MN-221)."""
    if len(names) < 2:
        return names
    heads = [re.match(r"\s*([A-Za-z0-9][\w.-]*)", n) for n in names]
    if not all(heads) or len({h.group(1).lower() for h in heads}) != 1:
        return names
    head = heads[0].group(1)
    if GENERIC_HEAD.match(head):
        return names
    rests = [n[h.end():].strip(" ,-") for n, h in zip(names, heads)]
    if not all(VARIANT_WORDS.match(r or " ") for r in rests):
        return names
    return [head]


def _outside_phrase(ps: dict, why: str, every: bool = False):
    """Mapper 0.10.1: the first phrase in the stop reason that rests it on evidence from outside this trial, read over every
    phrase the rules find, with the trial's own IDs set aside. 0.10 read only the first and, when it named the trial's own ID,
    cleared the stop: NCT00848107 "The TDE-DU-202 extension study was discontinued after the ... TDE-DU-201 study did not
    meet its primary efficacy objective" (its own is TDE-DU-202) and NCT03642132 (its own is B9991030, the stop rests on
    B9991010) were counted against their claims."""
    why = why or ""
    drugs = {re.sub(r"[^A-Z0-9]", "", x.upper()) for i in (_get(ps, "armsInterventionsModule", "interventions") or [])
             for x in [i.get("name") or ""] + (i.get("otherNames") or [])}

    def own_drug_only(phrase: str) -> bool:
        # mapper 0.11: NCT04931862 "stop development of WVE-004", NCT07100938 "benefit from treatment with BGB-45035": the
        # trial's own drug, no other study
        if re.search(r"(?i)\b(stud|trial|program|cohort)", phrase):
            return False
        codes = re.findall(r"[A-Z][A-Z0-9-]*\d[A-Z0-9-]*", phrase)
        return bool(codes) and all(re.sub(r"[^A-Z0-9]", "", c) in drugs for c in codes)

    def stop_scope(p: int) -> bool:
        # mapper 0.11 (round-2 audit): NCT02588261 "Following recommendation by SOLAR Study IDMC, Astellas closed enrollment in
        # ASP8273 studies": what the stop covered, not what it rests on
        return bool(re.search(r"(?i)\b(clos|stop|halt|terminat|discontinu|suspend|end)\w*\s+(the\s+)?(enrol+ment|recruitment|dosing|"
                              r"screening|development|all)(\s+(in|of|for|across))?\s*$", why[max(0, p - 45):p]))

    def compared(p: int) -> bool:
        # mapper 0.11: NCT05085366 "did not meet the primary efficacy endpoint at final analysis. The safety profile was
        # consistent with prior studies": a comparison, not what the stop rests on
        return bool(re.search(r"(?i)\b(consistent|similar|comparable|in line|in keeping|as (seen|observed|reported)|compared)"
                              r"\s+(with|to|in)\s+(the\s+)?$", why[max(0, p - 40):p]))

    def own_or_future(p: int) -> bool:
        # round 4 (L-ctgov-41): the trial itself or a study not yet run. NCT04594681 "the objectives of this Phase 1 study were
        # satisfied"; NCT02372240 "Dose limiting tox is observed. Study put on full clinical hold"; NCT04836117 "not to
        # proceed with the larger study"
        before = why[max(0, p - 45):p]
        return bool(re.search(r"(?i)\b(this|the present|the current|our)\s+$", before)
                    or re.search(r"(?i)\b(study|trial)\s+(was\s+|has been\s+|is\s+)?(put|placed)\s+on\s+(a\s+)?(full\s+|partial\s+)?$", before)
                    or re.search(r"(?i)\b(proceed|move|moving|go|going|continue|progress|advance)\w*\s+(on\s+)?(with|to|into|forward with)\s+(the\s+|a\s+)?$", before))

    found = [(m.start(), m.group(0)) for m in signals._OUTSIDE.finditer(why)
             if not _names_own(ps, m.group(0)) and not own_drug_only(m.group(0)) and not stop_scope(m.start())
             and not compared(m.start()) and not own_or_future(m.start())]
    named = _outside_named(ps, why)
    if named and not _names_own(ps, named) and not stop_scope(max(why.find(named), 0)):
        found.append((max(why.find(named), 0), named))
    if not found:
        return [] if every else None
    found.sort()
    # the trial's own ID as the subject of the failure, another study only beside it: the stop is this trial's (NCT05327803
    # "EBO-301 truncated Phase 3 study (n=97) misses primary endpoint; results unable to confirm clinical efficacy observed in
    # Phase 2 study", its own is EBO-301; NCT05978063 "In Part A of CR845-310601, oral difelikefalin did not demonstrate ...
    # a safety profile similar to prior trials")
    f = signals.failure_statement(why)
    k = why.find(f) if f else -1
    if k >= 0 and (_names_own(ps, why) or THIS_TRIAL.search(why)):
        start = max(why.rfind(".", 0, k), why.rfind(";", 0, k)) + 1
        ends = [e for e in (why.find(".", k), why.find(";", k)) if e >= 0]
        end = min(ends) if ends else len(why)
        # no other study anywhere in that sentence: "following the negative results from <another study>" (NCT04150029) is not
        # mapper 0.11 (round-2 audit): NCT00609180 "The Omega arm of this study was stopped for futility. The EDEN arm continues
        # ... as a separate independent study" is this trial's futility
        seg = why[start:end]
        others = [x for x in OTHER_NAMED.findall(seg) if re.sub(r"[^A-Z0-9]", "", x) not in _own_ids(ps)
                  and not re.fullmatch(r"(?i)phase|study|trial|IDMC|DSMB|DMC|FDA|EMA|SAE|AE|IRB|MTD|DLT|NCT", x)]
        own_ref = _names_own(ps, why[start:k]) or (THIS_TRIAL.search(why[start:k]) and not others)
        if own_ref and not any(start <= p < end for p, _ in found):
            return [] if every else None
    return [x for _, x in found] if every else found[0][1]


def _stems(text: str) -> set[str]:
    st = {w[:6] for w in re.findall(r"[a-z]{4,}", (text or "").lower())}
    if CANCER_WORDS.search(text or ""):
        st.add("#neoplasm")
    return st


def _condition_entities(study: dict, ps: dict) -> list[dict]:
    """Mapper 0.10: ClinicalTrials.gov's own automatic MeSH indexing of the conditions, kept only where a term shares a word
    with a listed condition or keyword (NCT00721110, a hysterectomy trial, is indexed "Agnosia")."""
    listed = " ".join((_get(ps, "conditionsModule", "conditions") or []) + (_get(ps, "conditionsModule", "keywords") or []))
    have = _stems(listed)
    out = []
    for m in _get(study, "derivedSection", "conditionBrowseModule", "meshes") or []:
        if m.get("term") and _stems(m["term"]) & have:
            out.append({"type": "condition", "name": m["term"], "id": f"MeSH:{m['id']}" if m.get("id") else None})
    return out


PLACEBO_OF = re.compile(r"(?i)\b[\w/().-]+(\s+[\w/().-]+)?\s+(matching\s+)?placebos?\b|\bplacebos?\s+(for|of|to match|matching|to)\s+[\w/.-]+(\s+[\w/().-]+)?"
                        r"|\bmatching\s+[\w/.-]+|\b(PL|PBO)\b")


def _arm_text(a: dict, interventions: list[dict]) -> str:
    """An arm's label, description and intervention names, without what it gets only as a placebo (NCT00080119's placebo arms
    read "Isoniazid placebo (PL) ... + TMP/SMX": they get TMP/SMX, not isoniazid)."""
    names = [i.get("name") or "" for i in interventions if a.get("label") in (i.get("armGroupLabels") or [])]
    return PLACEBO_OF.sub(" ", " ".join([a.get("label") or "", a.get("description") or ""] + list(a.get("interventionNames") or []) + names))


def _toks(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9-]{3,}", (text or "").lower()) if w not in NAME_GENERIC and not w[0].isdigit()}


def _added_to(ps: dict, active: list[dict], split) -> tuple[list[dict], list[str]]:
    """Mapper 0.10: (active, background names) for a trial with a comparison arm. What every arm gets, beside a treatment
    only some arms get, is what that treatment was added to; the claim says so ("TAK-559 added to metformin"), where 0.8
    to 0.9.3 left it out (136 counts-against records read as the drug tried alone: NCT01911325 buparlisib, added to
    docetaxel) or kept it inside a joined name (NCT00762957 "TAK-559 and metformin", 30 counts-against records).
    Not for "with or without" trials, which have no comparison arm."""
    if split:
        return active, []
    aim = ps.get("armsInterventionsModule") or {}
    arms = _arms(ps)
    ivs = [i for i in (aim.get("interventions") or []) if i.get("name") and not PLACEBO.search(i["name"])]
    comp = [a for a in arms.values() if a.get("type") in COMPARATOR_ARMS or _arm_is_placebo(a) or _label_control(a)]
    if len(arms) < 2 or not comp or not active:
        return active, []
    labels = set(arms)
    act_names = {i["name"] for i in active}
    bg = []
    for i in ivs:
        n = signals.clean(i["name"]).strip()
        if i["name"] in act_names or ANCILLARY.search(n) or CONTROL_NAME.search(n) or _group_only(n):
            continue
        if labels <= set(i.get("armGroupLabels") or []):
            bg.append(n)
    texts = [_toks(_arm_text(a, ivs)) for a in comp]
    out = []
    for i in active:
        n = signals.clean(i["name"]).strip()
        parts = [x for x in SPLIT_NAME.split(n) if _toks(x)]
        if "with or without" not in n.lower() and "," not in n and len(parts) >= 2:
            every = [x for x in parts if all(_toks(x) & t for t in texts)]
            new = [x for x in parts if not any(_toks(x) & t for t in texts)]
            if every and new and len(every) + len(new) == len(parts):
                out.append(dict(i, name=" and ".join(new), otherNames=[]))  # 0.11: NCT00759720 "TAK-559 (Glibenclamide)"
                bg += [x for x in every if x.lower() not in {b.lower() for b in bg}]
                continue
        out.append(i)
    # a claimed treatment every comparison arm also gets is background too (NCT00080119: TMP/SMX, given in every arm)
    def _given(i: dict, t: set) -> bool:
        full = _toks(i["name"])
        # an abbreviation in brackets names it too: the placebo arms of NCT00080119 read "+ TMP/SMX"
        abbr = [{w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", x)} for x in re.findall(r"\(([^)]{2,20})\)", i["name"])]
        return bool(full) and (full <= t or any(x and x <= t for x in abbr))
    texts3 = [t | {w.lower() for w in re.findall(r"\b[A-Za-z][A-Za-z0-9]{2}\b", _arm_text(a, ivs))} for t, a in zip(texts, comp)]
    keep = [i for i in out if not all(_given(i, t) for t in texts3)]
    if keep and len(keep) < len(out):
        bg += [signals.clean(i["name"]).strip() for i in out if i not in keep]
        out = keep
    names = []
    for b in bg:
        b = TRAIL_TAG.sub("", _strip_tags(ROLE_PREFIX.sub("", b))).strip()  # 0.10.1: "Erector spinae plane block (Group E)"
        if b and b.lower() not in [x.lower() for x in names] and b.lower() not in {signals.clean(i["name"]).lower() for i in out}:
            names.append(b)
    # mapper 0.10.1 (read of the 0.10 run: 63 claims added a treatment to itself). A joined name that holds the background is
    # what is added to it: "Peginterferon alpha-2a , ribavirin and betaine" added to "Peginterferon alpha-2a and ribavirin" is
    # betaine (NCT00571714); "Carbidopa/Levodopa/Entacapone" added to "carbidopa/levodopa" is entacapone (NCT00601978).
    bg_toks = set().union(*[_toks(b) for b in names]) if names else set()
    fixed = []
    for i in out:
        n = signals.clean(i["name"]).strip()
        if bg_toks and any(_toks(b) <= _toks(n) for b in names if _toks(b)):
            parts = [x for x in re.split(r"\s*,\s*(?:and\s+)?|\s*/\s*|\s+(?:and|plus|with|\+)\s+|\s*\+\s*", n, flags=re.I) if _toks(x)]
            new = [x for x in parts if not _toks(x) <= bg_toks]
            if new and len(new) < len(parts):
                i = dict(i, name=" and ".join(new), otherNames=[])
        fixed.append(i)
    out = fixed
    # ... and another form, dose or model of the treatment named is not what it was added to: it is what it is compared with
    # (NCT00450333 "Dynepo (Epoetin delta) added to Dynepo", NCT05551117 vobramitamab duocarmazine added to its own doses,
    # NCT00594321 one SPACE device added to another)
    act_norm = {_norm_treatment(signals.clean(i["name"])) for i in out}
    names = [b for b in names if _norm_treatment(b) not in act_norm]
    # mapper 0.11 (round-2 audit): an open-label period of the same drug every arm moves on to is not what it was added to
    # (NCT03715153 "bumetanide added to Open-Label BUMETANIDE weeks 26-52")
    act_words = {w for i in out for w in _toks(signals.clean(i["name"])) if len(w) >= 5 and w not in TITLE_GENERIC}
    names = [b for b in names if not ({w for w in _toks(b) if len(w) >= 5 and w not in TITLE_GENERIC} & act_words)]
    return out, names


def _named_comparator(ps: dict, active: list[dict]) -> list[dict]:
    """Mapper 0.10: interventions an arm's own description calls the comparator (NCT01386008: "investigational enfilcon A
    contact lenses in one eye and comparator senofilcon A worn in the other", one arm filed as other)."""
    out = []
    for a in _arms(ps).values():
        d = a.get("description") or ""
        for m in re.finditer(r"(?i)\bcomparator\s+((?:[\w-]+\s+){0,2}[\w-]+)|((?:[\w-]+\s+){0,2}[\w-]+)\s+(?:as|is) (?:the |a )?comparator\b", d):
            words = {w.lower() for w in re.findall(r"[A-Za-z][\w-]{3,}", m.group(1) or m.group(2) or "")}
            for i in active:
                # a registry's own spelling slips count (NCT01386008: "senfilcon A" and "comparator senofilcon A")
                if i not in out and any(difflib.SequenceMatcher(None, x, y).ratio() >= 0.9 for x in _name_words(i) for y in words):
                    out.append(i)
    return out


def _factorial(ps: dict) -> bool:
    return _get(ps, "designModule", "designInfo", "interventionModel") == "FACTORIAL"


def _factors(ps: dict) -> list[dict]:
    """Mapper 0.10: a factorial trial's treatments are every factor it tests, each on its own; 0.8's background rule had read
    "Insulin Glargine plus placebo pill" as a control and dropped insulin glargine from NCT00366301 (Web's question, 1 Dec)."""
    aim = ps.get("armsInterventionsModule") or {}
    ivs = [_bracket_named(i) for i in (aim.get("interventions") or []) if i.get("name") and not PLACEBO.search(i["name"])]
    out = [i for i in ivs if not CONTROL_NAME.search(signals.clean(i["name"]) or "") and not _group_only(i["name"])]
    return _drop_ancillary(out) or out


def _same_treatment(ps: dict, active: list[dict]) -> str | None:
    """Mapper 0.10: a randomised trial whose every arm gets the treatment named, with no placebo or untreated arm, compares
    doses, routes or schedules of it (NCT00136591, two bortezomib schedules, "an arm closed due to lack of efficacy"); so
    does a trial with no arms on record whose title compares them (NCT00343096 "Comparing 3 Routes of Delivering Lorazepam":
    buccal was worse than IV, read as lorazepam failing)."""
    title = " ".join(filter(None, [_get(ps, "identificationModule", "briefTitle"), _get(ps, "identificationModule", "officialTitle")]))
    arms = _arms(ps)
    names = {_norm_treatment(i["name"]) for i in active}
    if not arms:
        return title[:120] if len(names) == 1 and COMPARE_TITLE.search(title) else None
    if _get(ps, "designModule", "designInfo", "allocation") != "RANDOMIZED" or len(arms) < 2:
        return None
    # a comparison, not dose arms of one drug tested together (NCT00994214, four BIM 23A760 doses, "does not support expected
    # inhibition", is the drug failing): an arm filed as the active comparator, or a title that compares
    if re.search(r"(?i)\bnon-?comparative\b", title):  # NCT00994214 "Noncomparative ... Different Doses of BIM 23A760"
        return None
    if not (any(a.get("type") == "ACTIVE_COMPARATOR" for a in arms.values())
            or re.search(r"(?i)\b(vs\.?|versus|compar\w*)\b", title) or COMPARE_TITLE.search(title)):
        return None
    if any(_arm_is_placebo(a) or _label_control(a) or a.get("type") in PLACEBO_ARMS for a in arms.values()):
        return None
    every = [i for i in (_get(ps, "armsInterventionsModule", "interventions") or []) if i.get("name")]
    for a in arms.values():
        got = {_norm_treatment(i["name"]) for i in every if a.get("label") in (i.get("armGroupLabels") or [])}
        got |= {_norm_treatment(re.sub(r"^\w+:\s*", "", x)) for x in (a.get("interventionNames") or [])}
        if not names <= got:
            return None
    return " / ".join(a.get("label") or "" for a in arms.values())[:200]


RT_EXPANSION = {"SBRT": "stereotactic", "SABR": "stereotactic", "IMRT": "intensity", "SRS": "radiosurgery", "WBRT": "whole brain",
                "TACE": "chemoemboli", "HIPEC": "hyperthermic", "ASCT": "stem cell", "HSCT": "stem cell|hematopoietic|haematopoietic",
                "PCI": "cranial|coronary", "IORT": "intraoperative", "PRRT": "peptide receptor"}


def _title_only(ps: dict, active: list[dict], background: list[str], study: dict | None = None) -> str | None:
    """Mapper 0.10: a treatment the title names that the interventions do not list (NCT03791398 "ONC201 + Nivolumab", with
    nivolumab given in every arm and not listed; NCT03203304 "Stereotactic Body Radiotherapy (SBRT) Followed by
    Immunotherapy"): the claim cannot say what was given."""
    title = _get(ps, "identificationModule", "briefTitle") or ""
    aim = ps.get("armsInterventionsModule") or {}
    given = " ".join((i.get("name") or "") + " " + " ".join(i.get("otherNames") or []) for i in (aim.get("interventions") or [])).lower()
    given += " " + " ".join(background).lower() + " " + " ".join(i["name"] for i in active).lower()
    # the registry's own indexing of the interventions names brands and codes by their drug ("Taxotere" is docetaxel,
    # "rhuMAB-VEGF" bevacizumab, "LDV/SOF" ledipasvir and sofosbuvir)
    given += " " + " ".join(m.get("term") or "" for m in (_get(study or {}, "derivedSection", "interventionBrowseModule", "meshes") or [])).lower()
    conds = " ".join(_get(ps, "conditionsModule", "conditions") or []).lower()
    abbrs = {t for i in (aim.get("interventions") or []) for t in re.findall(r"\b[A-Z]{2,5}\b", i.get("name") or "")}
    for w0 in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", title):
        w = w0.split("-")[-1]  # "64Cu-DOTA-pembrolizumab": the drug is the last part; "Proof-of-concept" is no drug
        low = w.lower()
        named = (DRUG_STEM.match(w) and low not in {"concept", "accept", "except", "intercept", "anthracycline", "anthracyclines"}
                 and len(w) >= 6) or w0 in TITLE_RT
        if w0 in TITLE_RT and re.search(RT_EXPANSION.get(w0, "^$"), given):
            continue
        if not named or low in given or low in conds or re.search(r"(?<![a-z])" + re.escape(low[:7]), given):
            continue
        if any(a[0] == w[0].upper() for a in abbrs):  # "Ledipasvir/Sofosbuvir" listed as "LDV/SOF"
            continue
        return w0
    return None


def _measure_head(m: str, limit: int = 90) -> str | None:
    """The head of an outcome measure, for the summary sentence: cut at its first qualifier outside brackets, never mid-word
    and never inside a bracket (NCT00096109 "Response Rate (Complete Response (CR) +Partial Response (PR)" was cut open)."""
    m = re.sub(r"\s+", " ", m or "").strip().rstrip(".:;, ")
    # a part or phase tag in front: "Phase II: Progression Free Survival", "Part 2 (Double-blind, Randomized Part): ..."
    m = re.sub(r"(?i)^(phase|part|stage|cohort|period)\s*[0-9A-Z]{1,4}[ab]?\s*(\([^)]{0,60}\))?\s*[:\-\u2013]\s*", "", m)
    if len(m) <= limit and balanced(m) == m:
        return m
    whole = m
    sep = re.compile(r"\s(\(|at\b|from\b|as (measured|assessed)|assessed\b|measured\b|using\b|by\b|among\b|in (participants|patients|subjects)\b"
                     r"|over\b|during\b|following\b|after\b|within\b|up to\b|through\b|per\b)|[,;:]\s|\s[-\u2013]\s", re.I)
    depth = 0
    for i, ch in enumerate(m):
        depth += ch in "(["
        depth -= ch in ")]"
        if i >= 15 and depth == 0 and sep.match(m, i):
            head = m[:i].rstrip(".:;, ")
            # mapper 0.13 (L-ctgov-46): the head says it is one; "Participants With Endometritis" was the whole of
            # "Participants With Endometritis, Wound Infection, or Other Post-Cesarean Infections" (DF000000019013)
            if head != whole and len(head) + 1 <= limit:
                head += "\u2026"
            return head if len(head) <= limit and balanced(head.rstrip("\u2026")) == head.rstrip("\u2026") else None
    return None


PARAM = {"MEAN": "mean", "MEDIAN": "median", "COUNT_OF_PARTICIPANTS": "number of participants", "NUMBER": "number",
         "LEAST_SQUARES_MEAN": "least-squares mean", "GEOMETRIC_MEAN": "geometric mean", "COUNT_OF_UNITS": "number of units",
         "GEOMETRIC_LEAST_SQUARES_MEAN": "geometric least-squares mean", "LOG_MEAN": "log mean"}
# mapper 0.13: "Baseline to Day 2" and "Change from baseline" are results, not the baseline (DF000000021923 showed none)
BASELINE_ROW = re.compile(r"(?i)\b((?<!from )baseline(?!\s+(?:to|through|until|-|\u2013)\s)|pre[- ]?(treatment|intervention|procedure|dose|dosing|op\w*|test)?|day 0|week 0|month 0|screening|before)\b")


def _first_primary(study: dict) -> dict | None:
    oms = _get(study, "resultsSection", "outcomeMeasuresModule", "outcomeMeasures") or []
    return next((o for o in oms if o.get("type") == "PRIMARY"), None)


def _posted_harms(study: dict) -> str | None:
    """Mapper 0.13 (L-ctgov-19): for a safety claim with no posted primary outcome about safety, the registry's own
    adverse-event table: participants with a serious adverse event, by group (DF000000010380 showed nothing of its posted
    results)."""
    gs = _get(study, "resultsSection", "adverseEventsModule", "eventGroups") or []
    vals = []
    for g in gs:
        a, r = g.get("seriousNumAffected"), g.get("seriousNumAtRisk")
        if isinstance(a, int) and isinstance(r, int) and r > 0:
            vals.append(f"{_short(signals.clean(g.get('title') or 'group'), 60)}: {a} of {r}")
    if not vals:
        return None
    more = f" (and {len(vals) - 8} more groups)" if len(vals) > 8 else ""
    return ("Posted result for serious adverse events (the registry's adverse-event table; participants with at least "
            "one, of those at risk): " + "; ".join(vals[:8]) + more + ".")


def _results_text(study: dict, want: str | None) -> str:
    """What the record says of the posted results: the outcome the claim names, else the first primary outcome with
    numbers (saying it is not the one named); for a safety claim with no posted safety outcome, the adverse-event table."""
    text = _posted_result(study, want)
    om, named = _primary_for(study, want)
    if not text:
        oms = [o for o in (_get(study, "resultsSection", "outcomeMeasuresModule", "outcomeMeasures") or [])
               if o.get("type") == "PRIMARY"]
        for o in oms:
            t = _posted_result({"resultsSection": {"outcomeMeasuresModule": {"outcomeMeasures": [o]}}}, None)
            if t:
                text = t.replace("Posted result for the first primary outcome",
                                 "Posted result for another primary outcome, not the one the claim names"
                                 if want else "Posted result for a primary outcome", 1)
                break
    if want == "safety" and not (named and text and om is not None):
        harms = _posted_harms(study)
        if harms:
            text = (text + " " + harms) if text else harms
    return text or ""


def _none_analysed(study: dict) -> bool:
    """Mapper 0.10.1 (re-audit c1): results are on the registry but nobody was analysed for the first primary outcome."""
    om = _first_primary(study)
    if not om:
        return False
    counts = [c.get("value") for d in (om.get("denoms") or [])[:1] for c in (d.get("counts") or [])]
    return bool(counts) and all(str(c).strip() in ("0", "") for c in counts)


def _primary_for(study: dict, want: str | None) -> tuple[dict | None, bool]:
    """Mapper 0.13 (L-ctgov-65): the posted primary outcome the claim names (its measure, or for a safety claim the first
    about safety), and whether it is the one the claim names; else the first primary outcome."""
    oms = [o for o in (_get(study, "resultsSection", "outcomeMeasuresModule", "outcomeMeasures") or []) if o.get("type") == "PRIMARY"]
    if not oms:
        return None, False
    if want == "safety":
        hit = next((o for o in oms if _is_safety(signals.clean(o.get("title") or ""))), None)
    elif want:
        w = want.strip().rstrip(".").lower()
        hit = next((o for o in oms if (t := signals.clean(o.get("title") or "").strip().rstrip(".").lower())
                    and (t.startswith(w[:40]) or w.startswith(t[:40]))), None)
    else:
        hit = None
    return (hit, True) if hit else (oms[0], want is None)


def _posted_result(study: dict, want: str | None = None) -> str | None:
    """Mapper 0.10 posted the first primary outcome's first row; 0.10.1 skips a baseline or pre-treatment row and says what the
    numbers are (re-audit c1: NCT05708586 showed the before-treatment pain scores, which read the other way; NCT01599754
    showed "NA" for a median not reached; NCT00818389 gave numbers without saying what they count)."""
    om, named = _primary_for(study, want)
    if not om:
        return None
    counts0 = [c.get("value") for dd in (om.get("denoms") or [])[:1] for c in (dd.get("counts") or [])]
    if counts0 and all(str(c).strip() in ("0", "") for c in counts0):
        return None
    groups = {g.get("id"): signals.clean(g.get("title") or "") for g in om.get("groups") or []}
    n = {c.get("groupId"): c.get("value") for d in (om.get("denoms") or [])[:1] for c in (d.get("counts") or [])}
    rows = [(c, cat) for c in om.get("classes") or [] if not BASELINE_ROW.search(c.get("title") or "")
            for cat in c.get("categories") or [] if not BASELINE_ROW.search(cat.get("title") or "")]
    if not rows:
        return None

    def val(x):
        v = str(x.get("value") or "").strip()
        return "not estimable (NA in the registry)" if v.upper() in ("NA", "N/A") else v

    def label(g):
        return (f"{_short(groups.get(g, g or ''), 60)}" + (f" (n={n[g]})" if n.get(g) not in (None, "") else ""))
    what = "; ".join(x for x in (PARAM.get(om.get("paramType") or ""), signals.clean(om.get("unitOfMeasure") or "")) if x)
    which = ("the first primary outcome about safety" if (named and want == "safety") else
             "the primary outcome the claim names" if (named and want) else
             "the first primary outcome" if named else "the first primary outcome, which is not the outcome the claim names")
    head = (f"Posted result for {which} (\"{_short(signals.clean(om.get('title') or ''), 120)}\""
            + (f"; {what}" if what else ""))
    rowname = lambda c, cat: " / ".join(signals.clean(x) for x in (c.get("title"), cat.get("title")) if x)
    if len(rows) == 1:
        c, cat = rows[0]
        meas = cat.get("measurements") or []
        # mapper 0.13 (L-ctgov-51): up to 8 groups and 10 rows (the outcome has no length limit; DF000000011350 hid 2 of 6)
        vals = [f"{label(x.get('groupId'))}: {val(x)}" for x in meas[:8] if str(x.get("value") or "").strip()]
        if not vals:
            return None
        more = f" (and {len(meas) - 8} more groups)" if len(meas) > 8 else ""
        name = rowname(c, cat)
        return head + (f"; row \"{_short(name, 60)}\"" if name else "") + "): " + "; ".join(vals) + more + "."
    # Round 4 (L-ctgov-42, the checker test): a result in several rows is shown with every row, by group. NCT00603408
    # showed only "Complete response: 2" of 5; its rows are 2, 3, 0, 0, so all 5 responded.
    gids = list(dict.fromkeys(x.get("groupId") for _, cat in rows for x in cat.get("measurements") or []))
    shown = rows[:10]
    parts = []
    for g in gids[:8]:
        cells = []
        for c, cat in shown:
            v = next((val(x) for x in cat.get("measurements") or [] if x.get("groupId") == g and str(x.get("value") or "").strip()), None)
            if v is not None:
                cells.append(f"\"{_short(rowname(c, cat) or 'row', 40)}\" {v}")
        if cells:
            parts.append(f"{label(g)}: " + ", ".join(cells))
    if not parts:
        return None
    more = [f"{len(rows) - 10} more rows" for _ in (1,) if len(rows) > 10] + [f"{len(gids) - 8} more groups" for _ in (1,) if len(gids) > 8]
    return (head + f"; {len(rows)} rows): " + "; ".join(parts) + (f" (and {' and '.join(more)})" if more else "") + ".")


def map_study(study: dict, labels: list[str] | None, *, labelled_by: str, retrieved: str,
              added: str, running_number: int | None = None,
              scores: dict | None = None, name_entry: bool = False, twin_parts: tuple = ("summary", "claim"),
              outside_evidence: str | None = None) -> tuple[dict | None, str | None]:
    """Return (record, None) or (None, skip_reason). A reason starting "held for review" is a hold.
    scores: the classifier's score for each label (needed for a record to count against its claim).
    outside_evidence (mapper 0.13): what the registry's other entries show the stop may rest on (ctgov/outside.py); a stop
    that would count against the claim is then read as resting on evidence from outside this trial, which is unclear."""
    ps = study.get("protocolSection") or {}
    nct = _get(ps, "identificationModule", "nctId")
    if not nct:
        return None, "no NCT number"
    status = _get(ps, "statusModule", "overallStatus")
    if status not in TAKEN_STATUSES:
        return None, f"status {status} not taken in"
    why = (signals.clean(_get(ps, "statusModule", "whyStopped")) or "").strip()
    if not why:
        return None, "no stop reason given in the registry"
    if _get(ps, "designModule", "studyType") != "INTERVENTIONAL":
        return None, "not an interventional study"
    interventions = _get(ps, "armsInterventionsModule", "interventions") or []
    active, picked_by = treatments(ps)
    active = _drop_background(ps, active)
    active = _drop_shared(ps, active, picked_by)
    active = _drop_challenge(ps, active)
    active = _drop_setting(ps, active)  # mapper 0.10.1
    factorial = _factorial(ps)
    if factorial:  # mapper 0.10
        active = _factors(ps) or active
    if not active:
        return None, "no active intervention named"
    conditions, not_conditions = _conditions(ps)
    if not conditions:
        return None, ("no condition named" if not not_conditions
                      else Reason("no condition named (the conditions field lists only controls, interventions or design words)",
                                  "; ".join(not_conditions)))
    if not labels:
        return None, "classifier gave no confident stop reason"
    cats = to_categories(labels)
    if SUCCESS & set(cats):
        return None, "stopped for success or endpoint met"
    if set(cats) <= EMPTY_REASONS:
        return None, "stop reason says nothing about why (invalid or no context)"
    counts = nrr.counts_from_stop_reasons(cats)
    enrol = _get(ps, "designModule", "enrollmentInfo") or {}
    # Mapper 0.7 (Day 7 review): fixed rules on the registry's text may replace the classifier's reading.
    stop_by, read_as, rules_note = labelled_by, None, None
    claim_basis = None

    # ----- mapper 0.3: two independent readers before anything counts against its claim -----
    said = signals.success_statement(why) or signals.benefit_statement(why)  # mapper 0.10: NCT03100409
    if said:  # fix 1 (full run): the classifier never gives Success or Endpoint Met
        return None, Reason(HOLD_SUCCESS, said)
    if counts == "yes":
        if status == "WITHDRAWN":
            return None, Reason(HOLD_WITHDRAWN)
        if enrol.get("type") == "ACTUAL" and enrol.get("count") == 0:  # fix 5 (full run)
            return None, Reason(HOLD_NOBODY)
        outside = _outside_phrase(ps, why)  # mapper 0.10.1: every phrase read, the trial's own IDs set aside
        running = None if outside else signals.running_futility(why)
        if outside:
            # Day 7 (format answer 4): evidence from outside a trial never counts against its claim. The trial is
            # recorded as stopped for another study, which is unclear: it bears on the claim but did not test it here.
            rules_note = (f"DeepFind read the registry's reason as resting on evidence from outside this trial "
                          f"(\"{outside}\"); {_first_reader(labelled_by)} had read it as {_reading(cats)}.")
            cats, stop_by, read_as = ["Another Study"], RULES, OUTSIDE_READ
            counts = nrr.counts_from_stop_reasons(cats)
        elif running:
            # NCT04892680 "operational futility", NCT02547142 "futility with regards to recruitment": not the treatment.
            recruiting = re.search(r"(?i)recruit|enrol|accrual", running)
            rules_note = (f"DeepFind read the futility as being about {'recruiting' if recruiting else 'running'} the trial, "
                          f"not the treatment (\"{running}\"); {_first_reader(labelled_by)} had read it as {_reading(cats)}.")
            cats = ["Insufficient Enrolment"] if recruiting else ["Logistics or Resources"]
            stop_by = RULES
            read_as = "futility in recruiting the trial, not the treatment" if recruiting else "futility in running the trial, not the treatment"
            counts = nrr.counts_from_stop_reasons(cats)
        elif outside_evidence:
            # mapper 0.13 (round 5; format 0.1.3): the registry's other entries show the stop may rest on evidence from
            # outside this trial (the ancrod trials NCT00141011 and NCT00300196, one sponsor, both "Futility", both ended
            # 2008-12; basiliximab's extension NCT01061996). The format never counts such evidence against the claim.
            rules_note = (f"DeepFind's rules read the registry's reason as resting on evidence from outside this trial: "
                          f"{outside_evidence}. Evidence from outside a trial never counts against its claim; "
                          f"{_first_reader(labelled_by)} had read the reason as {_reading(cats)}.")
            # the claim stays the one the stop speaks to (XL999's cardiac toxicity: that it can be used safely), now unclear
            claim_basis = (list(cats), counts)
            cats, stop_by, read_as = ["Another Study"], RULES, OUTSIDE_ACROSS_READ
            counts = nrr.counts_from_stop_reasons(cats)
    model_cats = cats
    if counts == "yes" and stop_by == labelled_by:
        # mapper 0.11 (round-2 audit): the record now shows the registry's own words beside the reading, so the reading must agree
        # with them. NCT01653418 "high rate of morbidity and mortality" was read as lack of efficacy (6 of 8 complete responses);
        # "lack of activity and G3-4 toxicity" read as safety alone loses the efficacy failure.
        eff, harm = signals.efficacy_failure(why), signals.harm_statement(why)
        yes_cats = YES_CATEGORIES & set(cats)
        if yes_cats == {"Negative"} and harm and not eff:
            rules_note = (f"DeepFind read the registry's reason as about harm (\"{harm}\"), not about whether it works; "
                          f"{_first_reader(labelled_by)} had read it as {_reading(cats)}.")
            cats, stop_by = ["Safety and Side Effects"] + [c for c in cats if c != "Negative"], RULES
        elif yes_cats == {"Negative"} and eff and harm and not signals.harm_denied(why):
            # mapper 0.13 (L-ctgov-55): a reason naming harm as well as a lack of effect was read as lack of effect only, so
            # a search for safety stops missed it (NCT01653418's kind: "lack of activity and G3-4 toxicity")
            rules_note = (f"DeepFind read the registry's reason as also saying the treatment did harm (\"{harm}\"); "
                          f"{_first_reader(labelled_by)} had read it as {_reading(cats)} only.")
            cats, stop_by = cats + ["Safety and Side Effects"], RULES
        elif yes_cats == {"Safety and Side Effects"} and eff and harm and not signals.harm_denied(why):
            rules_note = (f"DeepFind read the registry's reason as also saying the treatment did not work (\"{eff}\"); "
                          f"{_first_reader(labelled_by)} had read it as {_reading(cats)} only.")
            cats, stop_by = ["Negative"] + cats, RULES
    if counts == "yes":
        in_control = signals.control_arm(why) or _named_control_group(ps, why)
        if in_control:  # fix 2 (full run): NCT04402580 "high rate of relapse in the active comparator arm"
            return None, Reason(HOLD_CONTROL_ARM, in_control)
        unclaimed = _unclaimed_named(ps, active, why)
        if unclaimed:  # mapper 0.8
            return None, Reason(HOLD_UNCLAIMED, unclaimed)
        failure = signals.failure_statement(why)
        denied = signals.harm_denied(why)
        if denied and YES_CATEGORIES & set(cats) == {"Safety and Side Effects"}:
            # NCT00577356 "Safety reasons, though no safety issues arose."; NCT06162351 "No signal of significant toxicity"
            return None, Reason(HOLD_HARM_DENIED, denied)
        doubted = signals.harm_doubted(why)
        if doubted and YES_CATEGORIES & set(cats) == {"Safety and Side Effects"}:
            # mapper 0.7: NCT05631431 "a safety issue that was later found to be negligible"
            return None, Reason(HOLD_HARM_DOUBTED, doubted)
        cannot = signals.no_assessment(why)
        if cannot:  # mapper 0.7: NCT06659289 "would not allow for a meaningful assessment of the treatment effect"
            return None, Reason(HOLD_NO_ASSESSMENT, cannot)
        few = signals.too_few(why, failure)
        if few:
            return None, Reason(HOLD_TOO_FEW, few)
        unclear_futility = signals.futility_unclear(why)
        if unclear_futility:  # mapper 0.7: NCT01275976 "Futility and limited feasibility"
            return None, Reason(HOLD_FUTILITY_UNCLEAR, unclear_futility)
        pilot = signals.pilot_criteria(why)
        if pilot:  # mapper 0.10: NCT04610879
            return None, Reason(HOLD_PILOT, pilot)
        # mapper 0.10.1 (re-audit c1): a stop reason the trial itself could not have given. Nobody received the treatment;
        # or the trial measured only drug levels (or ran in healthy volunteers) and was stopped for lack of efficacy, which must
        # then rest on other evidence (NCT02041091, tabalumab by auto-injector or syringe, a drug-level study)
        nobody = signals.no_one_treated(why)
        if nobody:
            return None, Reason(HOLD_NO_DATA, nobody)
        prim = [signals.clean(o["measure"]).strip() for o in (_get(ps, "outcomesModule", "primaryOutcomes") or []) if o.get("measure")]
        if YES_CATEGORIES & set(cats) == {"Negative"}:
            # ... unless the stop is about the drug levels themselves (NCT01640249 "unacceptable pharmacokinetic (PK) profile")
            healthy = bool(conditions) and all(HEALTHY.fullmatch(c.strip()) for c in conditions)
            if (prim and not [m for m in prim if not _is_safety(m) and not _is_pk(m)]
                    and (all(_is_pk(m) and not _is_safety(m) for m in prim) or healthy)
                    and not re.search(r"(?i)\bPK\b|pharmaco\w*|exposure|levels?\b|concentration|bioavailab|absorption|clearance|DBS", why)):
                return None, Reason(HOLD_NO_DATA, "primary outcomes: " + "; ".join(prim)[:160])
        if factorial:  # mapper 0.10: NCT00721110 lidocaine and ketamine, each on its own
            return None, Reason(HOLD_FACTORIAL, "; ".join(i["name"] for i in active)[:200])
        if labelled_by.startswith("model:"):  # fix 3 (full run)
            score = _yes_score(model_cats, scores)
            if score is None or score < YES_MIN_SCORE:
                return None, Reason(HOLD_LOW_SCORE, f"score {score:.2f}" if score is not None else "no score kept")
        if not failure:  # fix 2 (full run)
            return None, Reason(HOLD_NO_FAILURE)
        some = re.search(r"(?i)\bin (one|some|two|several|certain) of the (treatment |study |dose |dosing )?(groups|arms|cohorts)\b", why)
        if some:  # round 4 (L-ctgov-41): NCT00589693 "lower cure rates and higher mortality rates in one of the treatment groups"
            return None, Reason(HOLD_PART, some.group(0))
        part = _part_of_trial(ps, active, why)
        if part:  # mapper 0.7: NCT03838848 "Cohort D and E were considered to have no significant clinical benefit"
            return None, Reason(HOLD_PART, part)
    if "Another Study" in cats and stop_by == labelled_by:
        own = _names_own(ps, why)
        if own and not _outside_phrase(ps, why):  # mapper 0.10: NCT04052204 "evaluated in study B9991040", its own
            return None, Reason(HOLD_OWN_STUDY, own)
    problem = _design_problem(ps, active, picked_by)
    if factorial and problem and problem[0] == HOLD_BACKGROUND:
        # mapper 0.10.1: only the background rule misreads a factorial trial (a placebo of the other factor in each arm,
        # NCT00366301); 0.10 skipped every design hold and published 53 held trials, regimens compared head to head among them
        problem = None
    if problem:  # mapper 0.7: whatever the stop reason, a claim that misstates what was tested is not published
        return None, Reason(*problem)

    # ----- what was tested and on what -----
    split = None if factorial else _with_or_without(ps, active, picked_by)
    background = []
    if not factorial:
        active, background = _added_to(ps, active, split)
    if counts in ("yes", "unclear"):
        same = _same_treatment(ps, active)
        if same:  # mapper 0.10
            return None, Reason(HOLD_SAME, same)
    compared = _named_comparator(ps, active)
    if compared and len(compared) < len(active):
        if counts in ("yes", "unclear"):  # mapper 0.10: the harm cannot be put on one of two products the same people used
            return None, Reason(HOLD_HEAD_TO_HEAD, " / ".join(i["name"] for i in active)[:200])
        active = [i for i in active if i not in compared]
    if counts in ("yes", "unclear") and background:
        # an active comparator (not a placebo arm, whose label names the drug it stands in for: "MMF Placebo") named for the
        # treatment claimed as added, and for none of what it was added to
        def names(label, n):
            return re.search(r"(?<![a-z])" + re.escape(_norm_treatment(n)) + r"(?![a-z])", label)
        # (beside a placebo arm, sponsors file the treatment arms as active comparators: NCT00318474 MMF, NCT00849667 farletuzumab)
        arms_ = list(_arms(ps).values())
        no_placebo = not any(_arm_is_placebo(a) for a in arms_)
        comp_labels = [(a.get("label") or "").lower() for a in arms_
                       if no_placebo and a.get("type") == "ACTIVE_COMPARATOR" and not PLACEBO.search(a.get("label") or "")
                       and not re.search(r"(?i)\bmatching\b", a.get("label") or "")]
        inverted = [i["name"] for i in active for lab in comp_labels if names(lab, i["name"]) and not any(names(lab, b) for b in background)]
        if inverted:  # mapper 0.10.1: NCT01077518 "Ofatumumab Bendamustine Combination Compared With Bendamustine Monotherapy"
            return None, Reason(HOLD_INVERTED, inverted[0])
    titled = _title_only(ps, active, background, study) if counts in ("yes", "unclear") else None
    if titled:  # mapper 0.10
        return None, Reason(HOLD_TITLE, titled)
    if counts == "yes" and background and "Safety and Side Effects" in cats:
        title = (_get(ps, "identificationModule", "briefTitle") or "").lower()
        first = {b: title.find(b.split()[0].lower()) for b in background}
        lead = min([title.find(w) for i in active for w in _name_words(i) if title.find(w) >= 0] or [10 ** 6])
        main = [b for b in background if 0 <= first[b] < lead]  # the background named before the added treatment, or alone
        if re.search(r"(?i)with or without|\+/-|\u00b1", title):
            main = []  # "Carboplatin and Paclitaxel With or Without MEDI-575": the one added is the subject
        if main and not any(w in why.lower() for i in active for w in _name_words(i)):
            # mapper 0.10: NCT05930951, "toxicity" in a trial of OBT076 with or without balstilimab after it
            return None, Reason(HOLD_ADDON_HARM, main[0])
    names = _claim_names(active)
    if names and all(re.fullmatch(r"(?i)(standard |conventional |combination |induction |salvage )?(chemotherapy|treatment|therapy|"
                                  r"intervention|drug|medication|study drug|investigational product|study treatment)", n) for n in names):
        # mapper 0.11 (round-2 audit): NCT00740181 names its regimen only "chemotherapy"; the title names decitabine, cytarabine
        # and G-CSF, so the claim points to the title's treatment rather than restate a word that names none
        names = [f"the treatment the title names (\"{names[0]}\" in the registry)"] if len(names) == 1 else names
    if not split:
        names = _variants(_title_order(ps, names))  # mapper 0.10.1
    primaries = [signals.clean(o["measure"]).strip() for o in (_get(ps, "outcomesModule", "primaryOutcomes") or [])
                 if o.get("measure")]
    design = _get(ps, "designModule", "designInfo") or {}
    title = _trial_title(ps)
    separate = _separate_arms(ps, active)
    # mapper 0.13 (L-ctgov-20): the claim names every treatment where it reads in 300 characters, not "and N more"; the
    # first line keeps its short form
    ops = [n for n in names if OPERATION_NAME.search(n)]
    harm_only = counts == "yes" and "Safety and Side Effects" in cats and "Negative" not in cats
    if harm_only and ops and len(ops) < len(names) and not split and not background and not factorial \
            and not OPERATION_NAME.search(why):
        # mapper 0.13 (L-ctgov-45): a stop for the drugs' toxicity is not the operation's: the operation is named as given
        # with them, not as tested for safety (DF000000002814's kind: gemcitabine and cisplatin with surgery)
        drugs = [n for n in names if n not in ops]
        intv_text = (_subject(drugs, None, [], False, 99, 100, True, False)
                     + ", given with " + _listing(ops, 99, 100, "treatments", True, quote=True) + ",")
    else:
        together = _together_arms(ps, active)
        full = _subject(names, split, background, factorial, 99, 100, True, separate, together)
        if len(full) <= 300:
            intv_text = full
        else:
            keep = 3 if len(_subject(names, split, background, factorial, 3, 100, True, separate, together)) <= 140 else 2
            intv_text = _subject(names, split, background, factorial, keep, 100, True, separate, together)
        versus = [] if (split or background or factorial or separate or together) else _compared_with(ps, active)
        if versus:
            intv_text += ", compared with " + _listing(versus, 99, 100, "treatments", True, quote=True) + ","
    part = _failed_part(ps, why) if counts == "yes" else None
    if part:
        # mapper 0.13 (round 5): the claim is the failed cohort's, in the trial's own arm label (DF000000010477)
        intv_text = f"in its arm \"{signals.clean(part)}\", {intv_text}"
    # mapper 0.13 (round 5, L-ctgov-61): twins (two entries with the same title and treatment) are told apart in the claim
    # by the official title where it differs, else by the registry entry; in the first line by the enrolment, else the entry
    brief = signals.clean(_get(ps, "identificationModule", "briefTitle")) or ""
    official = signals.clean(_get(ps, "identificationModule", "officialTitle")) or ""
    # mapper 0.13.1: only the part that is another record's word for word changes (SABRE-L's claim was SABRE-R's, and its
    # first line lost its title's end to an enrolment that told nothing apart)
    claim_twin = name_entry if "claim" in twin_parts else False
    line_twin = name_entry if "summary" in twin_parts else False
    claim_title = _as_quote(official) if (claim_twin and official and official != brief and claim_twin != "number") else title
    claim = _claim(claim_title, intv_text, primaries, *(claim_basis or (cats, counts)),
                   entry=f"registry entry {nct}" if claim_twin == "number" else None)

    tested_on = {"description": "Conditions listed in the registry: " + "; ".join(conditions + not_conditions)}
    if enrol.get("type") == "ACTUAL" and isinstance(enrol.get("count"), int):
        tested_on["sample_size"] = enrol["count"]
        tested_on["sample_unit"] = "participants enrolled"
    elif isinstance(enrol.get("count"), int):
        tested_on["description"] += f" (planned enrolment {enrol['count']:,}, an estimate; not the number actually enrolled)"

    phase = _phase(_get(ps, "designModule", "phases"))
    bits = [x for x in (
        (phase + " interventional study") if phase else "interventional study",
        ALLOCATION.get(design.get("allocation")),
        MODEL.get(design.get("interventionModel")),
        MASKING.get(_get(design, "maskingInfo", "masking")),
        ("primary purpose: " + design["primaryPurpose"].lower().replace("_", " ")) if design.get("primaryPurpose") else None,
    ) if x]
    method = {"description": "; ".join(bits).capitalize() + ". Interventions: " + "; ".join(
        f"{signals.clean(i['name'])} ({i.get('type', 'OTHER').lower().replace('_', ' ')})" for i in interventions if i.get("name"))}
    if design.get("allocation") == "RANDOMIZED":
        method["design"] = "randomised trial"
    elif design.get("interventionModel") == "SINGLE_GROUP":
        method["design"] = "single-group trial"
    elif design.get("allocation") == "NON_RANDOMIZED":
        method["design"] = "non-randomised trial"
    start = _get(ps, "statusModule", "startDateStruct", "date")
    method["preregistered"] = _registered_in_advance(_get(ps, "statusModule", "studyFirstSubmitDate"), start)

    has_results = bool(study.get("hasResults"))
    # mapper 0.13 (L-ctgov-65): the posted result shown is for the outcome the claim names, or says it is not
    named_m = re.search(r"primary outcome: (.+?)(?: \(and \d+ more primary outcomes?\))?\.?$", claim)
    want_posted = ("safety" if claim.rstrip(".").endswith("can be used safely as tested") else
                   named_m.group(1).strip().strip('"') if named_m else None)
    # mapper 0.13.3 (the sweep of 10 Dec 2026): no full stop after a quoted reason that already ends in one (61 issued
    # records read 'Reason given in the registry: "....". ', DF000000022020, DF000000004463)
    quoted_why = f"\"{why}\"" + ("" if re.search(r"[.!?]$", why or "") else ".")
    outcome = {"description": (
        f"Overall status in the registry: {status}. Reason given in the registry: {quoted_why} "
        f"Results posted on ClinicalTrials.gov: {'yes' if has_results else 'no'}"
        + (", with no participants analysed for the first primary outcome" if has_results and _none_analysed(study) else "") + "."
        + (f" {_results_text(study, want_posted)}" if has_results and _results_text(study, want_posted) else "")
        + (f" {rules_note}" if rules_note else ""))}

    # ----- who stands behind it -----
    # Fix 2: sponsors tag background papers as RESULT, so a linked paper does not raise the tier.
    # The registry's own RESULT PubMed IDs are kept in original_labels as the source's words.
    refs = _get(ps, "referencesModule", "references") or []
    result_pmids = [str(r["pmid"]) for r in refs if r.get("type") == "RESULT" and r.get("pmid")]
    tier = "registry"
    links = {"registration": STUDY_URL + nct}

    # ----- the one sentence -----
    status_phrase = TAKEN_STATUSES[status]
    # Fix 6 (full run): an empty reason beside a real one adds nothing to the sentence (it stays in stop_reasons).
    said_cats = [c for c in cats if c not in EMPTY_REASONS] or cats
    readings = [read_as] if read_as else [" and ".join(REASON_PHRASE[c] for c in said_cats)]
    if len(said_cats) > 1 and not read_as:  # the full list stays in stop_reasons
        readings.append(f"{REASON_PHRASE[said_cats[0]]} and {len(said_cats) - 1} other reason{'s' if len(said_cats) > 2 else ''}")
    if read_as == OUTSIDE_ACROSS_READ:
        # mapper 0.13 (round 5): the reading's short form, before the title or the stop reason is cut for it (the outcome
        # names the evidence); DF000000011835's title lost "Diabetes" to the long one
        readings.append("resting on outside evidence")
    # name_entry: the registry's own number in the sentence, for trials whose sentence would otherwise be another's
    # (mapper 0.5: 124 records in the 0.3 run shared their sentence, e.g. two taranabant trials of 1,000 stopped for futility).
    how_sure = f"registry entry {nct}" if line_twin == "number" else "registry entry"
    # Mapper 0.7: the sentence says whose reading the reason is (NCT00550849 "Enrollment discontinued after second cohort
    # completed" misread as too few enrolling, and stated as fact). Mapper 0.11 (Web's decision after the round-2 audit, 3 Dec
    # 2026): the sentence is built on the registry's own words, the trial's title and its stop reason in quotation marks, with
    # whose reading that is; 0.7 to 0.10.1 rebuilt the trial from its condition list and intervention names, and the round-2
    # reader audit found 50 of 102 counts-against records misleading or wrong, mostly from what that rebuilding lost (the
    # population in the title, the treatment a generic name hid, a comparison read as an add-on).
    if stop_by.startswith("model:"):
        judges = ("which an automatic classifier reads as ", "read by a classifier as ")
    elif stop_by.startswith("rules:"):
        judges = ("which DeepFind reads as ", "read by DeepFind as ")
    else:
        judges = ("read as ", "read as ")
    tail = COUNTS_TAIL[counts]
    if read_as in (OUTSIDE_READ, OUTSIDE_ACROSS_READ):
        tail = ""
    elif read_as and " not " in read_as:
        tail = ""
    measures = [x.rstrip(".:;, ") for x in primaries]
    efficacy = [m for m in measures if not _is_safety(m) and not _is_pk(m)]
    if efficacy and sum(_is_safety(m) for m in measures) > len(measures) / 2:
        mtext = "mainly safety"  # mapper 0.10: NCT00983437, ten of its eleven primary outcomes measure safety
    elif efficacy:
        mtext = efficacy[0]
    elif measures and all(_is_safety(m) for m in measures):
        mtext = "only safety"
    elif measures:
        mtext = measures[0]
    else:
        mtext = None
    # what was measured goes into the sentence where the record bears on the claim (L-sent-1: NCT00366301 measured C-reactive
    # protein, and a first line without it read as metformin failing in diabetes)
    want_m = counts in ("yes", "unclear") and mtext
    # round 5 (Web, 6 Dec 11:46: "fix the 79"): the whole measure first, where it fits; 0.13's first version began at the
    # head of 90, so a measure longer than that was cut even with room for it (DF000000002038 "…disease…")
    m_levels = [x for x in ((_measure_head(mtext, 400), _measure_head(mtext, 90), _measure_head(mtext, 60), _measure_head(mtext, 40))
                            if want_m else ()) if x]
    if want_m:  # shorter still, cut at a word, rather than no measure at all (L-word-12: 1,227 first lines lost theirs in 0.10.1)
        base = m_levels[-1] if m_levels else _as_quote(mtext)
        m_levels += [_cut_words(base, n) for n in (60, 45) if len(base) > n]
    m_levels = sorted(dict.fromkeys(m_levels), key=len, reverse=True)
    DROP = 99
    enrolled_n = f"{tested_on['sample_size']:,} enrolled" if status == "TERMINATED" and "sample_size" in tested_on else ""
    w_full = _as_quote(why)
    key = None  # the words of the stop reason its reading rests on, kept in the quote however short (_cut_reason)
    if counts in ("yes", "unclear"):
        if read_as == OUTSIDE_READ or "Another Study" in cats:
            # the phrase that names the other study, where there is one: NCT02388152 "New data: The study was terminated based
            # on new efficacy data from another study"
            phrases = _outside_phrase(ps, why, every=True)
            key = next((x for x in phrases if re.search(r"(?i)stud|trial|program|cohort|phase|NCT", x)), phrases[0] if phrases else None)
            # round 4 (L-ctgov-44): the quote keeps what the other study found as well as its name (NCT05439941 was cut at
            # "did not meet the…", NCT01251354 before "the primary endpoint will not be reached")
            key = _join_key(why, key, _found(why))
        elif read_as and read_as.startswith("futility in"):
            key = signals.running_futility(why)
        key = key or signals.failure_statement(why) or signals.efficacy_failure(why) or signals.harm_statement(why)
        # round 4 (L-ctgov-44): a short failure phrase grows to what was not met (NCT03263091 "Study did not meet its primary
        # efficacy…" lost "endpoint"; scan result_cut found 12 such counts-against records)
        found = _found(why)
        if found and (not key or key.lower() in found.lower()):
            key = found
    # round 4 (L-ctgov-44): a stop of one part, cohort or arm keeps those words, so the quote never reads as the whole trial's
    # (NCT00979134 "Termination of study enrolment to Part C, Cohort 3 ... was based on ... Study D2610C00004" was quoted
    # from "…analysis of data from Study D2610C00004")
    part = PART_STOP.search(why[:160])
    if part and counts in ("yes", "unclear"):
        key = _join_key(why, key, why[part.start():part.end()])
    # mapper 0.13.1 (A-93): the quote keeps whose finding it is, where the reason says so before what was found ("The IDMC
    # recommended …", "Based on data collected, …", "The interim analysis data …"): 0.13 kept the end and dropped the start
    base_key = key
    prov_key = None
    # mapper 0.13.1 (A-93): the quote keeps whose finding it is, where the reason says so before what was found ("The IDMC
    # recommended …", "Based on data collected, …"): 0.13 kept the end and dropped the start. Only where the first line still
    # says what was measured with it: a first line without the measure can say more than the trial did (L-sent-1)
    if key and counts in ("yes", "unclear") and key in why:
        prov = PROVENANCE.search(why[:why.find(key)])
        if prov:
            prov_key = _join_key(why, prov.group(0).strip(), key, most=80)

    def norm_key(k):
        return re.sub(r"\s+", " ", k.replace('"', "'").replace("\u201c", "'").replace("\u201d", "'")).strip(" .;:,") if k else None

    def fit(key):
        wmin = len(key) + 6 if key and len(key) <= 120 else None
        # mapper 0.13 (L-ctgov-64): the first line says the measure is one of several when the trial registered several
        n_primary = len(measures)
        ofn = f" (one of {n_primary} primary outcomes)" if n_primary > 1 and mtext not in ("mainly safety", "only safety") else ""
        st = dict(enrolled=True, judge=0, reading=0, w=None, phase=True, m=0, title=None, force=False, ofn=True)
        steps = [dict(st)]
        # mapper 0.13 (L-ctgov-61: 43 issued first lines said "A trial" where the registry gives the phase): the phase, a few
        # characters, goes only at the last steps; and "one of N primary outcomes" goes before the measure itself is cut
        # round 5: the enrolment (how many took part) goes after the longer wordings of whose reading it is, which say nothing more
        for change in [[("judge", 1)], [("reading", len(readings) - 1)]] + ([] if line_twin else [[("enrolled", False)]]) + [
                       [("w", 140)], [("m", 1)], [("w", 90)], [("ofn", False)], [("m", 2)], [("w", 60)], [("m", 3)],
                       # round 5: the phase goes before the measure does (L-sent-1: a first line without what was measured can
                       # say more than the trial did; NCT01895127 lost its measure to "phase 2" and the enrolment)
                       [("phase", False)], [("m", DROP)],
                       # the title (who was tested) is cut only after the measure has gone: a fragment of the measure tells less
                       [("title", 150)], [("w", 45)], [("title", 120)], [("w", 35)], [("title", 100)], [("title", 80)], [("title", 60)],
                       [("title", 50)], [("force", True), ("title", 80)], [("title", 60)]] + ([[("enrolled", False)]] if line_twin else []):
            for k, v in change:
                st[k] = v
            steps.append(dict(st))
        def wcut(x):
            w = x["w"]
            return max(w, wmin) if (w is not None and wmin and not x["force"]) else w

        def sentence(x):
            lead = f"{phase} trial" if (phase and x["phase"]) else "trial"
            article = "An" if lead[0] in "aeiou" else "A"  # fix 11 (full run): "An early phase 1 trial"
            bits = [b for b in (enrolled_n if x["enrolled"] else "",) if b]
            m = m_levels[min(x["m"], len(m_levels) - 1)] if m_levels and x["m"] < DROP else None
            return (f"{article} {lead}, \"{_cut_words(title, x['title'], verbatim=True)}\""
                    + (f" ({'; '.join(bits)})" if bits else "")
                    + (f", measuring {m}{ofn if x['ofn'] else ''}," if m else ",")
                    + f" was {status_phrase}; reason given: \"{_cut_reason(w_full, wcut(x), key)}\", {judges[x['judge']]}{readings[x['reading']]}{tail}"
                    + f" ({how_sure}).")
        summary = None
        for i, x in enumerate(steps):
            if len(sentence(x)) <= SUMMARY_MAX:
                # mapper 0.13 (round 5, L-ctgov-64): give back what the earlier steps gave up, the last given up first, each
                # tried while everything less needed is still given up. Round 4 gave back in a fixed list, so the enrolment
                # (needed least) came back while the stop reason stayed cut (DF000000001359 lost "dose level (60 mg/m2) in Part
                # I" to "(5 enrolled)"): the first line now keeps what is most needed whole before it adds anything less.
                def richer(k, v, cur):
                    if k in ("w", "title"):
                        return (v or 10 ** 6) > (cur or 10 ** 6)
                    if k in ("m", "reading", "judge"):
                        return v < cur
                    if k == "force":
                        return cur and not v
                    return v and not cur
                for j in range(i, 0, -1):
                    before = steps[j - 1]
                    keys = [k for k in steps[j] if steps[j][k] != before[k]]
                    y = dict(x, **{k: before[k] for k in keys if richer(k, before[k], x[k])})
                    if y != x and len(sentence(y)) <= SUMMARY_MAX:
                        x = y
                # then the title, and the stop reason, grow into whatever room is left, five characters at a time (a cut one
                # keeps as many of the registry's words as fit; round 5: DF000000013387 kept 33 of its 71 characters)
                for k, full_len in (("w", len(w_full)), ("title", len(title))):
                    if x[k] is not None and x[k] < full_len:
                        for v in [None] + list(range(full_len - 5, x[k], -5)):
                            z = dict(x, **{k: v})
                            if len(sentence(z)) <= SUMMARY_MAX:
                                x = z
                                break
                summary = sentence(x)
                break
        return summary

    def costs(s):
        """what a first line gave up that is needed more than whose finding it is: the title cut, the measure left out or
        cut, the phase, the one-of-N note"""
        t = re.search(r'trial, "(.*?)"(?: \(|,)', s)
        m = re.search(r", measuring (.+?), was ", s)
        return ((t is not None and "\u2026" in t.group(1)), bool(want_m and not m), bool(m and "\u2026" in m.group(1).split(" (one of")[0]),
                bool(phase) and not s.startswith(("A phase", "An early phase", "A withdrawn phase")), bool(ofn_wanted) and "primary outcomes)" not in s)

    ofn_wanted = bool(len(measures) > 1 and mtext not in ("mainly safety", "only safety") and want_m)
    base = fit(norm_key(base_key))
    with_prov = fit(norm_key(prov_key)) if prov_key and prov_key != base_key else None
    summary = with_prov if (with_prov and (base is None or all(x <= y for x, y in zip(costs(with_prov), costs(base))))) else base
    if summary is None:
        return None, "summary sentence would not fit 300 characters"

    # ----- subject -----
    tags = []
    for t in conditions + names:
        if t not in tags and len(tags) < 10:
            tags.append(t)
    entities = _condition_entities(study, ps)  # mapper 0.10
    seen = set()
    for i in active:
        if i["name"] in seen:
            continue
        seen.add(i["name"])
        entities.append({"type": ENTITY_TYPE.get(i.get("type"), "other"), "name": i["name"], "id": None})

    original = {
        "overallStatus": status,
        "whyStopped": why,
        "briefTitle": signals.clean(_get(ps, "identificationModule", "briefTitle")),
        "officialTitle": signals.clean(_get(ps, "identificationModule", "officialTitle")),
        # mapper 0.10 (Web, 1 Dec 2026): the registry's own summary of what the trial set out to do, for readers and Kelp;
        # the aim, never a finding
        "briefSummary": signals.clean(_get(ps, "descriptionModule", "briefSummary")),
        "phases": _get(ps, "designModule", "phases"),
        "enrollmentInfo": enrol or None,
        "hasResults": has_results,
        "lastUpdatePostDate": _get(ps, "statusModule", "lastUpdatePostDateStruct", "date"),
        "resultReferencePmids": result_pmids or None,
    }
    original = {k: v for k, v in original.items() if v is not None}

    rid = nrr.id_make(running_number if running_number is not None else draft_number(nct))
    record = {
        "format_version": "0.1",
        "id": rid,
        "url": nrr.URL_PREFIX + rid,
        "version": 1,
        "status": "active",
        "record_licence": "CC-BY-4.0",
        "summary": summary,
        "claim": claim,
        "tested_on": tested_on,
        "method": method,
        "outcome": outcome,
        # a withdrawn trial never enrolled, but format 0.1 allows stop_reasons only on stopped_early (tried in 0.10: 698 of the
        # fetched trials fell invalid); its sentence says "withdrawn before enrolling anyone", and format 0.2 is asked to fix it
        "failure_type": "stopped_early",
        "stop_reasons": cats,
        "stop_reasons_by": stop_by,
        "counts_against_claim": counts,
        "transferability": {"scope": "unknown", "does_not_apply_when": None},
        "confidence_tier": tier,
        "field": "Medicine",
        "tags": tags,
        "entities": entities,
        "links": links,
        "source": {
            "name": "ClinicalTrials.gov",
            "record_id": nct,
            "url": STUDY_URL + nct,
            "licence": "ClinicalTrials.gov terms and conditions",
            "retrieved": retrieved,
            "changes": (f"Rewritten into this format by the {MAPPER}: claim and summary sentence written by DeepFind around the "
                        f"registry's own title and stop reason, quoted (treatment taken from the {'experimental arms' if picked_by == 'arms' else 'intervention names, controls dropped'}"
                        + ("; the arms under test give the same treatments, one alone and the others with something added, and "
                           "the registry does not say which is new, so the claim names them as \"with or without\"" if split else "")
                        + ("; what every arm got is named as what the treatment was added to" if background else "")
                        + ("; a factorial trial, whose treatments are each tested on their own" if factorial else "")
                        + "); "
                        + (f"stop-reason categories assigned by DeepFind's rules ({RULES}) from the "
                           f"registry's stop-reason text, in place of those {labelled_by} had assigned (see the outcome); that text "
                           if stop_by == RULES else
                           f"stop-reason categories assigned by {labelled_by} from the registry's stop-reason text, which ")
                        + "is kept in original_labels.whyStopped as the registry displays it "
                        "(its markdown and HTML escapes removed); the condition entities are ClinicalTrials.gov's own MeSH "
                        "indexing, kept where a term shares a word with a listed condition or keyword"
                        + (f"; not taken as conditions (left out of the tags): {'; '.join(not_conditions)}" if not_conditions else "")
                        + "."),
            "original_labels": original,
        },
        "origin": "import",
        "depositor": {"kind": "import", "name": "DeepFind"},
        "performed_by": "humans",
        "dates": {"added": added},
    }
    completion = _get(ps, "statusModule", "completionDateStruct") or {}
    if completion.get("type") == "ACTUAL" and completion.get("date"):
        record["dates"]["result"] = completion["date"]
    record["content_hash"] = nrr.content_hash(record)

    errors, _ = nrr.validate(record)
    if errors:
        return None, "invalid: " + errors[0]
    return record, None
