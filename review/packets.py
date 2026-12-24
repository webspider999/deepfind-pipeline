"""Build reader-audit packets from each source's own files (loop run 1, round 2; L-audit-5, L-audit-6; round 3 adds the
registry's dates).

  python -I review/packets.py --records picks.json --out-prefix DIR/packets_d --batch 25 \
      --studies <ctgov-source or run>/studies.jsonl.gz --forrt-source <run>/forrt/source --nullreg-repo <run>/nullreg/source/repo.tar.gz

picks.json is a list of DeepFind records (or of {"record": ..., "calibration": true} to plant a known-bad record, unnamed,
in a batch). Every packet is {"record": <record>, "source": <the source's own entry>}, read from the file the mapper read:
  ClinicalTrials.gov  the registry entry, trimmed to what a record can draw on: titles, IDs, brief summary, conditions,
                      keywords, MeSH terms, status, stop reason, dates (first submitted, start, completion, results posted),
                      phases, design, enrollment, arms, interventions, primary outcomes, and the first primary outcome's
                      posted results in full (not eligibility: the fetch does not keep it)
  FReD                every row the record stands for, all fields
  FLoRA               the row, all fields
  Null Registry       the signed record file, all fields (problem.statement included)
A record whose source entry cannot be found gets "source": {"missing": "<why>"}, so the auditor says what it could not check.
Calibration items are listed in the --key file (keep it outside the auditors' folder), never marked in the packets.
Each batch also gets <prefix><n>_summaries.json, the first lines alone in the packets' order, for reading 1 (round 3).
"""
import argparse
import csv
import gzip
import json
import os
import random
import re
import tarfile


def _get(d, *path):
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def ctgov_entry(st: dict) -> dict:
    ps = st.get("protocolSection", {})
    idm, stm, dm = ps.get("identificationModule", {}), ps.get("statusModule", {}), ps.get("descriptionModule", {})
    des, arms = ps.get("designModule", {}), ps.get("armsInterventionsModule", {})
    out = {
        "nctId": idm.get("nctId"),
        "briefTitle": idm.get("briefTitle"),
        "officialTitle": idm.get("officialTitle"),
        "acronym": idm.get("acronym"),
        "ids": [x.get("id") for x in idm.get("secondaryIdInfos", []) or []] + ([_get(idm, "orgStudyIdInfo", "id")] if _get(idm, "orgStudyIdInfo", "id") else []),
        "briefSummary": dm.get("briefSummary"),
        "conditions": _get(ps, "conditionsModule", "conditions"),
        "keywords": _get(ps, "conditionsModule", "keywords"),
        "registryMeshIndexing": [m.get("term") for m in _get(st, "derivedSection", "conditionBrowseModule", "meshes") or []],
        "overallStatus": stm.get("overallStatus"),
        "whyStopped": stm.get("whyStopped"),
        "phases": des.get("phases"),
        "studyType": des.get("studyType"),
        "designInfo": des.get("designInfo"),
        "enrollment": des.get("enrollmentInfo"),
        # round-2 audit (process finding): the fetch keeps 7 modules, no eligibility, so whether healthy volunteers took part is
        # not in the packet and the brief no longer promises it; the dates are (statusModule), for `preregistered` and `dates`
        "dates": {k: v for k, v in (("firstSubmitted", stm.get("studyFirstSubmitDate")),
                                    ("start", _get(stm, "startDateStruct", "date")),
                                    ("primaryCompletion", _get(stm, "primaryCompletionDateStruct", "date")),
                                    ("completion", _get(stm, "completionDateStruct", "date")),
                                    ("resultsFirstPosted", _get(stm, "resultsFirstPostDateStruct", "date")),
                                    ("lastUpdatePosted", _get(stm, "lastUpdatePostDateStruct", "date"))) if v},
        "arms": [{"label": a.get("label"), "type": a.get("type"), "description": a.get("description"),
                  "interventionNames": a.get("interventionNames")} for a in arms.get("armGroups", []) or []],
        "interventions": [{"type": i.get("type"), "name": i.get("name"), "description": i.get("description"),
                           "armGroupLabels": i.get("armGroupLabels"), "otherNames": i.get("otherNames")}
                          for i in arms.get("interventions", []) or []],
        "primaryOutcomes": _get(ps, "outcomesModule", "primaryOutcomes"),
        "hasResults": st.get("hasResults", False),
    }
    oms = _get(st, "resultsSection", "outcomeMeasuresModule", "outcomeMeasures") or []
    first = next((o for o in oms if o.get("type") == "PRIMARY"), None)
    if first:
        out["firstPrimaryResult"] = first           # in full: groups, denominators, classes, analyses
    return {k: v for k, v in out.items() if v not in (None, [], "")}


