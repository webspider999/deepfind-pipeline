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
    return m.group(1) if m else None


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


def text_keys(w):
    t = norm_text(w)
    if len(t) < 12 or GENERIC.match(t):
        return []
    return [t] + ([t[:32]] if len(t) >= 32 else [])     # a typo or a shortened copy of one programme's text still matches


class Ctx:
    def __init__(self, studies):
        self.studies = studies
        self.by_text = collections.defaultdict(set)
        for nct, s in studies.items():
            for k in text_keys(s["protocolSection"].get("statusModule", {}).get("whyStopped") or ""):
                self.by_text[k].add(nct)


OUTSIDE = re.compile(r"(?i)\b(program(?:me)?s?\b|development (?:of|program|plan)|(?:other|another|separate|parallel|sister|parent|"
                     r"related|companion) (?:stud|trial)|(?:sponsor|company|corporate|business)(?:'s)? decision|all (?:ongoing |other )?"
                     r"(?:stud|trial)|across (?:the )?(?:stud|trial))")


@cls("stop_may_rest_on_another_trial", "L-ctgov-62", "flagged",
     "Counts against its claim on a stop that may rest on another trial of the same drug or the programme's decision "
     "(the same stop reason on other trials of that drug, or a stop naming the programme). The format says evidence "
     "from outside a trial never counts against its claim, so such a record should be unclear.", answer="unclear")
def c_programme(r, ctx):
    if r["counts_against_claim"] != "yes":
        return False
    if OUTSIDE.search(why(r)):
        return True
    nct = r["source"]["record_id"]
    mine = names(ctx.studies.get(nct))
    others = set().union(*[ctx.by_text.get(k, set()) for k in text_keys(why(r))]) - {nct}
    return any(mine & names(ctx.studies.get(o)) for o in others)


@cls("efficacy_claim_on_a_safety_only_trial", "L-ctgov-63", "exact",
     "Counts an efficacy stop against a trial whose primary outcomes measure only safety or drug levels, so the trial "
     "itself could not show whether the drug works; the record should be unclear.", answer="unclear")
def c_safety_only(r, ctx):
    return r["counts_against_claim"] == "yes" and bool(
        re.search(r"primary outcomes measure only (?:safety|drug levels|safety and drug levels)", r["claim"]))


@cls("posted_result_for_another_outcome", "L-ctgov-65", "flagged",
     "Shows a posted result for a different outcome than the one its claim names (for a safety claim, an efficacy "
     "result), which a reader may take as the result for the claim.")
def c_other_outcome(r, ctx):
    o = r["outcome"]["description"]
    m = re.search(r'Posted result for the first primary outcome \("([^"]*)"', o)
    if not m:
        return False
    posted = m.group(1).strip().rstrip(".").lower()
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
    return bool((r["source"].get("original_labels") or {}).get("hasResults")) and "Posted result" not in r["outcome"]["description"]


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
     "The claim says a treatment 'meets' a primary outcome that measures harm or safety (\"Incidence of Grade 3-4 "
     "Esophagitis\"), or the trial measured mainly safety; a stop then says nothing about whether the treatment works.")
def c_harm_measure(r, ctx):
    c, s = r["claim"], r["summary"]
    if r.get("counts_against_claim") != "yes" or " meets this trial" not in c:
        return False
    m = re.search(r"primary outcome: (.+?)(?: \(and \d+ more primary outcomes?\))?\.?$", c)
    return bool(m and HARM_MEASURE.search(m.group(1))) or ", measuring mainly safety," in s or \
        ", measuring only safety," in s


@cls("operation_named_in_a_safety_claim", "L-ctgov-45", "flagged",
     "The safety claim names an operation or radiation as one of the treatments tested (\"gemcitabine, cisplatin and "
     "therapeutic conventional surgery can be used safely\"), so a stop for the drugs' toxicity reads as the operation's.")
def c_operation(r, ctx):
    c = r["claim"]
    if r.get("counts_against_claim") != "yes" or " can be used safely" not in c:
        return False
    front = c.split(" can be used safely")[0].split('", ', 1)[-1].lower()
    return any(e.get("type") == "method" and OPERATION.search(e.get("name") or "") and (e.get("name") or "").lower() in front
               for e in r.get("entities", []))


@cls("combination_read_as_separate_arms", "L-ctgov-45", "flagged",
     "The record says the treatments were given in arms of their own, but the registry describes them given together "
     "(lopinavir/ritonavir with atazanavir, NCT00420355): what was tested is the combination.")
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
    return " meets this trial" in c and bool(re.search(r" and |, ", fs.split(" added to ")[0]
                                                       .replace("(each in arms of its own)", "")))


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
    return bool(m) and len(po) > 1 and not m.startswith(("only", "mainly")) and "more primary outcome" not in r["summary"]


NAMED = {  # findings read by a person or a blind read that no scan above covers, with where they were found
    "stop_of_one_cohort_read_as_the_trial": ("L-ctgov-44", ["DF000000010477"],
                                            "Its stop covered one cohort or part of the trial, and the record reads it as the "
                                            "whole trial's."),
    "two_records_share_a_claim": ("L-ctgov-61", ["DF000000000777", "DF000000002329"],
                                  "Two records state the same claim word for word, so a reader cannot tell them apart by it."),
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
    a = ap.parse_args()
    issued = []
    for root, _, files in os.walk(os.path.join(a.store, "records")):
        for f in files:
            if f.endswith(".json"):
                issued.append(json.load(open(os.path.join(root, f), encoding="utf-8")))
    issued.sort(key=lambda r: r["id"])
    ctx = Ctx(load_run(a.run))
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
            out[key]["answer_by_the_format"] = c["answer"]
    for key, (lesson, ids, says) in NAMED.items():
        out[key] = {"lesson": lesson, "found_by": "read by a person or a blind read", "says": says, "ids": ids}
    allids = sorted({i for v in out.values() for i in v["ids"]})
    doc = {
        "about": "Issued DeepFind records with a known problem, by class: what a reader may get wrong (says), how it was "
                 "found, and, where the class makes the record's answer wrong, the answer the format's own rule gives "
                 "(answer_by_the_format). lesson is an ID in DeepFind's internal lesson banks; says is complete without "
                 "it. Every listed record gets version 2 once serving earlier versions is built; until then read a listed "
                 "record with its problem in mind. A record not listed has no known problem, which is not proof it has "
                 "none.",
        "made_by": "deepfind-pipeline review/known_problems.py",
        "records_with_a_known_problem": len(allids),
        "issued": len(issued),
        "classes": out,
    }
    json.dump(doc, open(a.out, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    open(a.out, "a").write("\n")
    for k, v in out.items():
        print(f"{len(v['ids']):4} {k}")
    print(f"{len(allids)} of {len(issued)} issued records have at least one known problem")


if __name__ == "__main__":
    main()
