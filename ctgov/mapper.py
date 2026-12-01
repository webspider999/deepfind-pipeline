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

import re

from . import signals
from .nrr_import import nrr

MAPPER = "DeepFind ClinicalTrials.gov mapper 0.6"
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
    "Another Study": "another study",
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
PLACEBO = re.compile(r"\b(placebo|sham|vehicle)\b", re.I)
# Fix 1: arms that are not the treatment under test.
COMPARATOR_ARMS = {"PLACEBO_COMPARATOR", "SHAM_COMPARATOR", "ACTIVE_COMPARATOR", "NO_INTERVENTION"}
# Names that are controls, not the treatment: never named as the treatment (fix 1b), and the only
# filter when the registry gives no usable arms (fix 1).
CONTROL_NAME = re.compile(
    r"\b(placebo|sham|vehicle)\b|standard of care|usual care|standard care|no intervention|no treatment"
    # Mapper 0.5: about 130 claims in the 0.3 run named a control as the treatment ("In Asthma, X and Control meets …"):
    # names that are only a control group, nothing given, waiting or observing, or care as usual.
    r"|^\s*(none|nothing)\b|^\s*controls?\b|\bwait[- ]?list|\bwaiting list|\bwatchful waiting|^\s*observation\b"
    r"|^\s*(best )?supportive care( \(bsc\))?\s*$|^\s*(standard|conventional|routine|usual) (therapy|treatment|care|chemotherapy)( only)?\s*$"
    r"|^\s*no (drug|medication|therapy|study drug|additional treatment|active treatment)\s*$", re.I)