def load_ctgov(path: str, wanted: set, raw: dict | None = None) -> dict:
    op = gzip.open if path.endswith(".gz") else open
    got = {}
    for line in op(path, "rt"):
        m = re.search(r'"nctId"\s*:\s*"(NCT\d{8})"', line)
        if m and m.group(1) in wanted:
            st = json.loads(line)
            got[m.group(1)] = ctgov_entry(st)
            if raw is not None:
                raw[m.group(1)] = st
    return got


def read_csv(path: str) -> list:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def load_nullreg(tar_path: str) -> dict:
    got = {}
    with tarfile.open(tar_path) as t:
        for m in t.getmembers():
            if m.isfile() and "/registry/records/" in m.name and m.name.endswith(".json"):
                body = json.load(t.extractfile(m))
                got[os.path.basename(m.name)[:-5]] = body
    return got


def source_of(rec: dict, ctgov: dict, fred: dict, flora: dict, nullreg: dict):
    src = rec.get("source", {})
    name, rid = src.get("name", ""), src.get("record_id", "")
    if name.startswith("ClinicalTrials.gov"):
        return ctgov.get(rid) or {"missing": f"{rid} is not in the fetched registry entries given to the packet builder"}
    if "FReD" in name:
        uids = [u.strip() for u in rid.split(",")]
        rows = [fred[u] for u in uids if u in fred]
        if len(rows) != len(uids):
            return {"missing": f"FReD rows not found: {[u for u in uids if u not in fred]}"}
        return rows
    if "FLoRA" in name:
        return [flora[rid]] if rid in flora else {"missing": f"FLoRA row {rid} not found"}
    if name == "Null Registry":
        h = rid.split(":")[-1]
        return nullreg.get(h) or {"missing": f"Null Registry record {h} not found in the pinned repository"}
    return {"missing": f"no packet builder for source {name!r}"}


def cited(rec: dict, st: dict, others: dict) -> dict:
    """What a model-written record cites beyond the first posted result (L-writer-6, 23 Dec 2026): the checker saw only that
    result, so true numbers from a second outcome or a sister trial would have read as unsupported. Mapper records are not
    given these, so their packets, and the ledger's source hashes, stay as they were."""
    out = {}
    text = " ".join([rec["outcome"]["description"], rec["tested_on"]["description"],
                     (rec.get("transferability") or {}).get("does_not_apply_when") or ""])
    nums = set(re.findall(r"-?\d+(?:\.\d+)?", re.sub(r"NCT\d+", "", text).replace(",", "")))
    oms = _get(st, "resultsSection", "outcomeMeasuresModule", "outcomeMeasures") or []
    first = next((o for o in oms if o.get("type") == "PRIMARY"), None)
    more = []
    for o in oms:
        rows = [[m.get("value") for m in k.get("measurements") or []] for c in o.get("classes") or []
                for k in c.get("categories") or []]
        if o is not first and any(len(v) > 1 and all(x in nums for x in v) and any("." in x or len(x) > 1 for x in v) for v in rows):
            more.append(o)
    if more:
        out["otherResultsTheRecordCites"] = more
    named = {}
    for n in sorted(set(re.findall(r"NCT\d{8}", text)) - {rec["source"]["record_id"]}):
        if n in others:
            e = ctgov_entry(others[n])
            named[n] = {k: e[k] for k in ("briefTitle", "briefSummary", "whyStopped", "designInfo", "firstPrimaryResult") if k in e}
    if named:
        out["otherTrialsTheRecordNames"] = named
    return out


