"""Scans every record of a decrypted run for text a reader or a model would trip on. Each scan was added after a
real finding (the pipeline CHANGELOG names it); a scan that finds nothing stays, so the problem cannot come back unseen.

  python -I review/scans.py <records.jsonl.gz> [more ...]

What the scans look for (DeepFind's own text only; a source's own words are kept as written, format rule 5):
  shared_sentence    two records with one summary (mapper 0.5)
  open_bracket       a bracket DeepFind's text leaves open (mapper 0.5, FORRT 0.3)
  double_stop        ".." outside a quoted source text (mapper 0.4)
  quoted_double_stop a quote ending in its own stop followed by another, in what happened (mapper 0.13.3)
  part_tag           a treatment named with a registry part, group or arm tag (mapper 0.9.2, 0.9.3)
  cut_headline       a summary that stops mid-phrase on an ellipsis (design check of v153, item 3)
  backticks          code marks shown as typed (design check of v153, item 5)
  internal_words     words only DeepFind's internals explain, in a summary (reader audit, 1 Dec 2026)
  measure_missing    a ClinicalTrials.gov summary that bears on its claim (counts against it, or unclear) and does not say what
                     the trial measured (reader audit, 1 Dec 2026; from mapper 0.11 only these sentences carry the measure)
  reason_cut_early   a quoted stop reason cut before the words its reading rests on (mapper 0.11 move review, 3 Dec 2026:
                     "Independent Data Monitoring Committee recommendation to…", NCT03174522)
  trailing_tag       an arm, group or cohort tag at the end of a treatment name, "(Arm A)" (loop run 1: the part_tag scan
                     looked only at the start of names, L-check-1)
  numbers_as_words   a quote "in their words" that holds no words, only a statistic (reader audit, 1 Dec 2026)
  false_tail         ", not on this trial's" or ", not showing whether it worked" after a stop reason: false where the other
                     study tested the same treatment (checker test, 3 Dec 2026, L-ctgov-44; mapper 0.12 writes neither)
  result_cut         a quoted stop reason cut before what a study found ("did not meet the…" primary endpoint; NCT05439941,
                     NCT01251354, L-ctgov-44)
  measure_cut_silent the measure in a first line cut without an ellipsis, so it reads as the whole measure (blind audit of
                     the gate's passes, 3 Dec 2026: NCT00120289 AIM-HIGH "measuring Composite End Point of CHD Death," for a
                     five-part composite; from the full read of the issuable records the same day, also a cut at a
                     qualifier: NCT00890097, NCT00900549, "Determine the efficacy of SU011248 alone")
  title_altered      a quoted title that is not the registry's own words ("Sorafenib (BAY)…" for "(BAY 43-9006)", NCT00300885)
  procedure_as_base  a measurement procedure named as what a treatment was added to ("Caffeine added to Radiopaque marker",
                     NCT02510911)
  reason_dangling    a quoted stop reason cut mid-phrase: right after a word that invites the reader to finish it
                     ("excessive toxicity and low…" for "low compliance to the protocol scheme", NCT00905398) or a word that
                     needs the next ("adverse event rate in the…" for "in the treatment group", NCT00991887; "did not
                     show…", NCT01032915); blind audits, 3 Dec 2026
  reason_cut_front   a quoted stop reason cut at its front, dropping reason words the kept part lacks ("…monitoring of death
                     from the 46th patient onwards" without "Definitive discontinuation according to safety", NCT03030131)
  no_treatment       a ClinicalTrials.gov first line that names none of the claim's treatments ("Geographic Atrophy Treatment
                     Evaluation" for AL-8309B, NCT00890097; "ASSERT" for ICA-17043, NCT00102791; NCT00082212 cetuximab)
  harm_unread        a stop reason that states harm the record's reading leaves out: counted against its claim, read only as
                     lack of efficacy ("Retinal detachment observed in 2 cases", NCT00550498)
  harm_side_unstated a stop counted as harm whose reason names an imbalance or difference in deaths or events and not which
                     group had more: read the posted results first (galantamine, NCT00679627, L-writer-1)
  no_condition       a ClinicalTrials.gov first line that names none of the trial's conditions (a cut or brand-only title:
                     "Propaten…" NCT01601873, natalizumab "…With Secondary…" NCT01416181; blind audit, 3 Dec 2026)
  groups_hidden      a posted result that shows some groups and says "(and N more groups)": the hidden ones can carry the
                     signal (LY3006072 NCT01640249: 6 of 6 on 40 mg had side effects, against 0 of 9 on placebo, hidden)
  groups_overlap     posted groups whose sizes add up to more than were enrolled: dose periods or overlapping sets shown as
                     separate arms (domagrozumab NCT02310763, 80 + 78 + 76 shown for 121 enrolled)

  From the fifth blind read and the lesson audit, 5 Dec 2026 (claude/loop/lesson-audit.md; every cut shows itself and
  every cut is a finding, L-ctgov-64):
  quote_cut          a quoted stop reason cut ("…") on a record that bears on its claim
  quote_not_verbatim a quoted stop reason that is not the registry's own words ("(See Detailed)…", L-ctgov-59)
  sentence_dropped   a cut stop reason that drops its last sentence ("… Slow accrual.", L-ctgov-60)
  qualifier_dropped  a stop reason cut at its front past "interim analysis" or a monitoring committee (L-ctgov-58)
  measure_cut        a measure cut with "…"
  title_cut          a quoted title cut with "…"
  efficacy_on_safety_only  a trial whose primary outcomes measure only safety, counted against an efficacy claim (L-ctgov-63)
  result_other_outcome     a posted result shown for another outcome than the claim names (L-ctgov-65)
  results_not_shown  results the registry holds that the record does not show (L-ctgov-19)
  treatments_hidden  treatments behind "(and N more interventions)" (L-ctgov-20)
  phase_missing      a phase the registry names, left out of the first line (L-ctgov-61)
  plural_meets       two treatments with a singular verb, "X and Y meets" (L-ctgov-61)
  entry_tail         "(registry entry NCT…)" written into the sentence (L-ctgov-61)
  With --studies (the run's registry entries) also:
  stop_on_another_trial  a stop that may rest on another trial of the same drug: TAK-559, XL999 (L-ctgov-62)
  head_to_head       treatments compared with each other, read as a test against nothing (L-ctgov-7)
  measure_cut_unmarked   a measure that is not the registry's whole measure, with no "…" (L-ctgov-46)
  combination_split  "(each in arms of its own)" for treatments the registry says were given together (NCT00420355)
  From the fix round the same day, the escape classes of L-ctgov-45 that had no scan of their own:
  harm_measure_met   a treatment said to "meet" a harm or safety measure ("Grade 3-4 Esophagitis", NCT00526890)
  operation_in_safety  an operation or radiation named among the treatments in a safety claim (NCT01611662)
  measure_one_of_several  (with --studies) one of several primary outcomes named as what the trial measured, unmarked
                     (sixth blind read: XL999 "measuring Response rate" beside "Safety and tolerability", NCT00304590)

  Every scan blocks first IDs: review/issuable.py and review/issue.py run them all again, with the registry entries, and
  refuse any draft a scan finds unless review/issue-allow.json records Web's agreement that the scan is a known limit.
  review/gold_scans.py checks that every open gold item's own class scan still finds its record.

  python -I review/scans.py <records.jsonl.gz> [--studies studies.jsonl.gz] [--zero <scan,...>] [--baseline <file>]
      the run's gate (Web, 3 Dec 2026: no issue any check has caught may ship again). --zero: exits 1 if a named scan
      finds anything. --baseline: exits 1 if any scan counts more than the last accepted run (review/scan-baseline-*.json;
      a rise is a new instance of a found class). --write-baseline <file> writes this run's counts. `--remap remap.json`
      in place of the records reads a re-map. Prints counts and IDs only, never record text.
"""
import collections
import gzip
import json
import re
import sys

