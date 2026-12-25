"""Leads for the Alzheimer's library outside ClinicalTrials.gov (24 Dec 2026): what PubMed and the ISRCTN registry list.

Leads only: titles, abstracts and licence fields, read before any record is written. Both are the sources' own public
interfaces, asked one request at a time. Nothing fetched is committed in the clear."""
import json, re, sys, time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

UA = {"User-Agent": "DeepFind pipeline (https://deepfind.com)"}
ISRCTN = "https://www.isrctn.com/api/query/format/default"
NEG = ["no significant", "not significant", "not significantly", "no difference", "did not differ", "did not improve", "did not reduce",
       "did not slow", "did not show", "did not affect", "did not alter", "did not support", "did not replicate", "does not", "no effect",
       "no evidence", "no benefit", "no association", "not associated", "failed to", "fails to", "ineffective", "futility",
       "null results", "negative results", "unable to replicate", "no improvement", "without effect"]


def get(url, params):
    for i in range(3):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=45)
            if r.status_code == 200:
                return r
            print(url, r.status_code, file=sys.stderr)
        except requests.RequestException as e:
            print(type(e).__name__, file=sys.stderr)
        time.sleep(10 * (i + 1))
    raise SystemExit(f"gave up: {url}")


EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
SAID_PM = "(" + " OR ".join(f'"{x}"[Title/Abstract]' for x in NEG) + ")"
PUBMED = {
    "open": f'alzheimer[Title/Abstract] AND "pubmed pmc open access"[filter] AND {SAID_PM}',
    "trials": f"alzheimer[Title/Abstract] AND {SAID_PM} AND (randomized controlled trial[Publication Type] OR clinical trial[Publication Type])",
    "other_registers": "alzheimer[Title/Abstract] AND (ISRCTN[All Fields] OR ACTRN[All Fields] OR ChiCTR[All Fields] OR DRKS[All Fields] "
                       "OR IRCT[All Fields] OR CTRI[All Fields])",
    "preprints": f"alzheimer[Title/Abstract] AND preprint[Publication Type] AND {SAID_PM}",
}


def words(e):
    return re.sub(r"\s+", " ", "".join(e.itertext())).strip() if e is not None else ""


def pubmed(query):
    """every article a query finds: IDs year by year (PubMed gives at most 9,999 at once), then records 200 at a time"""
    ids = []
    for a, b in [(1980, 2012), (2013, 2017), (2018, 2020), (2021, 2022), (2023, 2024), (2025, 2027)]:
        d = post("esearch.fcgi", {"db": "pubmed", "term": query, "retmax": 9999, "retmode": "json", "datetype": "pdat",
                                  "mindate": a, "maxdate": b}).json()["esearchresult"]
        if int(d["count"]) > 9999:
            raise SystemExit(f"more than 9,999 in {a} to {b}")
        ids += d["idlist"]
    return list(dict.fromkeys(ids))


def post(path, data):
    for i in range(6):
        try:
            r = requests.post(EUTILS + path, data={**data, "tool": "deepfind-pipeline"}, headers=UA, timeout=180)
            time.sleep(0.5)
            if r.status_code == 200:
                return r
            print(path, r.status_code, flush=True)
        except requests.RequestException as e:
            print(type(e).__name__, flush=True)
        time.sleep(8 * (i + 1))
    raise SystemExit(f"gave up: {path}")


def records(ids, to):
    out = []
    for i in range(0, len(ids), 200):
        root = ET.fromstring(post("efetch.fcgi", {"db": "pubmed", "id": ",".join(ids[i:i + 200]), "retmode": "xml"}).content)
        for a in root.iter("PubmedArticle"):
            art = a.find("MedlineCitation/Article")
            other = {x.get("IdType"): x.text for x in a.findall("PubmedData/ArticleIdList/ArticleId")}
            out.append({
                "pmid": a.findtext("MedlineCitation/PMID"), "pmcid": other.get("pmc"), "doi": other.get("doi"),
                "title": words(art.find("ArticleTitle")), "journal": art.findtext("Journal/Title"),
                "year": art.findtext("Journal/JournalIssue/PubDate/Year") or (art.findtext("Journal/JournalIssue/PubDate/MedlineDate") or "")[:4],
                "abstract": " ".join((x.get("Label") + ": " if x.get("Label") else "") + words(x) for x in art.findall("Abstract/AbstractText")),
                "types": [x.text for x in art.findall("PublicationTypeList/PublicationType")],
                "copyright": words(art.find("Abstract/CopyrightInformation")),
                "banks": [x.text for x in art.findall("DataBankList/DataBank/AccessionNumberList/AccessionNumber")],
                "linked": [(x.get("RefType"), x.findtext("PMID")) for x in a.findall("MedlineCitation/CommentsCorrectionsList/CommentsCorrections")
                           if x.get("RefType") in ("RetractionIn", "ErratumIn", "UpdateOf", "UpdateIn", "ExpressionOfConcernIn")],
            })
        if i % 2000 == 0:
            print(len(out), "of", len(ids), flush=True)
            to.write_text(json.dumps(out, ensure_ascii=False))
    to.write_text(json.dumps(out, ensure_ascii=False))


def main(to, only=""):
    """only="isrctn": the UK registry alone, when the rest is fetched already"""
    to = Path(to)
    to.mkdir(parents=True, exist_ok=True)
    log = {"retrieved": time.strftime("%Y-%m-%d"), "queries": PUBMED, "totals": {}}
    if only != "isrctn":
        from_pubmed(to, log)
    for w in ("alzheimer", "dementia", "mild cognitive impairment"):
        try:
            r = get(ISRCTN, {"q": w, "limit": 2000})
            (to / f"isrctn_{w.replace(' ', '_')}.xml").write_bytes(r.content)
            log["totals"]["isrctn " + w] = len(r.content)
        except SystemExit as e:                        # one source down is said, and does not lose the others
            log["totals"]["isrctn " + w] = str(e)
            break
        time.sleep(3)
    (to / "log.json").write_text(json.dumps(log, indent=1))
    print(json.dumps(log["totals"]), flush=True)


def from_pubmed(to, log):
    found = {k: pubmed(q) for k, q in PUBMED.items()}
    log["totals"].update({k: len(v) for k, v in found.items()})
    print(json.dumps(log["totals"]), flush=True)
    (to / "found.json").write_text(json.dumps(found))
    (to / "log.json").write_text(json.dumps(log, indent=1))
    records(list(dict.fromkeys(x for v in found.values() for x in v)), to / "pubmed.json")


if __name__ == "__main__":
    main(*sys.argv[1:3])
