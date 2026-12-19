"""DeepFind's own negative knowledge (Web, 19 Dec 2026): every finding of the gate, the checker tests and the blind reads,
and every lesson, as a Negative Result Record (format 0.1, origin agent_log). Drafts only, never issued.

IDs: DF94 + kind + running number (DF941 gate and checker findings, DF942 blind-read findings, DF943 lessons, DF944
the pilot records of 18 and 19 Dec). The ctgov drafts are DF90 (DF9 + NCT digits), FORRT DF91/DF92, Null Registry
DF93, so DF94 never meets a source draft.

  python3 -I build.py --out OUT_DIR       writes gate.jsonl, reads.jsonl, lessons.jsonl, index.json; prints counts only
"""
import argparse
import collections
import glob
import gzip
import json
import os
import re
import sys

HOME = "/home/claude"
sys.path.insert(0, f"{HOME}/negative-result-record")
import nrr  # noqa: E402

TODAY = "2026-12-19"
DEPOSITOR = {"kind": "agent", "id": "claude-opus-5-5/deepfind-build", "name": "Claude, DeepFind build sessions"}
RUN_DATES = {  # GitHub's created_at for each checker run (gh api, 19 Dec 2026)
    "47199329248": "2026-12-03", "47201035314": "2026-12-03", "47190640376": "2026-12-03", "47194648970": "2026-12-03",
    "47687838209": "2026-12-06", "47689629229": "2026-12-06", "47690557650": "2026-12-06", "47691434155": "2026-12-06",
    "48794948215": "2026-12-11", "47171471349": "2026-12-03", "47175973953": "2026-12-03", "47187230305": "2026-12-03",
    "49461356206": "2026-12-15"}
MODEL_NAME = {"claude-opus-5-5": "Claude Opus 5.5", "claude-sonnet-5-5": "Claude Sonnet 5.5",
              "claude-haiku-5-5": "Claude Haiku 5.5"}
SOURCE_OF = {"DF90": "ClinicalTrials.gov", "DF91": "FReD", "DF92": "FLoRA", "DF93": "Null Registry",
             "DF00": "DeepFind's issued store"}


def short(t, n):
    t = re.sub(r"\s+", " ", t or "").strip()
    return t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def slug(c):
    c = re.sub(r"[^a-z0-9]+", "-", (c or "").lower()).strip("-")
    return (c if len(c) <= 60 else c[:60].rsplit("-", 1)[0]) or None


def finish(r):
    r.pop("content_hash", None)
    r["content_hash"] = nrr.content_hash(r)
    errs, _ = nrr.validate(r)
    if errs:
        raise SystemExit(f"{r['id']}: {errs[:3]}")
    return r


def base(rid, summary, claim, tested, method, outcome, counts, tags, src_name, src_id, src_changes, result_date,
         does_not_apply, failure_type="method_dead_end", field="Computer Science"):
    return {
        "format_version": "0.1", "id": rid, "url": "https://deepfind.com/r/" + rid, "version": 1, "status": "active",
        "record_licence": "CC-BY-4.0", "confidence_tier": "deposited", "origin": "agent_log", "performed_by": "ai_agent",
        "depositor": DEPOSITOR, "field": field,
        "dates": {"added": TODAY, **({"result": result_date} if result_date else {})},
        "summary": short(summary, 300), "claim": claim, "tested_on": {"description": tested},
        "method": {"description": method}, "outcome": {"description": outcome}, "failure_type": failure_type,
        "counts_against_claim": counts,
        "transferability": {"scope": "setup_bound", "does_not_apply_when": does_not_apply},
        "tags": sorted(set(t for t in tags if t)),
        "source": {"name": "DeepFind build log", "record_id": src_id, "licence": "CC-BY-4.0", "retrieved": TODAY,
                   "changes": src_changes},
    }


SKIPPED = collections.Counter()


class Ids:
    def __init__(self):
        self.n = collections.Counter()

    def make(self, kind):
        self.n[kind] += 1
        return nrr.id_make(9400000000 + kind * 10000000 + self.n[kind])


# ---------- what the readers read: the record each finding is about ----------
def packet_index():
    """draft ID -> list of (record, source) from every packet file the gate, the tests and the reads used."""
    idx = collections.defaultdict(list)
    for f in glob.glob(f"{HOME}/**/packets_*.json", recursive=True):
        if f.endswith(("_summaries.json", "_key.json")):
            continue
        try:
            for p in json.load(open(f)):
                rec = p.get("record") or {}
                if rec.get("id"):
                    idx[rec["id"]].append((rec, p.get("source") or {}, f))
        except Exception:
            continue
    return idx