TRAIL = re.compile(r"(?i)([\(\[]\s*(arm|group|cohort|part|stage|level)\s*[A-Z0-9]{1,3}[a-z]?(\s*(and|&|,|/)\s*[A-Z0-9]{1,3}[a-z]?)*\s*[\)\]]"
                   r"|\s[-\u2013]\s*(arm|group|cohort|part)\s*[A-Z0-9]{1,3})(?=\s*(?: and | or | with | added to |,|\(and \d| meets| can be| shows|$))")
TAG = re.compile(r"(?<![\w-])(part|phase|cohort|group|arm|stage|period)\s*([0-9]+[a-z]?|[A-Z]|[IVX]+b?)(?![\w])", re.I)
REASON_WORDS = re.compile(r"futil\w*|efficac\w*|benefit\w*|safety|toxic\w*|harm\w*|adverse|did not (?:meet|achieve|show|demonstrate)|fail\w*|unlikely|"
                          r"inferior\w*|not (?:meet|met|achieve)\w*|lack of \w+|tolera\w*|death\w*")
RESULT = re.compile(r"(?i)\b(?:end ?-?points?|objectives?|outcomes?|goals?)\s+(?:was|were|will|would|could)\s+not\s+(?:be\s+)?"
                    r"(?:met|reached|achieved)|\b(?:did|does|will|would) not (?:meet|reach|achieve) (?:the |its |their )?"
                    r"(?:co-?primary |primary |main )?(?:efficacy )?(?:end ?-?points?|objectives?)|"
                    r"\bdid not meet the (?:study |trial |pre-?specified )?criteria|\bdid not show (?:any )?(?:significant|a |an )")
