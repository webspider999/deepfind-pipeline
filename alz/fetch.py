"""Leads for the Alzheimer's library outside ClinicalTrials.gov (24 Dec 2026): what Europe PMC and the ISRCTN registry list.

Leads only: titles, abstracts and licence fields, read before any record is written. Both are the sources' own public
interfaces, asked one request at a time. Nothing fetched is committed in the clear."""
import json, sys, time
from pathlib import Path

import requests

UA = {"User-Agent": "DeepFind pipeline (https://deepfind.com)"}
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
ISRCTN = "https://www.isrctn.com/api/query/format/default"
NEG = ["no significant", "not significant", "not significantly", "no difference", "did not differ", "did not improve", "did not reduce",
       "did not slow", "did not show", "did not affect", "did not alter", "did not support", "did not replicate", "does not", "no effect",
       "no evidence", "no benefit", "no association", "not associated", "failed to", "fails to", "ineffective", "futility",
       "null results", "negative results", "unable to replicate", "no improvement", "without effect"]
AD = '(TITLE:"alzheimer" OR TITLE:"alzheimer\'s" OR ABSTRACT:"alzheimer" OR ABSTRACT:"alzheimer\'s")'
SAID = "(" + " OR ".join(f'ABSTRACT:"{x}" OR TITLE:"{x}"' for x in NEG) + ")"
QUERIES = {
    "open": f"{AD} AND {SAID} AND OPEN_ACCESS:Y",
    "trials_not_open": f'{AD} AND {SAID} AND OPEN_ACCESS:N AND (PUB_TYPE:"randomized controlled trial" OR PUB_TYPE:"clinical trial")',
    "preprints": f"{AD} AND {SAID} AND SRC:PPR",
}
KEEP = ("id", "source", "pmid", "pmcid", "doi", "title", "authorString", "pubYear", "abstractText", "isOpenAccess", "license",
        "firstPublicationDate", "pubTypeList", "commentCorrectionList", "language")


def get(url, params):
    for i in range(6):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=120)
            if r.status_code == 200:
                return r
            print(url, r.status_code, file=sys.stderr)
        except requests.RequestException as e:
            print(type(e).__name__, file=sys.stderr)
        time.sleep(10 * (i + 1))
    raise SystemExit(f"gave up: {url}")


def epmc(query, most=40000):
    out, mark, total = [], "*", None
    while len(out) < most:
        d = get(EPMC, {"query": query, "format": "json", "resultType": "core", "pageSize": 100, "cursorMark": mark}).json()
        total = d["hitCount"]
        rows = d.get("resultList", {}).get("result", [])
        for x in rows:
            y = {k: x[k] for k in KEEP if k in x}
            y["journal"] = ((x.get("journalInfo") or {}).get("journal") or {}).get("title")
            out.append(y)
        nxt = d.get("nextCursorMark")
        if len(out) % 1000 < 100:
            print(len(out), "of", total, flush=True)
        if not rows or not nxt or nxt == mark:
            break
        mark = nxt
        time.sleep(0.7)
    return total, out


def main(to):
    to = Path(to)
    to.mkdir(parents=True, exist_ok=True)
    log = {"retrieved": time.strftime("%Y-%m-%d"), "queries": QUERIES, "totals": {}}
    for w in ("alzheimer", "dementia", "mild cognitive impairment"):
        try:
            r = get(ISRCTN, {"q": w, "limit": 2000})
            (to / f"isrctn_{w.replace(' ', '_')}.xml").write_bytes(r.content)
            log["totals"]["isrctn " + w] = len(r.content)
        except SystemExit as e:                        # one source down is said, and does not lose the others
            log["totals"]["isrctn " + w] = str(e)
        time.sleep(5)
    for name, q in QUERIES.items():
        try:
            log["totals"][name], rows = epmc(q)
        except SystemExit as e:
            log["totals"][name] = str(e)
            continue
        (to / f"epmc_{name}.json").write_text(json.dumps(rows, ensure_ascii=False))
    (to / "log.json").write_text(json.dumps(log, indent=1))
    print(json.dumps(log["totals"]))


if __name__ == "__main__":
    main(sys.argv[1])