def about(did, rec):
    src = SOURCE_OF.get(did[:4], "a source")
    sid = (rec or {}).get("source", {}).get("record_id")
    if not sid and did.startswith("DF90"):
        sid = "NCT" + did[3:11]
    mapper = None
    ch = (rec or {}).get("source", {}).get("changes", "")
    m = re.search(r"(?:DeepFind |the )?((?:ClinicalTrials\.gov|FORRT|Null Registry) mapper \d+(?:\.\d+)*)", ch)
    if m:
        mapper = "DeepFind " + m.group(1)
    return src, sid, mapper


VERDICT_COUNTS = {"misleading": "yes", "wrong": "yes", "unclear": "unclear"}
VERDICT_WORD = {"misleading": "misleads a reader", "wrong": "states something wrong",
                "unclear": "is unclear to a reader"}


def finding(ids, kind, did, verdict, problems, classes, reader, when, where, rec, extra_tags, src_id, note):
    src, sid, mapper = about(did, rec)
    first = (classes or ["no class given"])[0]
    what = f"{sid} ({src})" if sid else f"{did} ({src})"
    made = mapper or "DeepFind's mapper"
    summary = f"DeepFind's record of {what}, made by {made}: {reader} found it {VERDICT_WORD[verdict]} ({first})."
    claim = (f"It is possible to write a DeepFind record of {what} that a newcomer and an AI model read rightly, this way: "
             f"{made}, automatic mapping from the source's own fields.")
    tested = f"Draft {did}" + (f" as {made} wrote it" if mapper else "") + f", read in {where}."
    method = f"{reader} read the record beside the source's own entry ({note})."
    outcome = (f"Verdict: {verdict}. " + " ".join(f"({i + 1}) {p}" for i, p in enumerate(problems or [])))[:6000]
    tags = ["finding", kind, verdict] + [slug(c) for c in (classes or [])] + extra_tags + [src.lower().replace(" ", "-")]
    r = base(ids.make(1 if kind in ("gate", "checker-test") else 2), summary, claim, tested, method, outcome,
             VERDICT_COUNTS[verdict], tags, "DeepFind build log", src_id,
             f"Written by a script (selfrec/build.py) from {src_id.split('/')[0]}'s own output, words unchanged; draft, never issued.",
             when, f"Does not apply to versions of {did} made after {when} that no longer carry what the finding quotes.")
    return r, did


def gate_findings(ids, idx):
    out = []
    for line in open(f"{HOME}/gate/ledger.jsonl"):
        e = json.loads(line)
        if e["verdict"] not in VERDICT_COUNTS:
            continue
        run = e["run"].replace("checker-", "")
        recs = idx.get(e["id"]) or [(None, None, None)]
        rec = next((r for r, _, f in recs if f and "/gate/" in f), recs[0][0])
        reader = f"the Opus gate ({MODEL_NAME[e['model']]}, brief {e['brief']})"
        out.append(finding(ids, "gate", e["id"], e["verdict"], e.get("problems"), e.get("classes"), reader,
                           RUN_DATES.get(run, TODAY), f"gate run {run}", rec, ["gate", "brief-" + e["brief"]],
                           f"gate/{run}/{e['id']}", "two requests: the first line alone, then the whole packet"))
    tests = {"47171471349": "runs/checker1", "47175973953": "runs/checker2", "47187230305": "runs/gate1",
             "49461356206": "runs/ctest-forrt1"}
    t5 = {r["id"]: r for r in json.load(open(f"{HOME}/loop/test5-keys/test5_records.json"))}
    key = json.load(open(f"{HOME}/loop/test5-keys/answers_v2.json"))
    fkey = json.load(open(f"{HOME}/loop/test5-keys/answers_forrt.json"))["answers"]
    cal = planted()
    for run, d in tests.items():
        for f in glob.glob(f"{HOME}/{d}/checker/results_*.json"):
            if f.endswith(".scored.json"):
                continue
            for x in json.load(open(f)):
                if x.get("verdict") not in VERDICT_COUNTS:
                    continue
                rec = t5.get(x["id"])
                k = key.get((rec or {}).get("source", {}).get("record_id", "")) if rec else None
                fk = [v for a_id, v in fkey.items() if a_id.split(":", 1)[1] == x["id"]]
                # a defect planted in the test set is not a failure of the mapper (19 Dec check of the conversion)
                if (k and "planted" in k) or x["id"] in cal:
                    SKIPPED["planted in a checker test"] += 1
                    continue
                # what the model under test said counts only where the test's own key confirms a fault (second check)
                confirmed = (k and k.startswith("bad")) or (fk and all(v in VERDICT_COUNTS for v in fk))
                if not confirmed:
                    SKIPPED["checker-test verdict the test's key does not confirm"] += 1
                    continue
                verdict = x["verdict"]
                if fk and "unclear" in fk:
                    verdict = "unclear"
                if rec is None:
                    recs = idx.get(x["id"]) or [(None, None, None)]
                    rec = recs[0][0]
                model = x.get("model") or re.search(r"results_(.+)\.json", f).group(1)
                reader = f"the checker under test ({MODEL_NAME.get(model, model)})"
                probs = list(x.get("problems") or [])
                if k:
                    probs.append(f"The test's own key for this record: {k}.")
                if fk:
                    probs.append(f"The blind reads that are this test's key: {', '.join(fk)}.")
                r, did = finding(ids, "checker-test", x["id"], verdict, probs, x.get("classes"),
                                 reader, RUN_DATES[run], f"checker test run {run}", rec,
                                 ["checker-test", slug(model)] + (["test-key-clean"] if k == "clean" else []),
                                 f"checker-test/{run}/{model}/{x['id']}",
                                 "a test of the checker; this is what the model under test said, not a confirmed fault")
                out.append((r, did))
    return out