DANGLING = re.compile(r"(?i)\b(low|lower|high|higher|poor|no|not|insufficient|lack|lack of|limited|than|slow|without|less|"
                      r"more|unexpected|unacceptable|the|a|an|of|in|to|for|with|and|or|by|on|at|from|as|that|was|were|is|"
                      r"are|be|been|due|show|shows|showed)\u2026$")
HARM = re.compile(r"(?i)\b(adverse|toxicit\w*|death\w*|died|fatal\w*|detachment|side effects?|serious|hepatotox\w*|bleeding|"
                  r"harm\w*|safety (?:signal|concern|issue)s?|tolerab\w*|intoleran\w*|poorly tolerated)\b")
HARM_DENIED = re.compile(r"(?i)\bno (?:serious |significant )?(?:safety|adverse|toxicit)|not (?:due to|related to|because of|based on) "
                         r"(?:safety|toxicit)|without (?:safety|toxicit)")
# 23 Dec 2026 (L-writer-1): "a pre-specified imbalance of deaths between treatment groups" (NCT00679627) does not say which
# group had more; its posted results show 33 deaths on galantamine and 56 on placebo.
HARM_NO_SIDE = re.compile(r"(?i)\b(?:imbalance|differences?|disparit\w+)\b[^.;]{0,60}\b(?:deaths?|mortality|adverse|safety|events?|bleed\w*|"
                          r"toxicit\w*)\b|\b(?:deaths?|mortality|adverse events?|bleed\w*)\b[^.;]{0,30}\b(?:imbalance|differences?|disparit\w+)\b")
HARM_SIDE = re.compile(r"(?i)\b(?:in|on|with|for|against|favou?r\w*|receiving|among)\s+(?:the |those |patients |subjects )*(?:\w+[- ]){0,3}"
                       r"(?:active|treat(?:ed|ment)|drug|intervention|experimental|placebo|control|comparator|\w+)[- ]"
                       r"(?:arm|group|treated|patients|subjects)\b|\bin favou?r of\b|\b(?:higher|more|greater|increased?|excess)\b")
NOT_TREATMENT = {"placebo", "drug", "device", "procedure", "other", "biological", "treatment", "therapy", "standard", "care",
                 "dose", "high", "oral", "tablet", "tablets", "injection", "intravenous", "capsule", "capsules", "group", "behavioral",
                 "radiation"}
