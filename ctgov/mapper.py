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
"""
from __future__ import annotations

import difflib
import re

from . import signals
from .nrr_import import nrr

MAPPER = "DeepFind ClinicalTrials.gov mapper 0.10"
# Mapper 0.7 (Day 7 review): fixed rules on the registry's text may replace the classifier's reading; they are named so.
RULES = "rules:deepfind-ctgov@0.10"
STUDY_URL = "https://clinicaltrials.gov/study/"
PUBMED_URL = "https://pubmed.ncbi.nlm.nih.gov/"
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
    "Another Study": "reasons to do with another study",
    "Regulatory": "regulatory reasons",
    "Study Design": "study design",
    "Interim Analysis": "an interim analysis",
    "Insufficient Data": "insufficient data",
    "Ethical Reason": "ethical reasons",
    "No Context": "a reason given without context",
    "Invalid Reason": "a statement that gives no reason",
}
COUNTS_TAIL = {
    "yes": "",
    "no": ", which does not bear on whether it works",
    "unclear": ", which does not show whether it worked",
}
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
ADD_WORDS = re.compile(r"\b(plus|with|and|followed|then|combined|combination)\b|\+", re.I)
PLACEBO_ARMS = {"PLACEBO_COMPARATOR", "SHAM_COMPARATOR", "NO_INTERVENTION"}
# Mapper 0.7 (Day 7 review): study procedures are never the treatment when something else is named (43 counts-against
# trials named "Laboratory Biomarker Analysis", "Pharmacological Study", "Quality-of-Life Assessment" and the like,
# typed as drugs). When only procedures are named, they are what was tested (a biopsy or imaging trial).
ANCILLARY = re.compile(
    r"^\s*(laboratory |correlative )?biomarkers? (analysis|analyses|studies|study|assessment)\s*$"
    r"|^\s*(pharmacological|pharmacokinetic|pharmacogenomic|pharmacodynamic|pharmacogenetic) (study|studies|analysis|sampling|assessment)\s*$"
    r"|\b(quality[- ]of[- ]life|QoL)\b[^.]*\b(assessment|questionnaire|survey|evaluation)\b|\bquestionnaires?\b|^\s*(\w+ )?survey( administration)?\s*$"
    r"|^\s*(bio)?specimen (collection|banking)\b|\bspecimen collection procedure\b"
    r"|^\s*(research |peripheral |optional )?(blood|tissue|tumou?r|serum|plasma) (draws?|samples?|sampling|collection|biopsy|biopsies)\s*$|^\s*research (tumou?r )?biops(y|ies)\s*$"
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
    r"|injection[- ]site reactions?|anti-?drug antibod\w*", re.I)
PK_MEASURE = re.compile(
    r"pharmacokinetic|\bPK\b|\bC ?max\b|\bT ?max\b|\bAUC|area under the (plasma )?(concentration|curve)|half[- ]life|\bt ?1/2\b"
    r"|plasma (concentration|level)s?|serum (concentration|level)s? of (the )?(study )?drug|(drug|plasma|renal|total body|apparent|systemic) clearance"
    r"|bioavailab\w*|trough concentration|\bC ?min\b", re.I)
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


def _claim(cond_text: str, intv_text: str, primaries: list[str], cats: list[str], counts: str) -> str:
    """Mapper 0.7 (Day 7 review, format answer): a stopped trial's claim follows its stop reason.

    In the 0.6 run 273 trials stopped for lack of efficacy had a claim naming a safety measure (so the record read
    as "failed its adverse-event outcome") and 340 stopped for safety named an efficacy measure they may never
    have measured. Lack of efficacy or futility: the first primary outcome that is about whether it works; without
    one, that it shows a benefit. Safety: that it can be used safely as tested. Any other reason: what the trial
    measured, the first primary outcome about whether it works, else its safety."""
    # a measure the registry ends with a full stop must not end the claim with two (2,417 claims in the full run, mapper 0.3)
    measures = [x.rstrip(".:;, ") for x in primaries]
    efficacy = [m for m in measures if not SAFETY_MEASURE.search(m) and not _is_pk(m)]
    safety_only = bool(measures) and not efficacy and any(SAFETY_MEASURE.search(m) for m in measures)
    # mapper 0.8: what the primary outcomes measure when none is about whether it works
    has_pk = any(_is_pk(m) and not SAFETY_MEASURE.search(m) for m in measures)
    only = ("safety and drug levels in the body" if safety_only and has_pk else "safety" if safety_only
            else "drug levels in the body")
    lead = f"In {cond_text}, {intv_text}"
    safe = "can be used safely as tested in this trial"
    if efficacy:
        works = f"meets this trial's primary outcome: {_listing(efficacy, 1, 200, 'primary outcomes').rstrip('.:;, ')}"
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


def _shown_condition(c: str) -> str:
    """Fix 5: 'Healthy' as a condition reads 'healthy volunteers' in sentences.
    Mapper 0.9: a phase or part tag at its start is left out of the sentence (NCT01898156 "Phase 2 Portion : Small Cell
    Lung Cancer(SCLC)"); the registry's list stays in tested_on."""
    if HEALTHY.fullmatch(c.strip()):
        return "healthy volunteers"
    return re.sub(r"(?i)^\s*(phase|part|cohort|stage)\s*([0-9]+[a-z]?|[A-Z]|[IVX]+)( portion)?\s*:\s*(?=\S)", "", c)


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


def _subject(names: list[str], split, background: list[str], factorial: bool, keep: int, limit: int, more: bool = True) -> str:
    """Mapper 0.10: the treatments as the claim and the sentence name them, with what they were added to, and a factorial
    trial's factors said to be tested each on its own."""
    t = _names_text(names, split, keep, limit, more)
    if background:
        t += " added to " + _listing(background, keep, limit, "treatments", more, quote=True)
    if factorial and len(names) > 1:
        t += " (each tested on its own)"
    return t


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
CODE_NAME = re.compile(r"^[A-Z]{1,6}[- ]?\d[\w-]*$")
INN = re.compile(r"^[A-Za-z][a-z]{4,}(\s[a-z]{3,})?$")
COMPARE_TITLE = re.compile(r"(?i)\b(routes?|schedules?|intermittent|regimens? of|two doses|three doses|dosing (strateg|regimen|schedule)\w*"
                           r"|(high|low|standard)[- ]dose\b[^.]{0,30}\b(versus|vs\.?|compared|or)\b|comparing|comparison)\b")
TITLE_RT = {"SBRT", "SABR", "IMRT", "SRS", "WBRT", "TACE", "HIPEC", "ASCT", "HSCT", "PCI", "IORT", "PRRT"}
CANCER_WORDS = re.compile(r"(?i)cancer|carcinoma|tumou?r|neoplas|malignan|oncolog|lymphoma|leuk(a)?emia|sarcoma|melanoma|myeloma|metasta")
SPLIT_NAME = re.compile(r"\s+(?:and|plus|with|\+)\s+|\s*\+\s*", re.I)
NAME_GENERIC = {"therapy", "treatment", "standard", "current", "stable", "usual", "dose", "doses", "oral", "tablet", "tablets",
                "injection", "infusion", "solution", "capsule", "regimen", "combination", "combined", "based", "care", "drug"}


def _own_ids(ps: dict) -> set[str]:
    """The trial's own names and IDs, upper case: acronym, sponsor ID, secondary IDs, NCT number."""
    idm = _get(ps, "identificationModule") or {}
    ids = [idm.get("nctId"), idm.get("acronym"), (idm.get("orgStudyIdInfo") or {}).get("id")] + [x.get("id") for x in (idm.get("secondaryIdInfos") or [])]
    return {re.sub(r"[^A-Z0-9]", "", x.upper()) for x in ids if x and len(re.sub(r"[^A-Z0-9]", "", x.upper())) >= 4}


def _names_own(ps: dict, text: str) -> str | None:
    """An ID of this trial's own that the text names (NCT03285646 "dosing in R475-PN-1612 was stopped", its sponsor ID)."""
    flat = re.sub(r"[^A-Z0-9 ]", "", (text or "").upper())
    words = set(flat.split()) | {re.sub(r"[^A-Z0-9]", "", w) for w in (text or "").upper().split()}
    for own in _own_ids(ps):
        if own in words:
            return own
    return None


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
                out.append(dict(i, name=" and ".join(new)))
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
        b = _strip_tags(ROLE_PREFIX.sub("", b)).strip()
        if b and b.lower() not in [x.lower() for x in names] and b.lower() not in {signals.clean(i["name"]).lower() for i in out}:
            names.append(b)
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
    sep = re.compile(r"\s(\(|at\b|from\b|as (measured|assessed)|assessed\b|measured\b|using\b|by\b|among\b|in (participants|patients|subjects)\b"
                     r"|over\b|during\b|following\b|after\b|within\b|up to\b|through\b|per\b)|[,;:]\s|\s[-\u2013]\s", re.I)
    depth = 0
    for i, ch in enumerate(m):
        depth += ch in "(["
        depth -= ch in ")]"
        if i >= 15 and depth == 0 and sep.match(m, i):
            head = m[:i].rstrip(".:;, ")
            return head if len(head) <= limit and balanced(head) == head else None
    return None


def _posted_result(study: dict) -> str | None:
    """Mapper 0.10: the first primary outcome's posted values, in the registry's words and numbers (8,851 records said
    results were posted and showed none)."""
    oms = _get(study, "resultsSection", "outcomeMeasuresModule", "outcomeMeasures") or []
    om = next((o for o in oms if o.get("type") == "PRIMARY"), None)
    if not om:
        return None
    groups = {g.get("id"): signals.clean(g.get("title") or "") for g in om.get("groups") or []}
    try:
        meas = om["classes"][0]["categories"][0]["measurements"]
    except (KeyError, IndexError, TypeError):
        return None
    vals = [f"{_short(groups.get(x.get('groupId'), x.get('groupId') or ''), 60)}: {x.get('value')}" for x in meas[:4] if x.get("value") not in (None, "")]
    if not vals:
        return None
    unit = signals.clean(om.get("unitOfMeasure") or "")
    more = f" (and {len(meas) - 4} more groups)" if len(meas) > 4 else ""
    return (f"Posted result for the first primary outcome (\"{_short(signals.clean(om.get('title') or ''), 120)}\""
            + (f", {unit}" if unit else "") + f"): " + "; ".join(vals) + more + ".")


def map_study(study: dict, labels: list[str] | None, *, labelled_by: str, retrieved: str,
              added: str, running_number: int | None = None,
              scores: dict | None = None, name_entry: bool = False) -> tuple[dict | None, str | None]:
    """Return (record, None) or (None, skip_reason). A reason starting "held for review" is a hold.
    scores: the classifier's score for each label (needed for a record to count against its claim)."""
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

    # ----- mapper 0.3: two independent readers before anything counts against its claim -----
    said = signals.success_statement(why) or signals.benefit_statement(why)  # mapper 0.10: NCT03100409
    if said:  # fix 1 (full run): the classifier never gives Success or Endpoint Met
        return None, Reason(HOLD_SUCCESS, said)
    if counts == "yes":
        if status == "WITHDRAWN":
            return None, Reason(HOLD_WITHDRAWN)
        if enrol.get("type") == "ACTUAL" and enrol.get("count") == 0:  # fix 5 (full run)
            return None, Reason(HOLD_NOBODY)
        outside = signals.outside_evidence(why) or _outside_named(ps, why)
        if outside and _names_own(ps, outside):  # mapper 0.10: NCT03285646 "dosing in R475-PN-1612 was stopped", its own ID
            outside = None
        running = None if outside else signals.running_futility(why)
        if outside:
            # Day 7 (format answer 4): evidence from outside a trial never counts against its claim. The trial is
            # recorded as stopped for another study, which is unclear: it bears on the claim but did not test it here.
            rules_note = (f"DeepFind's rules read the stop reason as resting on evidence from outside this trial "
                          f"(\"{outside}\"); {'a model' if labelled_by.startswith('model:') else 'the first reading'} had classed it as "
                          f"{' and '.join(cats)}.")
            cats, stop_by, read_as = ["Another Study"], RULES, OUTSIDE_READ
            counts = nrr.counts_from_stop_reasons(cats)
        elif running:
            # NCT04892680 "operational futility", NCT02547142 "futility with regards to recruitment": not the treatment.
            recruiting = re.search(r"(?i)recruit|enrol|accrual", running)
            rules_note = (f"DeepFind's rules read the futility as being about {'recruiting' if recruiting else 'running'} the trial, "
                          f"not the treatment (\"{running}\"); {'a model' if labelled_by.startswith('model:') else 'the first reading'} had classed it as "
                          f"{' and '.join(cats)}.")
            cats = ["Insufficient Enrolment"] if recruiting else ["Logistics or Resources"]
            stop_by = RULES
            read_as = "futility in recruiting the trial, not the treatment" if recruiting else "futility in running the trial, not the treatment"
            counts = nrr.counts_from_stop_reasons(cats)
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
        if factorial:  # mapper 0.10: NCT00721110 lidocaine and ketamine, each on its own
            return None, Reason(HOLD_FACTORIAL, "; ".join(i["name"] for i in active)[:200])
        if labelled_by.startswith("model:"):  # fix 3 (full run)
            score = _yes_score(cats, scores)
            if score is None or score < YES_MIN_SCORE:
                return None, Reason(HOLD_LOW_SCORE, f"score {score:.2f}" if score is not None else "no score kept")
        if not failure:  # fix 2 (full run)
            return None, Reason(HOLD_NO_FAILURE)
        part = _part_of_trial(ps, active, why)
        if part:  # mapper 0.7: NCT03838848 "Cohort D and E were considered to have no significant clinical benefit"
            return None, Reason(HOLD_PART, part)
    if "Another Study" in cats and stop_by == labelled_by:
        own = _names_own(ps, why)
        others = [m.group(0) for m in signals._OUTSIDE.finditer(why) if not _names_own(ps, m.group(0))]
        named = _outside_named(ps, why)
        if own and not others and not (named and not _names_own(ps, named)):  # mapper 0.10: NCT04052204 "evaluated in study B9991040", its own
            return None, Reason(HOLD_OWN_STUDY, own)
    problem = None if factorial else _design_problem(ps, active, picked_by)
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
    primaries = [signals.clean(o["measure"]).strip() for o in (_get(ps, "outcomesModule", "primaryOutcomes") or [])
                 if o.get("measure")]
    shown_conds = []
    for c in conditions:
        if _shown_condition(c) not in shown_conds:
            shown_conds.append(_shown_condition(c))
    cond_text = _listing(shown_conds, 2, 120, "conditions", quote=True)
    design = _get(ps, "designModule", "designInfo") or {}
    purpose = design.get("primaryPurpose") or ""
    if purpose in ("SUPPORTIVE_CARE", "PREVENTION") and cond_text != "healthy volunteers":
        cond_text = "people with " + cond_text  # mapper 0.10: a drug for a therapy's side effects is not tried on the cancer
    keep = 3 if len(_subject(names, split, background, factorial, 3, 100)) <= 140 else 2
    intv_text = _subject(names, split, background, factorial, keep, 100)
    claim = _claim(cond_text, intv_text, primaries, cats, counts)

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
    outcome = {"description": (
        f"Overall status in the registry: {status}. Reason given in the registry: \"{why}\". "
        f"Results posted on ClinicalTrials.gov: {'yes' if has_results else 'no'}."
        + (f" {_posted_result(study)}" if has_results and _posted_result(study) else "")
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
    reason_variants = [read_as] if read_as else [" and ".join(REASON_PHRASE[c] for c in said_cats)]
    if len(said_cats) > 1 and not read_as:  # the full list stays in stop_reasons
        reason_variants.append(f"{REASON_PHRASE[said_cats[0]]} and {len(said_cats) - 1} other "
                               f"reason{'s' if len(said_cats) > 2 else ''}")
    # name_entry: the registry's own number in the sentence, for trials whose sentence would otherwise be another's
    # (mapper 0.5: 124 records in the 0.3 run shared their sentence, e.g. two taranabant trials of 1,000 stopped for futility).
    how_sure = f"registry entry {nct}" if name_entry else "registry entry"
    # Mapper 0.7 (Day 7 review): the sentence says whose reading the reason is, in the sentence itself. A model misread
    # 3 of 25 sampled "does not count" reasons (NCT00550849 "Enrollment discontinued after second cohort completed"
    # read as too few participants enrolling), and the sentence had stated its reading as fact.
    # Mapper 0.10 (Web's question on NCT00366301; baseline reader audit, 1 Dec 2026): the sentence says what the trial measured
    # ("A phase 4 trial of metformin in Type 2 Diabetes ... was terminated for what a model reads as lack of efficacy" read as
    # "metformin does not work in diabetes"; it measured C-reactive protein), and whose reading the reason is in plain words.
    if stop_by.startswith("model:"):
        clause = "; an automatic classifier read its stop reason as "
    elif stop_by.startswith("rules:"):
        clause = "; DeepFind's fixed rules read its stop reason as "
    else:
        clause = " for "
    tail = COUNTS_TAIL[counts]
    if read_as == OUTSIDE_READ:
        tail = ", a finding of that study, not of this one"
    measures = [x.rstrip(".:;, ") for x in primaries]
    efficacy = [m for m in measures if not SAFETY_MEASURE.search(m) and not _is_pk(m)]
    if efficacy and sum(bool(SAFETY_MEASURE.search(m)) for m in measures) > len(measures) / 2:
        mtext = "mainly safety"  # mapper 0.10: NCT00983437, ten of its eleven primary outcomes measure safety
    elif efficacy:
        mtext = efficacy[0]
    elif measures and all(SAFETY_MEASURE.search(m) for m in measures):
        mtext = "only safety"
    elif measures:
        mtext = measures[0]
    else:
        mtext = None
    m_full = _measure_head(mtext, 110) if mtext else None
    m_head = _measure_head(mtext, 70) if mtext else None
    m_short = _measure_head(mtext, 50) if mtext else None
    enrolled = f" ({tested_on['sample_size']:,} enrolled)" if status == "TERMINATED" and "sample_size" in tested_on else ""
    kind = {"SUPPORTIVE_CARE": "supportive-care trial", "PREVENTION": "prevention trial", "DIAGNOSTIC": "diagnostic trial",
            "SCREENING": "screening trial"}.get(purpose, "trial")
    summary = None
    # what a reader can do without goes first: the enrolment count, a second name, the measure's qualifiers; the measure last
    steps = [(r, k, lim, e, mm, more) for r in reason_variants
             for k, lim, e, mm, more in ((2, 60, True, m_full, True), (2, 60, False, m_full, True), (1, 60, False, m_full, True),
                                         (1, 60, False, m_head, True), (1, 40, False, m_head, True), (1, 25, False, m_head, True),
                                         (1, 25, False, m_head, False), (1, 25, False, m_short, False), (1, 18, False, m_short, False),
                                         (1, 40, False, None, True), (1, 25, False, None, False),
                                         (1, 18, False, None, False))]
    for reasons_text, keep, limit, with_enrolled, mm, more in steps:
        lead = f"{phase} {kind}" if phase else kind
        article = "An" if lead[0] in "aeiou" else "A"  # fix 11 (full run): "An early phase 1 trial"
        measuring = f", measuring {mm}," if mm else ""
        s_ = (f"{article} {lead} of {_subject(names, split, background, factorial, keep, limit, more)} in "
              f"{_listing(shown_conds, keep, limit, 'conditions', more, quote=True)}{enrolled if with_enrolled else ''}{measuring} was "
              f"{status_phrase}{clause}{reasons_text}{tail} ({how_sure}).")
        if len(s_) <= SUMMARY_MAX:
            summary = s_
            break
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
            "changes": (f"Rewritten into this format by the {MAPPER}: claim and summary sentence written by DeepFind "
                        f"from the registry fields (treatment taken from the {'experimental arms' if picked_by == 'arms' else 'intervention names, controls dropped'}"
                        + ("; the arms under test give the same treatments, one alone and the others with something added, and "
                           "the registry does not say which is new, so the claim names them as \"with or without\"" if split else "")
                        + ("; what every arm got is named as what the treatment was added to" if background else "")
                        + ("; a factorial trial, whose treatments are each tested on their own" if factorial else "")
                        + "); "
                        + (f"stop-reason categories assigned by DeepFind's fixed rules ({RULES}) from the "
                           f"registry's stop-reason text, in place of those {labelled_by} had assigned (see the outcome); that text "
                           if stop_by == RULES else
                           f"stop-reason categories assigned by {labelled_by} from the registry's stop-reason text, which ")
                        + f"is kept in original_labels.whyStopped as the registry displays it "
                        f"(its markdown and HTML escapes removed); the condition entities are ClinicalTrials.gov's own MeSH "
                        f"indexing, kept where a term shares a word with a listed condition or keyword"
                        + (f"; left out of the claim as not conditions: {'; '.join(not_conditions)}" if not_conditions else "")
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
