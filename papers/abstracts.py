"""PubMed's abstract, title, journal, year and notices for each PMID, in the shape review/packets.py --papers reads.

    python -m papers.abstracts papers/pmids.txt data/gate-texts/abstracts.json

For trial records that also rest on a paper (1 Jan 2027). A PMID PubMed does not return stops the run.
"""
import json
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&retmode=xml&id="


def text(e) -> str:
    return " ".join("".join(e.itertext()).split()) if e is not None else ""


def read(xml: bytes) -> dict:
    out = {}
    for a in ET.fromstring(xml).iter("PubmedArticle"):
        m = a.find("MedlineCitation")
        parts = [(p.get("Label"), text(p)) for p in m.findall("Article/Abstract/AbstractText")]
        out[text(m.find("PMID"))] = {
            "title": text(m.find("Article/ArticleTitle")),
            "journal": {"title": text(m.find("Article/Journal/Title"))},
            "publication_date": {"year": (text(m.find("Article/Journal/JournalIssue/PubDate/Year"))
                                          or text(m.find("Article/Journal/JournalIssue/PubDate/MedlineDate"))[:4])},
            "abstract": "\n".join(f"{k}: {t}" if k else t for k, t in parts),
            "notices": [{"citation": c.get("RefType") + ": " + text(c.find("RefSource"))}
                        for c in m.findall("CommentsCorrectionsList/CommentsCorrections")
                        if c.get("RefType") in ("RetractionIn", "ErratumIn", "ExpressionOfConcernIn", "CorrectedandRepublishedIn")]}
    return out


def main(ids: str, dest: str) -> None:
    want = open(ids).read().split()
    got = {}
    for i in range(0, len(want), 100):
        for n in range(5):
            try:
                got.update(read(urllib.request.urlopen(URL + ",".join(want[i:i + 100]), timeout=60).read()))
                break
            except OSError:
                if n == 4:
                    raise
                time.sleep(5 * (n + 1))
        time.sleep(1)
    lost = sorted(set(want) - set(got))
    if lost:
        sys.exit(f"PubMed returned nothing for {lost}")
    json.dump(got, open(dest, "w"), ensure_ascii=False)
    print(len(got), "abstracts;", sum(not v["abstract"] for v in got.values()), "without text;",
          sum(bool(v["notices"]) for v in got.values()), "with a notice")


if __name__ == "__main__":
    main(*sys.argv[1:3])