# Fix 4: categories that say nothing about why the study stopped.
EMPTY_REASONS = {"Invalid Reason", "No Context"}
# Fix 3: a withdrawn trial never enrolled anyone, so it cannot count against the claim.
HOLD = "held for review"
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
# Fix 3 (full run): below this score the classifier's Negative or Safety is not trusted. In the full run,
# 429 of 3,349 "counts against" records rested on 0.5 to 0.7, where the misreads clustered.
YES_MIN_SCORE = 0.7
YES_CATEGORIES = {"Negative", "Safety and Side Effects"}
# Fix 8 (full run): entries in the registry's conditions field that are really arms, controls or design words.
NOT_A_CONDITION = re.compile(
    r"\b(placebo|sham)\b|^(double|single|triple|quadruple)[- ]blind\b|\b(double|single)[- ]blind (design|study|trial)\b"
    r"|^(randomi[sz]ed|controlled|crossover|open[- ]label|parallel)( (design|study|trial|controlled))?$|-controlled$"
    r"|\b\d+(\.\d+)?\s?(mg|mcg|µg|ug|ml|iu|mg/kg|mg/m2)\b",  # a dose is a product, not a condition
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


def _listing(items: list[str], keep: int, limit: int, noun: str, more: bool = True) -> str:
    """noun is the plural; fix 6: one left over reads '(and 1 more intervention)'.
    more=False leaves out the '(and N more …)' count (the full list stays in the record)."""
    # Each name as a sentence can carry it: a bracket the registry leaves open is closed ("Densiron [(F6H8)") and a
    # trailing comma or colon is dropped ("eicosapentaenoic acid (EPA), in …"); the registry's own lists stay as they are.
    # mapper 0.6: a full stop that ends a name ends nothing in the sentence ("Hematopoietic stem cell transplantation. meets",
    # about 250 sentences in the 0.5 run); an ellipsis from a cut stays
    shown = [balanced(_short(x, limit).rstrip(",;:. ")) for x in items[:keep]]
    text = " and ".join(shown) if len(shown) <= 2 else ", ".join(shown[:-1]) + " and " + shown[-1]
    rest = len(items) - len(shown)
    if not rest or not more:
        return text
    return text + f" (and {rest} more {noun if rest > 1 else noun[:-1]})"


def _shown_condition(c: str) -> str:
    """Fix 5: 'Healthy' as a condition reads 'healthy volunteers' in sentences."""
    return "healthy volunteers" if HEALTHY.fullmatch(c.strip()) else c


def draft_number(nct: str) -> int:
    """Fix 7: the draft ID comes from the NCT number, so the same trial keeps the same draft ID in every run."""
    return nrr.DRAFT_FROM + int(nct[3:])


def treatments(ps: dict) -> tuple[list[dict], str]:
    """Fix 1: the interventions under test, using the registry's arm types.

    Returns (interventions, how): 'arms' when picked from experimental arms, 'names' when the registry
    gives no usable arms and controls are dropped by name."""
    aim = ps.get("armsInterventionsModule") or {}
    interventions = [i for i in (aim.get("interventions") or []) if i.get("name") and not PLACEBO.search(i["name"])]
    arm_type = {a.get("label"): a.get("type") for a in (aim.get("armGroups") or []) if a.get("label")}
    if arm_type and any(i.get("armGroupLabels") for i in interventions):
        def types(i):
            return {arm_type.get(l) for l in (i.get("armGroupLabels") or []) if l in arm_type}
        # Fix 1b: a control-sounding name is never the treatment, even when the registry files it under an
        # experimental arm (NCT04093557 lists "Typical Standard of Care" as experimental).
        in_test = [i for i in interventions if types(i) - COMPARATOR_ARMS - {None} and not CONTROL_NAME.search(i["name"])]
        only_test = [i for i in in_test if not (types(i) & COMPARATOR_ARMS)]
        if only_test:
            return only_test, "arms"
        if in_test:
            return in_test, "arms"
    return [i for i in interventions if not CONTROL_NAME.search(i["name"])], "names"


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

    # ----- mapper 0.3: two independent readers before anything counts against its claim -----
    said = signals.success_statement(why)
    if said:  # fix 1 (full run): the classifier never gives Success or Endpoint Met
        return None, Reason(HOLD_SUCCESS, said)
    if counts == "yes":
        if status == "WITHDRAWN":
            return None, Reason(HOLD_WITHDRAWN)
        if enrol.get("type") == "ACTUAL" and enrol.get("count") == 0:  # fix 5 (full run)
            return None, Reason(HOLD_NOBODY)
        outside = signals.outside_evidence(why)
        if outside:  # fix 4 (full run), until the Day 7 review decides
            return None, Reason(HOLD_OUTSIDE, outside)
        in_control = signals.control_arm(why) or _named_control_group(ps, why)
        if in_control:  # fix 2 (full run): NCT04402580 "high rate of relapse in the active comparator arm"
            return None, Reason(HOLD_CONTROL_ARM, in_control)
        failure = signals.failure_statement(why)
        denied = signals.harm_denied(why)
        if denied and YES_CATEGORIES & set(cats) == {"Safety and Side Effects"}:
            # NCT00577356 "Safety reasons, though no safety issues arose."; NCT06162351 "No signal of significant toxicity"
            return None, Reason(HOLD_HARM_DENIED, denied)
        few = signals.too_few(why, failure)
        if few:
            return None, Reason(HOLD_TOO_FEW, few)
        if labelled_by.startswith("model:"):  # fix 3 (full run)
            score = _yes_score(cats, scores)
            if score is None or score < YES_MIN_SCORE:
                return None, Reason(HOLD_LOW_SCORE, f"score {score:.2f}" if score is not None else "no score kept")
        if not failure:  # fix 2 (full run)
            return None, Reason(HOLD_NO_FAILURE)

    # ----- what was tested and on what -----
    names = []
    for i in active:
        n = signals.clean(i["name"]).strip()
        if n not in names:
            names.append(n)
    primaries = [signals.clean(o["measure"]).strip() for o in (_get(ps, "outcomesModule", "primaryOutcomes") or [])
                 if o.get("measure")]
    shown_conds = []
    for c in conditions:
        if _shown_condition(c) not in shown_conds:
            shown_conds.append(_shown_condition(c))
    cond_text = _listing(shown_conds, 2, 120, "conditions")
    intv_text = _listing(names, 2, 100, "interventions")
    if primaries:
        # a measure the registry ends with a full stop must not end the claim with two (2,417 claims in the full run, mapper 0.3)
        claim = f"In {cond_text}, {intv_text} meets this trial's primary outcome: {_listing([x.rstrip('.:;, ') for x in primaries], 1, 200, 'primary outcomes').rstrip('.:;, ')}."
    else:
        claim = f"In {cond_text}, {intv_text} meets this trial's primary outcome."

    tested_on = {"description": "Conditions listed in the registry: " + "; ".join(conditions + not_conditions)}
    if enrol.get("type") == "ACTUAL" and isinstance(enrol.get("count"), int):
        tested_on["sample_size"] = enrol["count"]
        tested_on["sample_unit"] = "participants enrolled"
    elif isinstance(enrol.get("count"), int):
        tested_on["description"] += f" (planned enrolment {enrol['count']:,}, an estimate; not the number actually enrolled)"

    design = _get(ps, "designModule", "designInfo") or {}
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
        f"Results posted on ClinicalTrials.gov: {'yes' if has_results else 'no'}.")}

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
    reason_variants = [" and ".join(REASON_PHRASE[c] for c in said_cats)]
    if len(said_cats) > 1:  # the full list stays in stop_reasons
        reason_variants.append(f"{REASON_PHRASE[said_cats[0]]} and {len(said_cats) - 1} other "
                               f"reason{'s' if len(said_cats) > 2 else ''}")
    # name_entry: the registry's own number in the sentence, for trials whose sentence would otherwise be another's
    # (mapper 0.5: 124 records in the 0.3 run shared their sentence, e.g. two taranabant trials of 1,000 stopped for futility).
    how_sure = (f"registry entry {nct}" if name_entry else "registry entry") + "; stop reason classed by " + \
        ("a model" if labelled_by.startswith("model:") else "a person")
    enrolled = f" ({tested_on['sample_size']:,} enrolled)" if status == "TERMINATED" and "sample_size" in tested_on else ""
    summary = None
    steps = [(r, k, lim, e, ph, more) for r in reason_variants
             for k, lim, e, ph, more in ((2, 60, True, True, True), (1, 60, True, True, True), (1, 40, True, True, True),
                                         (1, 40, False, True, True), (1, 25, False, True, True),
                                         (1, 25, False, False, False), (1, 18, False, False, False))]
    for reasons_text, keep, limit, with_enrolled, with_phase, more in steps:
        lead = f"{phase} trial" if (phase and with_phase) else "trial"
        article = "An" if lead[0] in "aeiou" else "A"  # fix 11 (full run): "An early phase 1 trial"
        s = (f"{article} {lead} of {_listing(names, keep, limit, 'interventions', more)} in "
             f"{_listing(shown_conds, keep, limit, 'conditions', more)}{enrolled if with_enrolled else ''} was "
             f"{status_phrase} for {reasons_text}{COUNTS_TAIL[counts]} ({how_sure}).")
        if len(s) <= SUMMARY_MAX:
            summary = s
            break
    if summary is None:
        return None, "summary sentence would not fit 300 characters"

    # ----- subject -----
    tags = []
    for t in conditions + names:
        if t not in tags and len(tags) < 10:
            tags.append(t)
    entities = []
    for m in _get(study, "derivedSection", "conditionBrowseModule", "meshes") or []:
        if m.get("term"):
            entities.append({"type": "condition", "name": m["term"], "id": f"MeSH:{m['id']}" if m.get("id") else None})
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
        "failure_type": "stopped_early",
        "stop_reasons": cats,
        "stop_reasons_by": labelled_by,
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
                        f"from the registry fields (treatment taken from the {'experimental arms' if picked_by == 'arms' else 'intervention names, controls dropped'}); "
                        f"stop-reason categories assigned by {labelled_by} from the "
                        f"registry's stop-reason text, which is kept in original_labels.whyStopped as the registry displays it "
                        f"(its markdown and HTML escapes removed)"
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
