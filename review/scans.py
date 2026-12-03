"""Scans every record of a decrypted run for text a reader or a model would trip on. Each scan was added after a
real finding (the pipeline CHANGELOG names it); a scan that finds nothing stays, so the problem cannot come back unseen.

  python -I review/scans.py <records.jsonl.gz> [more ...]

What the scans look for (DeepFind's own text only; a source's own words are kept as written, format rule 5):
  shared_sentence    two records with one summary (mapper 0.5)
  open_bracket       a bracket DeepFind's text leaves open (mapper 0.5, FORRT 0.3)
  double_stop        ".." outside a quoted source text (mapper 0.4)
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
  no_condition       a ClinicalTrials.gov first line that names none of the trial's conditions (a cut or brand-only title:
                     "Propaten…" NCT01601873, natalizumab "…With Secondary…" NCT01416181; blind audit, 3 Dec 2026)
  groups_hidden      a posted result that shows some groups and says "(and N more groups)": the hidden ones can carry the
                     signal (LY3006072 NCT01640249: 6 of 6 on 40 mg had side effects, against 0 of 9 on placebo, hidden)
  groups_overlap     posted groups whose sizes add up to more than were enrolled: dose periods or overlapping sets shown as
                     separate arms (domagrozumab NCT02310763, 80 + 78 + 76 shown for 121 enrolled)

  Every scan here that has a confirmed finding also blocks first IDs: review/issue-block.json, review/issuable.py.

  python -I review/scans.py --remap remap.json --zero <scan,scan,...>   the run's gate (Web, 3 Dec 2026: no issue any check
      has caught may ship again): exits 1 if a named scan finds anything; prints counts and IDs only, never record text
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
                  r"harm\w*|safety (?:signal|concern|issue)s?)\b")
HARM_DENIED = re.compile(r"(?i)\bno (?:serious |significant )?(?:safety|adverse|toxicit)|not (?:due to|related to|because of) "
                         r"(?:safety|toxicit)|without (?:safety|toxicit)")
NOT_TREATMENT = {"placebo", "drug", "device", "procedure", "other", "biological", "treatment", "therapy", "standard", "care",
                 "dose", "high", "oral", "tablet", "tablets", "injection", "intravenous", "capsule", "capsules", "group", "behavioral",
                 "radiation"}
NOT_CONDITION = {"healthy", "healthy volunteers", "healthy volunteer"}
PROCEDURE = re.compile(r"(?i)marker|x-?ray|imaging|\bscan\b|assessment|questionnaire|biopsy|sampling|blood draw|monitoring|"
                       r"measurement|screening test|amniocentesis")
INTERNAL = re.compile(r"\bwhat a model reads as\b|\bwhat DeepFind's rules read as\b|\bfocal DV\b|\bDV\b")


def front(claim):
    return claim.split(" meets this")[0].split(" can be used")[0].split(" shows a benefit")[0]


def _get_outcomes(r):
    """Whether the claim names a primary outcome or says what the outcomes measure."""
    return " primary outcome" in r["claim"] or "primary outcomes measure" in r["claim"]


def scan(records):
    hits = collections.defaultdict(list)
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
            full = re.search(r'Reason given in the registry: "(.*?)"\. ', r.get("outcome", {}).get("description", ""))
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
            if mt and ct and not ct.group(1).startswith(mt.group(1).rstrip("\u2026")):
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
            if re.search(r"\(and \d+ more groups?\)", s + " " + posted):
                hits["groups_hidden"].append(rid)
            sizes = [int(x) for x in re.findall(r"\(n=(\d+)\)", posted)]
            enrolled = (r.get("tested_on") or {}).get("sample_size")
            if sizes and enrolled and sum(sizes) > enrolled * 1.05:
                hits["groups_overlap"].append(rid)
            if TRAIL.search(front(c).split(", ", 1)[-1]):
                hits["trailing_tag"].append(rid)
        if re.search(r"[A-Za-z]…\)?\s*(\(|:)", s) or re.search(r"…\)\s*\(", s):
            hits["cut_headline"].append(rid)
        if "`" in s or "`" in c:
            hits["backticks"].append(rid)
        if INTERNAL.search(s):
            hits["internal_words"].append(rid)
        q = re.search(r'In their words[^:]*: "([^"]*)"', r.get("outcome", {}).get("description", ""))
        if q and not re.search(r"[A-Za-z]{3,} [A-Za-z]{3,}", q.group(1)):
            hits["numbers_as_words"].append(rid)
    return hits


NAMES = ("shared_sentence", "open_bracket", "double_stop", "part_tag", "cut_headline", "backticks", "internal_words",
         "measure_missing", "reason_cut_early", "trailing_tag", "numbers_as_words", "false_tail", "result_cut",
         "measure_cut_silent", "title_altered", "procedure_as_base", "reason_dangling", "no_condition", "groups_hidden",
         "groups_overlap", "reason_cut_front", "no_treatment", "harm_unread")


def main():
    args, records, zero = sys.argv[1:], [], []
    if "--zero" in args:
        i = args.index("--zero")
        zero = [x for x in args[i + 1].split(",") if x]
        del args[i:i + 2]
    if args and args[0] == "--remap":
        records = [r for r, _ in json.load(open(args[1])).values() if r]
    else:
        for p in args:
            records += [json.loads(l) for l in gzip.open(p, "rt")]
    hits = scan(records)
    print(f"{len(records)} records")
    for name in NAMES:
        ids = hits.get(name, [])
        print(f"  {name:16} {len(ids):6}  {', '.join(ids[:5])}")
    broken = [n for n in zero if hits.get(n)]
    if zero:
        print(("GATE FAILED: " + ", ".join(f"{n} {len(hits[n])}" for n in broken)) if broken else
              f"gate: {len(zero)} scans at zero")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