def beyond_results(rec: dict, st: dict, papers: dict) -> dict:
    """The other two places a record of a finished trial draws on (24 Dec 2026, the 217): the registry's harm table and
    participant flow, and the published paper. The abstract is what PubMed gives; numbers the packet cannot show, because
    they stand only in the paper's full text, are named, so the checker neither guesses nor holds them against the record."""
    out = {}
    text = rec["summary"] + " " + rec["outcome"]["description"] + " " + (rec.get("transferability") or {}).get("does_not_apply_when", "")
    nums = set(re.findall(r"\d+(?:\.\d+)?", text.replace(",", "")))
    ae = _get(st, "resultsSection", "adverseEventsModule") or {}
    if ae.get("eventGroups"):
        keep = ("id", "title", "deathsNumAffected", "deathsNumAtRisk", "seriousNumAffected", "seriousNumAtRisk",
                "otherNumAffected", "otherNumAtRisk")
        rows = [e for k in ("seriousEvents", "otherEvents") for e in ae.get(k) or []
                if sum(str(x.get("numAffected")) in nums for x in e.get("stats") or [] if x.get("numAffected")) >= 2
                and re.search(r"(?i)" + re.escape((e.get("term") or "~").split()[0].strip(",()")[:6]), text)]
        out["adverseEvents"] = {"timeFrame": ae.get("timeFrame"), "groups": [{k: g[k] for k in keep if k in g} for g in ae["eventGroups"]],
                                "eventsTheRecordNames": [{"term": e.get("term"), "stats": e.get("stats")} for e in rows][:12]}
    # a result cited by its p-value or its difference, not by its groups' values (NCT02585934 "0.2096")
    shown = [o.get("title") for o in cited(rec, st, {}).get("otherResultsTheRecordCites", [])]
    longs = {x for x in nums if len(x.replace(".", "").strip("0")) >= 3}
    oms = _get(st, "resultsSection", "outcomeMeasuresModule", "outcomeMeasures") or []
    first = next((o for o in oms if o.get("type") == "PRIMARY"), None)
    hits = [{"title": o.get("title"), "type": o.get("type"), "timeFrame": o.get("timeFrame"),
             "groups": [{"id": g.get("id"), "title": g.get("title")} for g in o.get("groups") or []],
             "analyses": [{k: an.get(k) for k in ("groupIds", "statisticalMethod", "pValue", "paramType", "paramValue",
                                                  "ciPctValue", "ciLowerLimit", "ciUpperLimit") if an.get(k) is not None}
                          for an in o.get("analyses") or []]}
            for o in oms if o is not first and o.get("title") not in shown and any(
                str(an.get(k) or "").lstrip("<>=- ") in longs for an in o.get("analyses") or [] for k in ("pValue", "paramValue"))]
    if hits:
        out["otherAnalysesTheRecordCites"] = hits
    flow = _get(st, "resultsSection", "participantFlowModule") or {}
    if flow.get("periods"):
        out["participantFlow"] = {"groups": [{"id": g.get("id"), "title": g.get("title")} for g in flow.get("groups") or []],
                                  "periods": [{"title": p.get("title"), "milestones": [
                                      {"type": m.get("type"), "achievements": m.get("achievements")} for m in p.get("milestones") or []
                                      if m.get("type") in ("STARTED", "COMPLETED")],
                                      "dropWithdraws": [d for d in p.get("dropWithdraws") or [] if "dverse" in (d.get("type") or "")]}
                                      for p in flow["periods"]]}
    if flow.get("preAssignmentDetails"):     # NCT02569398: the entry links its stop to a second trial only here
        out.setdefault("participantFlow", {})["preAssignmentDetails"] = flow["preAssignmentDetails"]
    crit = _get(st, "protocolSection", "eligibilityModule", "eligibilityCriteria")
    if crit:                                 # ten of the 24 Dec verdicts said who could join was not in the packet
        out["whoCouldJoin"] = crit[:3000] + (" [cut here]" if len(crit) > 3000 else "")
    entry = re.sub(r"\s+", " ", json.dumps(st, ensure_ascii=False))
    said = {}
    for q in re.findall(r'"([^"]{12,}?)"', text):       # NCT00762411: words quoted from the notes of another outcome
        k = entry.find(q.strip(" .,;"))
        if k >= 0:
            said[q] = entry[max(0, k - 160):k + len(q) + 160]
    if said:
        out["whereTheEntrySaysTheQuotedWords"] = said
    pmid = (re.search(r"/(\d+)/?$", (rec.get("links") or {}).get("report") or "") or [None, None])[1]
    if pmid and pmid in papers:
        a = papers[pmid]
        out["publishedPaper"] = {"pmid": pmid, "title": a.get("title"), "journal": (a.get("journal") or {}).get("title"),
                                 "year": (a.get("publication_date") or {}).get("year"), "abstract": a.get("abstract"),
                                 "notices": [n.get("citation") for n in a.get("notices") or []]}
        out["publishedPaper"] = {k: v for k, v in out["publishedPaper"].items() if v}
    return out


