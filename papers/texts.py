"""The open full text of chosen papers from PubMed Central (NCBI E-utilities), and the part of it a checker needs.

  python -m papers.texts IDS.txt OUTDIR        one PMC ID a line; writes OUTDIR/PMC….xml and log.json (run on GitHub)
  trim(xml) -> dict                            title, licence, abstract, body without introduction and references, tables,
                                               figure captions. Used by the review workspace to build packets.

Only papers whose record names an open licence are asked for (1 Jan 2027, the first paid check of records from papers).
"""
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
LIMIT = 90_000  # characters of body kept; a longer paper is cut at the end of its discussion, and says so
SKIP = re.compile(r"^(introduction|background|references|acknowledg|funding|author contributions?|competing interests?|"
                  r"conflicts? of interest|abbreviations|supplementary|supporting information|data availability|ethics|consent|"
                  r"availability of data|publisher|disclosure)", re.I)


def words(el) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip() if el is not None else ""


def table(el) -> str:
    rows = [" | ".join(words(c) for c in tr if c.tag in ("td", "th")) for tr in el.iter("tr")]
    return "\n".join([words(el.find("label")), words(el.find("caption"))] + [r for r in rows if r.strip(" |")]
                     + [words(f) for f in el.iter("table-wrap-foot")]).strip()


def section(el, depth=0) -> str:
    title = words(el.find("title"))
    if depth == 0 and SKIP.match(re.sub(r"^[\d.\s]+", "", title)):
        return ""
    out = [title]
    for c in el:
        if c.tag == "sec":
            out.append(section(c, depth + 1))
        elif c.tag in ("p", "list", "disp-quote", "boxed-text"):
            out.append(words(c))
    return "\n".join(x for x in out if x)


def trim(xml: bytes, limit: int = LIMIT) -> dict:
    a = ET.fromstring(xml)
    a = a if a.tag == "article" else a.find(".//article")
    for x in list(a.iter("sub-article")) + list(a.iter("response")):
        x.clear()
    meta, body = a.find("front/article-meta"), a.find("body")
    out = {"kind": "paper", "title": words(meta.find("title-group/article-title")),
           "abstract": " ".join(words(x) for x in meta.findall("abstract") if x.get("abstract-type") in (None, "structured")),
           "text": "", "tables": [], "figure_captions": []}
    if body is not None:
        tables = [table(t) for t in a.iter("table-wrap")]
        figs = [(words(f.find("label")) + " " + words(f.find("caption"))).strip() for f in a.iter("fig")]
        for parent in list(a.iter()):
            for c in list(parent):
                if c.tag in ("table-wrap", "fig", "fig-group", "table-wrap-group", "supplementary-material"):
                    parent.remove(c)
        secs = [section(s) for s in body.findall("sec")] or [words(body)]
        loose = "\n".join(words(p) for p in body.findall("p")) if body.findall("sec") else ""
        text = "\n\n".join(x for x in [loose] + secs if x)
        out["text"] = text if len(text) <= limit else text[:limit] + " [cut]"
        room = 30_000
        for t in tables:
            out["tables"].append(t[:room] + (" [cut]" if len(t) > room else "")) if room > 0 else None
            room -= len(t)
        out["figure_captions"] = [f[:1500] for f in figs]
    lic = meta.find("permissions/license")
    out["licence"] = " ".join(filter(None, [next((v for k, v in (lic.attrib if lic is not None else {}).items() if k.endswith("href")), None),
                                            words(lic)[:300]])) if lic is not None else ""
    return out


def fetch(ids: list) -> bytes:
    import requests
    for i in range(6):
        try:
            r = requests.post(EFETCH, data={"db": "pmc", "id": ",".join(x[3:] for x in ids), "retmode": "xml", "tool": "deepfind-pipeline"},
                              timeout=180)
            if r.status_code == 200:
                return r.content
            print("efetch", r.status_code, flush=True)
        except requests.RequestException as e:
            print(type(e).__name__, flush=True)
        time.sleep(8 * (i + 1))
    raise SystemExit("gave up: efetch")


def main(ids: str, to: str) -> None:
    to = Path(to)
    to.mkdir(parents=True, exist_ok=True)
    want = [x for x in Path(ids).read_text().split() if re.fullmatch(r"PMC\d+", x)]
    got = []
    for i in range(0, len(want), 10):
        for a in ET.fromstring(fetch(want[i:i + 10])).iter("article"):
            n = next((x.text for x in a.iter("article-id") if x.get("pub-id-type") in ("pmc", "pmcid", "pmcaid")), None)
            if n:
                n = n if n.startswith("PMC") else "PMC" + n
                (to / f"{n}.xml").write_bytes(ET.tostring(a, encoding="utf-8"))
                got.append(n)
        print(len(got), "of", min(i + 10, len(want)), flush=True)
        time.sleep(1)
    (to / "log.json").write_text(json.dumps({"retrieved": time.strftime("%Y-%m-%d"), "asked": len(want), "got": len(got),
                                             "missing": sorted(set(want) - set(got))}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