def planted():
    cal = set()
    for f in glob.glob(f"{HOME}/loop/**/*key*.json", recursive=True) + glob.glob(f"{HOME}/loop/*key*/*.json"):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, list) and k.startswith("/"):
                    cal.update(x for x in v if isinstance(x, str))
                elif isinstance(v, dict) and v.get("kind") == "calibration":
                    cal.add(k)
        if isinstance(d, list) and os.path.basename(f).startswith("cal-key"):
            cal.update(x.get("id") for x in d if isinstance(x, dict) and x.get("id"))
    return cal


KNOWN_KEYS = {"id", "source_id", "reading1", "reading2", "source_says", "verdict", "problems", "classes", "class",
              "model", "facet", "batch"}


def read_findings(ids, idx):
    out, skipped = [], 0
    cal = planted()
    k5 = json.load(open(f"{HOME}/loop/test5-keys/answers_v2.json"))
    planted_t5 = {r["id"] for r in json.load(open(f"{HOME}/loop/test5-keys/test5_records.json"))
                  if "planted" in k5.get(r["source"]["record_id"], "")}
    for f in sorted(glob.glob(f"{HOME}/loop/**/result_*.json", recursive=True)):
        rel = os.path.relpath(f, f"{HOME}/loop")
        when = __import__("datetime").date.fromtimestamp(os.path.getmtime(f)).isoformat()
        try:
            rows = json.load(open(f))
        except Exception:
            continue
        for x in rows if isinstance(rows, list) else []:
            if x.get("verdict") not in VERDICT_COUNTS or not x.get("id"):
                continue
            if x["id"] in cal or x["id"] in planted_t5:
                skipped += 1
                continue
            recs = idx.get(x["id"]) or [(None, None, None)]
            rec = next((r for r, _, p in recs if p and os.path.dirname(p) == os.path.dirname(f)), recs[0][0])
            extra = [f"{k}: {v}" for k, v in x.items() if k not in KNOWN_KEYS and isinstance(v, str) and v.strip()]
            cls = x.get("classes") or ([x["class"]] if isinstance(x.get("class"), str) and x["class"] else x.get("class"))
            out.append(finding(ids, "blind-read", x["id"], x["verdict"], list(x.get("problems") or []) + extra, cls,
                               "a blind reader (a separate Claude agent, reader-audit procedure)", when,
                               f"blind read {os.path.dirname(rel)}", rec, ["blind-read"],
                               f"blind-read/{rel}/{x['id']}", "reading 1 from the first line alone, then the whole packet"))
    return out, skipped


# ---------- lessons ----------
FACETS = {"ctgov": "the ClinicalTrials.gov mapper", "forrt": "the FORRT mapper", "nullreg": "the Null Registry mapper",
          "check": "the checks", "audit": "the reader audits", "format": "the record format", "word": "record wording",
          "sent": "record sentences", "page": "the record page and Kelp", "search": "the search", "release": "the site release",
          "design": "the design", "dfix": "the design fixes", "docs": "the project docs", "cur": "curation",
          "10dec": "the site (round of 10 Dec)", "11dec": "the records round of 11 Dec", "day13": "the site and the records (Day 13 on)"}