def not_visible(rec: dict, src: dict) -> list:
    """Numbers in the record's outcome that the packet does not show."""
    seen = set(re.findall(r"\d+(?:\.\d+)?", json.dumps(src, ensure_ascii=False).replace(",", "").replace("·", ".")))
    seen |= {x.lstrip("0") for x in seen} | {x.rstrip("0").rstrip(".") for x in seen if "." in x} | \
        {"0" + x for x in re.findall(r"(?<!\d)\.\d+", json.dumps(src, ensure_ascii=False).replace("·", "."))} | \
        {x for x in re.findall(r"(?<!\d)\.(\d+)", json.dumps(src, ensure_ascii=False).replace("·", "."))}
    text = re.sub(r"NCT\d+", "", rec["outcome"]["description"]).replace(",", "")
    return sorted({x for x in re.findall(r"\d+(?:\.\d+)?", text)
                   if x not in seen and x.lstrip("0") not in seen and x.rstrip("0").rstrip(".") not in seen})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--out-prefix", required=True)
    ap.add_argument("--batch", type=int, default=25)
    ap.add_argument("--studies")
    ap.add_argument("--forrt-source")
    ap.add_argument("--nullreg-repo")
    ap.add_argument("--papers", help="{PMID: PubMed's metadata with the abstract}, for written records that also rest on a paper")
    ap.add_argument("--seed", type=int, default=0, help="where in each batch a calibration item goes")
    ap.add_argument("--key", help="where to list the calibration items: keep it outside the folder the auditors read")
    a = ap.parse_args()
    picks = json.load(open(a.records))
    items = [(p["record"], True, p.get("batch")) if "calibration" in p else (p, False, None) for p in picks]
    wanted = {r["source"]["record_id"] for r, _, _ in items if r["source"]["name"].startswith("ClinicalTrials.gov")}
    wanted |= {n for r, _, _ in items if r.get("extraction") for n in re.findall(r"NCT\d{8}", json.dumps(r["outcome"]) +
               json.dumps(r["tested_on"]) + json.dumps(r.get("transferability")))}
    raw = {}
    ctgov = load_ctgov(a.studies, wanted, raw) if a.studies and wanted else {}
    fred = flora = {}
    if a.forrt_source:
        fred = {r["effect_uid"]: r for r in read_csv(os.path.join(a.forrt_source, "fred", "fred.csv"))}
        fp = os.path.join(a.forrt_source, "flora", "flora.csv")
        flora = {r["id"]: r for r in read_csv(fp)} if os.path.exists(fp) else {}
    nullreg = load_nullreg(a.nullreg_repo) if a.nullreg_repo else {}
    plain = [(r, False) for r, c, _ in items if not c]
    calib = [(r, b) for r, c, b in items if c]
    papers = json.load(open(a.papers)) if a.papers else {}
    batches = [plain[i:i + a.batch] for i in range(0, len(plain), a.batch)]
    rnd = random.Random(a.seed)
    key = {}
    for rec, b in calib:
        bi = b if b is not None else rnd.randrange(len(batches))
        pos = rnd.randrange(len(batches[bi]) + 1)
        batches[bi].insert(pos, (rec, True))
        key.setdefault(f"{a.out_prefix}{bi + 1}", []).append(rec["id"])
    missing = 0
    for i, bt in enumerate(batches, 1):
        packets = []
        for rec, _ in bt:
            src = source_of(rec, ctgov, fred, flora, nullreg)
            missing += isinstance(src, dict) and "missing" in src
            if rec.get("extraction") and rec["source"].get("record_id") in raw and isinstance(src, dict):
                src = {**src, **cited(rec, raw[rec["source"]["record_id"]], raw)}
                if papers:
                    src.update(beyond_results(rec, raw[rec["source"]["record_id"]], papers))
                    whole = raw[rec["source"]["record_id"]]
                    unseen = not_visible(rec, src)
                    paper_only = not_visible(rec, {"packet": src, "entry": whole})
                    if [x for x in unseen if x not in paper_only]:
                        src["elsewhereInTheEntry"] = ("Code found these numbers of the record in parts of the registry entry this "
                                                      "packet leaves out: " + ", ".join(x for x in unseen if x not in paper_only))
                    if paper_only and "publishedPaper" in src:
                        src["notInThisPacket"] = ("These numbers of the record are not in the entry or the abstract; "
                                                  "they come from the paper's full text, which is not in the packet. Do not flag "
                                                  "them for that alone: " + ", ".join(paper_only))
                    elif paper_only:
                        print("in neither the entry nor a paper:", rec["source"]["record_id"], paper_only)
            packets.append({"record": rec, "source": src})
        json.dump(packets, open(f"{a.out_prefix}{i}.json", "w"), indent=1, ensure_ascii=False)
        # round 3 (round-2 process finding): reading 1 is of the first line alone, so the first lines come in a file of their
        # own, read before the packets (two round-2 auditors could not keep reading 1 blind)
        json.dump([{"id": p["record"]["id"], "summary": p["record"]["summary"]} for p in packets],
                  open(f"{a.out_prefix}{i}_summaries.json", "w"), indent=1, ensure_ascii=False)
        print(f"{a.out_prefix}{i}.json", len(packets))
    json.dump(key, open(a.key or f"{a.out_prefix}_key.json", "w"), indent=1)
    print("packets without a source entry:", missing)


if __name__ == "__main__":
    main()