NOT_CONDITION = {"healthy", "healthy volunteers", "healthy volunteer"}
PROCEDURE = re.compile(r"(?i)marker|x-?ray|imaging|\bscan\b|assessment|questionnaire|biopsy|sampling|blood draw|monitoring|"
                       r"measurement|screening test|amniocentesis")
INTERNAL = re.compile(r"\bwhat a model reads as\b|\bwhat DeepFind's rules read as\b|\bfocal DV\b|\bDV\b")


ELL = "\u2026"
QUALIFIER = re.compile(r"(?i)\binterim|preliminary|planned|pre-?specified|analysis|DSMB|DMC|IDMC|data (?:and )?safety monitoring|"
                       r"monitoring committee")


def norm_ws(t):
    return re.sub(r"\s+", " ", t).strip()


def front(claim):
    return claim.split(" meets this")[0].split(" can be used")[0].split(" shows a benefit")[0]


def _get_outcomes(r):
    """Whether the claim names a primary outcome or says what the outcomes measure."""
    return " primary outcome" in r["claim"] or "primary outcomes measure" in r["claim"]


def _known_problems():
    import importlib.util
    import os
    spec = importlib.util.spec_from_file_location("known_problems", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                                  "known_problems.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


KP = _known_problems()


def scan(records, studies=None):
    """studies: {NCT: registry entry} of the whole fetch, for the scans that read the registry and the run's other trials
    (5 Dec 2026). Without them those three scans do not run, and the command line says so."""
    hits = collections.defaultdict(list)
    ctx = None
    if studies:
        kp = KP
        ctx = kp.Ctx(studies)
        for r in records:
            if r["source"]["name"] != "ClinicalTrials.gov" or r["source"]["record_id"] not in studies:
                continue
            if r.get("counts_against_claim") == "yes" and kp.c_programme(r, ctx):
                hits["stop_on_another_trial"].append(r["id"])      # TAK-559, XL999: a programme's stop (L-ctgov-62)
            if r.get("counts_against_claim") == "yes" and kp.c_head_to_head(r, ctx):
                hits["head_to_head"].append(r["id"])               # treatments compared, read as against nothing (L-ctgov-7)
            if r.get("counts_against_claim") in ("yes", "unclear") and kp.c_measure_silent(r, ctx):
                hits["measure_cut_unmarked"].append(r["id"])       # "Determine the efficacy of SU011248 alone" (L-ctgov-46)
            if kp.c_combination(r, ctx):
                hits["combination_split"].append(r["id"])          # lopinavir/ritonavir with atazanavir (NCT00420355)
            if r.get("counts_against_claim") in ("yes", "unclear") and kp.c_one_of_several(r, ctx):
                hits["measure_one_of_several"].append(r["id"])     # XL999 "measuring Response rate" (A-90, NCT00304590)

    sums = collections.Counter(r["summary"] for r in records)
    for r in records:
        rid, s, c = r["id"], r["summary"], r["claim"]
        if sums[s] > 1:
            hits["shared_sentence"].append(rid)
        for t in (s, c):
            depth = 0
            # mapper 0.11 quotes the registry's title and stop reason; a bracket the registry itself leaves open is its own
            # (NCT04980898 "Leg Ulcers Healing (")
            for ch in re.sub(r'"[^"]*"', "", t):
                depth += ch in "(["
                depth -= ch in ")]"
            if depth > 0:
                hits["open_bracket"].append(rid)
                break
        if re.search(r"(?<!\.)\.\.(?!\.)", re.sub(r'"[^"]*"', "", s + " " + c)):
            hits["double_stop"].append(rid)
        # mapper 0.13.3: a quote that ends in its own stop followed by another ('"Lack of efficacy.". '), in what happened
        if re.search(r'[.!?]"\.(\s|$)', (r.get("outcome") or {}).get("description") or ""):
            hits["quoted_double_stop"].append(rid)
        if r["source"]["name"] == "ClinicalTrials.gov":
            for e in r.get("entities", []):
                m = TAG.match((e.get("name") or "").strip()) if e.get("type") != "condition" else None
                if m and m.group(0) in front(c) and not re.match(r"(?i)group \d+ or ", e["name"]):
                    hits["part_tag"].append(rid)
                    break
            # mapper 0.10 writes ", measuring <what>," into every sentence whose trial names a primary outcome
            bears = r.get("counts_against_claim") in ("yes", "unclear")
            if bears and ((_get_outcomes(r) and ", measuring " not in s) or "what a model reads as" in s):
                hits["measure_missing"].append(rid)
            q = re.search(r'reason given: "([^"]*)"', s)
            full = re.search(r'Reason given in the registry: "(.*?)"\.?(?:\s|$)', r.get("outcome", {}).get("description", ""))
            if bears and q and full and q.group(1).endswith("\u2026"):
                kept = q.group(1).strip("\u2026").lower()
                words = set(REASON_WORDS.findall(full.group(1).lower()))
                if words and not any(w in kept for w in words):
                    hits["reason_cut_early"].append(rid)
            if ", not on this trial's" in s or ", not showing whether it worked" in s:
                hits["false_tail"].append(rid)
            if bears and q and full and q.group(1).endswith("\u2026"):
                found = RESULT.search(full.group(1))
                if found and found.group(0).lower() not in q.group(1).lower():
                    hits["result_cut"].append(rid)
            m = re.search(r", measuring (.+?), was ", s)
            mc = re.search(r"primary outcome: (.+?)(?: \(and \d+ more primary outcomes?\))?\.?$", c)
            if m and mc and m.group(1) != mc.group(1) and mc.group(1).startswith(m.group(1)) \
                    and not m.group(1).endswith("\u2026"):
                hits["measure_cut_silent"].append(rid)
            mt, ct = re.search(r'trial, "(.*?)"(?: \(|,)', s), re.search(r'^In the trial "(.*?)", ', c)
            official = re.sub(r"\s+", " ", ((r["source"].get("original_labels") or {}).get("officialTitle") or "")
                              .replace('"', "'")).strip().rstrip(" .;:,")
            # mapper 0.13: a twin's claim names the trial by its official title (L-ctgov-61), which is not an altered title
            if mt and ct and not ct.group(1).startswith(mt.group(1).rstrip("\u2026")) and ct.group(1) != official:
                hits["title_altered"].append(rid)
            ma = re.search(r" added to (.+?) (?:meets|can be used|shows)", c)
            if ma and PROCEDURE.search(ma.group(1)):
                hits["procedure_as_base"].append(rid)
            if q and DANGLING.search(q.group(1)):
                hits["reason_dangling"].append(rid)
            if q and full and q.group(1).startswith("\u2026"):
                kept = q.group(1).strip("\u2026").lower()
                head = full.group(1).lower().split(kept[:30])[0] if kept[:30] in full.group(1).lower() else ""
                if any(w not in kept for w in REASON_WORDS.findall(head)):
                    hits["reason_cut_front"].append(rid)
            if full and r.get("counts_against_claim") == "yes" and HARM.search(full.group(1)) \
                    and not HARM_DENIED.search(full.group(1)) and "Safety" not in " ".join(r.get("stop_reasons", [])):
                hits["harm_unread"].append(rid)
            if full and r.get("counts_against_claim") == "yes" and HARM_NO_SIDE.search(full.group(1)) \
                    and not HARM_SIDE.search(full.group(1)):
                hits["harm_side_unstated"].append(rid)                      # galantamine (L-writer-1)
            names = [e.get("name") or "" for e in r.get("entities", []) if e.get("type") != "condition"]
            tw = {w.lower() for x in names for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{3,}", x)} - NOT_TREATMENT
            if tw and not any(re.search(r"(?i)(?<![A-Za-z])" + re.escape(w), s) for w in tw):
                hits["no_treatment"].append(rid)
            conds = [e["name"] for e in r.get("entities", []) if e.get("type") == "condition"
                     and (e.get("name") or "").lower() not in NOT_CONDITION]
            words = {w.lower() for x in conds for w in re.findall(r"[A-Za-z]{4,}", x)}
            if words and not any(re.search(r"(?i)\b" + re.escape(w), s) for w in words):
                hits["no_condition"].append(rid)
            posted = r.get("outcome", {}).get("description", "")
            if re.search(r"\(and \d+ more (?:groups?|rows?|categories)\b", s + " " + posted):
                hits["groups_hidden"].append(rid)
            enrolled = (r.get("tested_on") or {}).get("sample_size")
            # one result at a time: a record that shows two outcomes, or three visits, counts the same people in each
            # (NCT01712074, NCT03131453; L-writer-9). A result ends at "(n=78). " or at its p-value's full stop.
            # Only a model-written record writes thousands ("n=1,430"); in the mapper's "(n=17,48,41)" is a row's three groups.
            size = r"\(n=(\d{1,3}(?:,\d{3})+|\d+)\)" if r.get("extraction") else r"\(n=(\d+)\)"
            # a written record also ends a result at a semicolon, sets the pooled doses beside each dose ("all doses together
            # 0.29 (n=73)", NCT02240693) and gives the same people for several regions or visits (NCT00265148, NCT00428090)
            stops = r"(?<=\))\. (?=[A-Z])|(?<=\d)\. (?=[A-Z])" + (r"|; |\. (?=[A-Z])|,? and (?=among |the )" if r.get("extraction") else "")
            pooled = r"(?i)\b(?:all|both)\b[^,;]*\b(?:doses|groups|arms|together)\b[^,;(]*\(n=[\d,]+\)" if r.get("extraction") else r"(?!)"
            sizes = [sum(int(x.replace(",", "")) for x in re.findall(size, part))
                     for part in re.split(stops, re.sub(pooled, "", posted))]
            # in a crossover trial the same people are in both groups (NCT02002819: 22 on each of 34); only the registry says so
            design = ((studies or {}).get(r["source"].get("record_id")) or {}).get("protocolSection", {}).get("designModule", {})
            crossover = bool(r.get("extraction")) and (design.get("designInfo") or {}).get("interventionModel") == "CROSSOVER"
            if enrolled and not crossover and max(sizes) > enrolled * 1.05:
                hits["groups_overlap"].append(rid)
            if TRAIL.search(front(c).split(", ", 1)[-1]):
                hits["trailing_tag"].append(rid)
            # 5 Dec 2026, the fifth blind read and the lesson audit: every cut shows itself, and every cut is a finding
            # (L-ctgov-64); the narrow cut scans above let 36 cut stop reasons and 32 cut measures through
            ol = r["source"].get("original_labels") or {}
            why = ol.get("whyStopped") or ""
            if bears and q and ELL in q.group(1):
                hits["quote_cut"].append(rid)
            if q and why and any(len(p.strip()) >= 3 and norm_ws(p) not in norm_ws(why).replace('"', "'")
                                 and norm_ws(p).rstrip(".") not in norm_ws(why).replace('"', "'")
                                 for p in q.group(1).split(ELL)):
                hits["quote_not_verbatim"].append(rid)                      # "(See Detailed)…" (L-ctgov-59)
            if bears and q and why and q.group(1).endswith(ELL):
                ss = [x for x in re.split(r"(?<=[.;!?])\s+", why.strip()) if len(x.strip()) > 2]
                if len(ss) >= 2 and ss[-1].strip()[:25] not in q.group(1):
                    hits["sentence_dropped"].append(rid)                    # "… Slow accrual." dropped (L-ctgov-60)
            if bears and q and why and q.group(1).startswith(ELL):
                kept = q.group(1).strip(ELL).strip()
                i = why.find(kept[:30])
                if i > 0 and QUALIFIER.search(why[:i]) and not QUALIFIER.search(kept):
                    hits["qualifier_dropped"].append(rid)                   # "Interim analysis demonstrated…" (L-ctgov-58)
            if bears and m and ELL in m.group(1):
                hits["measure_cut"].append(rid)
            if bears and mt and ELL in mt.group(1):
                hits["title_cut"].append(rid)
            if r.get("counts_against_claim") == "yes" and re.search(
                    r"primary outcomes measure only (?:safety|drug levels|safety and drug levels)", c):
                hits["efficacy_on_safety_only"].append(rid)                 # extensions measuring only safety (L-ctgov-63)
            pr = re.search(r'Posted result for the first primary outcome \("([^"]*)"', posted)
            if bears and pr:
                shown = pr.group(1).strip().rstrip(".").lower()
                if " can be used safely" in c:
                    other = not re.search(r"(?i)adverse|toxicit|safety|side effect|tolerab|dose-limiting|DLT|death|mortality|"
                                          r"laboratory|vital", shown)
                else:
                    other = bool(mc) and not (shown.startswith(mc.group(1).strip().rstrip(".").strip('"').lower()[:40])
                                              or mc.group(1).strip().strip('"').lower().startswith(shown[:40]))
                if other:
                    hits["result_other_outcome"].append(rid)                # a result for another outcome (L-ctgov-65)
            # with the registry entries, only where it holds numbers to show (mapper 0.13: the class's own rule)
            if bears and ol.get("hasResults") and not KP.shows_results(posted) and (
                    ctx is None or r["source"]["record_id"] not in studies or KP.c_results(r, ctx)):
                hits["results_not_shown"].append(rid)                       # L-ctgov-19
            if bears and re.search(r"\(and \d+ more interventions?\)", c):
                hits["treatments_hidden"].append(rid)                       # L-ctgov-20
            if s.startswith(("A trial", "A withdrawn trial")) and [p for p in ol.get("phases") or [] if p != "NA"]:
                hits["phase_missing"].append(rid)                           # L-ctgov-61
            if KP.c_plural(r, None):
                hits["plural_meets"].append(rid)                            # "X and Y meets" (L-ctgov-61; mapper 0.13 rule)
            if "(registry entry NCT" in s:
                hits["entry_tail"].append(rid)                              # one tail for every record (L-ctgov-61)
            # three classes of the gate's escapes (L-ctgov-45) that had no scan of their own (fix round, 5 Dec 2026)
            if KP.c_harm_measure(r, None):
                hits["harm_measure_met"].append(rid)                        # "Grade 3-4 Esophagitis" (NCT00526890)
            if KP.c_operation(r, None):
                hits["operation_in_safety"].append(rid)                     # "... and surgery can be used safely" (NCT01611662)
        s_ = re.sub(r"… \(one of \d+ primary outcomes\)", "…", s)         # mapper 0.13's note after a cut measure
        if re.search(r"[A-Za-z]…\)?\s*(\(|:)", s_) or re.search(r"…\)\s*\(", s_):
            hits["cut_headline"].append(rid)
        if "`" in s or "`" in c:
            hits["backticks"].append(rid)
        if INTERNAL.search(s):
            hits["internal_words"].append(rid)
        q = re.search(r'In their words[^:]*: "([^"]*)"', r.get("outcome", {}).get("description", ""))
        if q and not re.search(r"[A-Za-z]{3,} [A-Za-z]{3,}", q.group(1)):
            hits["numbers_as_words"].append(rid)
    return hits


NAMES = ("shared_sentence", "open_bracket", "double_stop", "quoted_double_stop", "part_tag", "cut_headline", "backticks", "internal_words",
         "measure_missing", "reason_cut_early", "trailing_tag", "numbers_as_words", "false_tail", "result_cut",
         "measure_cut_silent", "title_altered", "procedure_as_base", "reason_dangling", "no_condition", "groups_hidden",
         "groups_overlap", "reason_cut_front", "no_treatment", "harm_unread", "harm_side_unstated",
         # 5 Dec 2026: the fifth blind read and the lesson audit (claude/loop/lesson-audit.md)
         "quote_cut", "quote_not_verbatim", "sentence_dropped", "qualifier_dropped", "measure_cut", "title_cut",
         "efficacy_on_safety_only", "result_other_outcome", "results_not_shown", "treatments_hidden", "phase_missing",
         "plural_meets", "entry_tail", "stop_on_another_trial", "head_to_head", "measure_cut_unmarked",
         # the same day's fix round: the escape classes of L-ctgov-45 with no scan of their own
         "harm_measure_met", "operation_in_safety", "combination_split",
         # the sixth blind read (A-90): one of several primary outcomes named alone
         "measure_one_of_several")
STUDY_SCANS = ("stop_on_another_trial", "head_to_head", "measure_cut_unmarked", "combination_split", "measure_one_of_several")


def load_studies(path):
    opener = gzip.open if path.endswith(".gz") else open
    out = {}
    for line in opener(path, "rt"):
        s = json.loads(line)
        out[s["protocolSection"]["identificationModule"]["nctId"]] = s
    return out


def main():
    args, records, zero, studies, baseline, write = sys.argv[1:], [], [], None, None, None
    for flag in ("--zero", "--studies", "--baseline", "--write-baseline"):
        if flag in args:
            i = args.index(flag)
            val = args[i + 1]
            del args[i:i + 2]
            if flag == "--zero":
                zero = [x for x in val.split(",") if x]
            elif flag == "--studies":
                studies = load_studies(val)
            elif flag == "--baseline":
                baseline = json.load(open(val))
            else:
                write = val
    if args and args[0] == "--remap":
        records = [r for r, _ in json.load(open(args[1])).values() if r]
    else:
        for p in args:
            records += [json.loads(l) for l in gzip.open(p, "rt")]
    hits = scan(records, studies)
    print(f"{len(records)} records")
    counts = {}
    for name in NAMES:
        if name in STUDY_SCANS and studies is None:
            print(f"  {name:22}   (not run: needs --studies)")
            continue
        ids = hits.get(name, [])
        counts[name] = len(ids)
        print(f"  {name:22} {len(ids):6}  {', '.join(ids[:5])}")
    broken = [n for n in zero if hits.get(n)]
    if zero:
        print(("GATE FAILED: " + ", ".join(f"{n} {len(hits[n])}" for n in broken)) if broken else
              f"gate: {len(zero)} scans at zero")
    risen = []
    if baseline is not None:
        risen, lines = compare(counts, hits, records, baseline)
        for x in lines:
            print(x)
    if write:
        json.dump({"run": write.split("/")[-1], "records": len(records), "counts": counts,
                   "trials": sorted({r["source"].get("record_id") for r in records})}, open(write, "w"), indent=1)
    return 1 if broken or risen else 0


def compare(counts, hits, records, baseline):
    """Every scan runs on every run and none may rise above the last accepted run's count (L-check-10; A-88: 14 of 23
    scans ran in no workflow); a scan with no baseline yet counts from zero. When the baseline names the trials it was
    counted over ("trials"), only records of those trials are compared (L-check-38, 6 Dec 2026: run 47679219428 failed
    on rises of 1 to 5 that came with the 24 trials the registry stopped since the baseline's fetch); records of trials new
    to the registry are counted and named apart, and every scan still blocks their first ID (issuable.py).
    Returns (risen, report lines)."""
    known = set(baseline.get("trials") or [])
    base = baseline.get("counts", {})
    lines = []
    now = counts
    if known:
        new = {r["id"] for r in records if r["source"].get("record_id") not in known}
        now = {n: sum(1 for i in hits.get(n, []) if i not in new) for n in counts}
        fresh = {n: sum(1 for i in hits.get(n, []) if i in new) for n in counts}
        lines.append(f"{len(new)} records of trials the baseline did not hold; scans finding them: "
                     + (", ".join(f"{n} {c}" for n, c in fresh.items() if c) or "none"))
    risen = [f"{n} {c} (was {base.get(n, 0)})" for n, c in now.items() if c > base.get(n, 0)]
    lines.append(("SCANS ROSE: " + ", ".join(risen)) if risen else f"no scan rose above {baseline.get('run', 'the baseline')}")
    return risen, lines


if __name__ == "__main__":
    sys.exit(main())