LESSON_FILES = [  # newest local copy of each bank and lesson doc (the project's own text, as synced)
    "loop/banks/ctgov-mapper.md", "loop/banks/checks.md", "loop/banks/auditing.md", "loop/banks/format.md",
    "loop/banks/wording.md", "loop/banks/record-page-kelp.md", "loop/banks/docs-sync.md", "loop/banks/curation.md",
    "loop/banks/design.md", "loop/banks/design-fixes.md", "loop/banks/nullreg-mapper.md", "loop/banks/outreach.md",
    "loop/banks/front-door-search.md", "rel/docs/agents.md", "proj/forrt-mapper.md", "loop/lessons-round5-6dec.md",
    "loop/lessons-add-a96-a97.md", "loop/docs/fix-round-lessons.md", "loop/docs/fix-round-5dec.md",
    "loop/docs/lesson-audit.md", "rel/docs/design-lessons-7dec.md", "d11/lessons-day11-search.md",
    "rel/lessons-release-8dec.md", "proj/lessons-10dec.md", "proj/day14-gate-check.md", "d13/audit.md", "d13/a126.md",
    "proj/a134.md", "proj/a135.md", "proj/day13-tester1-plan.md", "sync/loop/audit-d15-a127.md",
    "sync/loop/audit-d15-a128.md", "sync/loop/audit-d16-a131.md", "proj/design-bank-7dec.md"]
HEAD = re.compile(r"^(?:#{2,4} |- \*\*|\*\*)(L-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*-\d+[a-z]?)\b\**:?\s*(.*)$")
FIELD = re.compile(r"^\s*-\s*(found in|examples?|layer|scope|caught by|fix|check added|lesson|how it happened|"
                   r"why it was not caught|rule|real-example test|what went wrong)\s*:\s*(.*)$", re.I)


def lessons_from(path):
    """Yield (lesson id, title, fields, body text, file) for every lesson heading in a file."""
    lines = open(path, encoding="utf-8").read().split("\n")
    cur = None
    for ln in lines + ["### END"]:
        m = HEAD.match(ln)
        if m or ln.startswith(("## ", "### ")):
            if cur:
                yield cur
            cur = None
            if m:
                title = re.sub(r"\*\*", "", m.group(2)).strip(" :-")
                cur = {"id": m.group(1), "title": title, "body": [], "file": path}
            continue
        if cur is not None:
            cur["body"].append(ln)


def lesson_fields(body):
    f, text = {}, []
    joined = []
    for ln in body:                     # a field wrapped onto indented lines is one field
        if joined and ln.startswith("  ") and not ln.lstrip().startswith("-") and ln.strip():
            joined[-1] += " " + ln.strip()
        else:
            joined.append(ln)
    for ln in joined:
        for part in re.split(r"\s+·\s+", ln):
            m = FIELD.match(part if part.lstrip().startswith("-") else "- " + part.strip())
            if m:
                f.setdefault(m.group(1).lower().replace("examples", "example"), m.group(2).strip())
        if ln.strip():
            text.append(ln.strip())
    return f, "\n".join(text)


def lesson_records(ids):
    best, files_seen = {}, collections.Counter()
    for rel in LESSON_FILES:
        p = f"{HOME}/{rel}"
        if not os.path.exists(p):
            print("missing lesson file:", rel)
            continue
        for L in lessons_from(p):
            fields, text = lesson_fields(L["body"])
            files_seen[rel] += 1
            # one lesson written in several places (an entry, then "additions" in a later section or doc): merged,
            # its first fields kept, every distinct text kept in order
            if L["id"] not in best:
                best[L["id"]] = (L, fields, text)
            else:
                L0, f0, t0 = best[L["id"]]
                for k, v in fields.items():
                    f0.setdefault(k, v)
                if text and text not in t0:
                    t0 = t0 + f"\n\nAlso in {rel}:\n" + text
                if not L0["title"] and L["title"]:
                    L0["title"] = L["title"]
                best[L["id"]] = (L0, f0, t0)
    out = []
    for lid in sorted(best, key=lambda s: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]):
        L, f, text = best[lid]
        title = re.sub(r"^\([^)]*\)\s*:?\s*", "", L["title"] or "").strip() or short(text, 120)
        facet = re.match(r"L-([A-Za-z0-9]+)", lid).group(1)
        part = FACETS.get(facet, "the build")
        caught = f.get("caught by", "")
        found = f.get("found in", "")
        date = None
        D = r"\b(\d{1,2})(?:\s*[–-]\s*\d{1,2})? (Nov|Dec)\b"
        dm = re.search(D, found) or re.search(D, L["title"])
        if dm:
            date = f"2026-{'11' if dm.group(2) == 'Nov' else '12'}-{int(dm.group(1)):02d}"
        lesson = f.get("lesson") or f.get("rule") or ""
        summary = f"DeepFind's own build: {title.rstrip('.')} ({lid})."
        claim = (f"It is possible to build {part} of DeepFind without this failure, this way: "
                 f"the method in use before {lid}.")
        outcome = short(text, 5800) or title or lid
        tags = ["lesson", "facet-" + facet.lower()]
        if f.get("layer"):
            tags += [slug(x)[:30] for x in re.split(r"\s+and\s+|,|\(", f["layer"])[:2] if slug(x) and len(x) < 30]
        caught = caught or (re.search(r"caught by ([^)]+)\)", L["title"]) or [None, ""])[1]
        if caught:
            tags.append("caught-by-" + slug(re.split(r"[(,;]| then ", caught)[0])[:30])
        r = base(ids.make(3), summary, claim,
                 f"DeepFind's build: {part}" + (f"; found in {short(found, 400)}" if found else "") + ".",
                 short(f.get("how it happened") or f.get("what went wrong")
                       or f"The lesson does not say how it happened; what failed: {title.rstrip('.')}.", 2000),
                 outcome, "yes", tags, "DeepFind build log", lid,
                 f"Written by a script (selfrec/build.py) from lesson {lid} in {L['file']}, words unchanged; the rule: "
                 f"{short(lesson, 1500) or 'see the outcome'}; draft, never issued.",
                 date, "Does not apply once the lesson's fix holds and a check guards it (the lesson says whether it has one).")
        out.append((r, lid, L["file"], text))
    return out, files_seen


def pilot(ids):
    out = []
    for f in sorted(glob.glob(f"{HOME}/loop/build-records/DF9000000*.json")):
        r = json.load(open(f))
        old = r["id"]
        r["id"] = ids.make(4)
        r["url"] = "https://deepfind.com/r/" + r["id"]
        r["source"]["changes"] += f" Renumbered from draft {old} on 19 Dec 2026 (DeepFind's own records take DF94)."
        out.append((finish(r), old))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    ids = Ids()
    idx = packet_index()
    gate = gate_findings(ids, idx)
    reads, skipped = read_findings(ids, idx)
    pil = pilot(ids)
    les, seen = lesson_records(ids)
    hand = {r["source"]["record_id"] for r, _ in pil}
    dropped = [lid for r, lid, *_ in les if lid in hand]
    les = [x for x in les if x[1] not in hand]       # the hand-written record of a lesson wins over the generated one
    # findings on the same draft are about the same claim: link them both ways (at most 20 links each)
    by_draft = collections.defaultdict(list)
    for r, did in gate + reads:
        by_draft[did].append(r)
    for rs in by_draft.values():
        for r in rs:
            rel = [{"id": o["id"], "relation": "same_claim"} for o in rs if o is not r][:20]
            if rel:
                r["related"] = rel
    # a lesson that names a source ID links to the findings about that source's record
    by_src = collections.defaultdict(list)
    for r, did in gate + reads:
        m = re.search(r"record of (\S+) \(", r["summary"])
        if m:
            by_src[m.group(1)].append(r)
    # lessons are not linked to findings by the trial numbers they mention: the second check found most such links
    # pointed at other faults of the same trial
    counts = {}
    for name, rows in (("gate", [r for r, _ in gate]), ("reads", [r for r, _ in reads]),
                       ("lessons", [r for r, *_ in les]), ("pilot", [r for r, _ in pil])):
        with open(os.path.join(a.out, name + ".jsonl"), "w") as fh:
            for r in rows:
                fh.write(json.dumps(finish(r), ensure_ascii=False) + "\n")
        counts[name] = len(rows)
    idx_out = {"made": TODAY, "counts": counts, "planted_reads_skipped": skipped, "skipped": dict(SKIPPED),
               "lesson_files": dict(seen), "lessons_kept_as_hand_written_records": dropped, "pilot_renumbered": {old: r["id"] for r, old in pil},
               "by_tag": collections.Counter(t for rows in (gate, reads) for r, _ in rows for t in r["tags"]).most_common(80)}
    json.dump(idx_out, open(os.path.join(a.out, "index.json"), "w"), indent=1)
    print(json.dumps({k: idx_out[k] for k in ("counts", "planted_reads_skipped", "skipped")}, indent=1))


if __name__ == "__main__":
    main()
