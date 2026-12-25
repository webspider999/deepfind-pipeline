"""Leads from company filings with the US Securities and Exchange Commission (24 Dec 2026): Alzheimer's programmes that
missed, stopped or were dropped. The SEC says public filing content is free to access and reuse, and allows scripted access up
to 10 requests a second from a declared agent (sec.gov webmaster FAQ, Accessing EDGAR Data). This asks about 2 a second.

Leads only: the passages around the words, read before any record is written."""
import html, json, re, sys, time
from pathlib import Path

import requests

UA = {"User-Agent": "DeepFind (https://deepfind.com) 273609198+webspider999@users.noreply.github.com"}
FTS = "https://efts.sec.gov/LATEST/search-index"
SAID = ["did not meet", "failed to meet", "did not achieve", "not statistically significant", "futility", "discontinue development",
        "discontinued development", "terminated the trial", "clinical hold", "did not demonstrate"]
AD = re.compile(r"alzheimer", re.I)
NEG = re.compile(r"did not (meet|achieve|demonstrate|show|reach|separate|differ|improve)|fail(ed|ure) to|not (reach|statistically significant)"
                 r"|futil|discontinu|terminat|clinical hold|ceas(e|ed) development|no (significant )?(benefit|difference|improvement|effect)"
                 r"|halt(ed)?|unsuccessful|lack of efficacy", re.I)


def get(url, params=None):
    for i in range(5):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=60)
            time.sleep(0.5)
            if r.status_code == 200:
                return r
            if r.status_code in (403, 404):
                print(r.status_code, r.url[:140], flush=True)
                return None
        except requests.RequestException as e:
            print(type(e).__name__, flush=True)
        time.sleep(5 * (i + 1))
    return None


def text(h):
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", h))).strip()


def passages(t, width=700):
    """the stretches that hold both the disease and a word of failure"""
    out, last = [], -1
    for m in NEG.finditer(t):
        a, b = max(0, m.start() - width), min(len(t), m.end() + width)
        if a < last:
            continue
        if AD.search(t[a:b]):
            out.append(t[a:b])
            last = b
        if len(out) >= 12:
            break
    return out


def main(to):
    to = Path(to)
    to.mkdir(parents=True, exist_ok=True)
    hits, totals = {}, {}
    # press releases and current reports (8-K, 6-K): where a failure is first told; one search for each year and phrase
    for year in range(2001, 2027):
        for s in SAID:
            q = f'"Alzheimer\'s disease" "{s}"'
            r = get(FTS, {"q": q, "forms": "8-K,6-K", "dateRange": "custom", "startdt": f"{year}-01-01", "enddt": f"{year}-12-31"})
            if r is None:
                continue
            d = r.json().get("hits", {})
            totals[f"{year} {s}"] = (d.get("total") or {}).get("value")
            for h in d.get("hits", []):
                src = h["_source"]
                hits.setdefault(h["_id"], {"names": src.get("display_names"), "date": src.get("file_date"), "form": src.get("form"),
                                           "type": src.get("file_type"), "ciks": src.get("ciks"), "adsh": src.get("adsh"), "by": []})["by"].append(s)
        print(year, len(hits), flush=True)
    rows = []
    for i, (k, v) in enumerate(sorted(hits.items(), key=lambda x: x[1]["date"] or "")):
        adsh, name = k.split(":", 1)
        url = f"https://www.sec.gov/Archives/edgar/data/{int(v['ciks'][0])}/{adsh.replace('-', '')}/{name}"
        r = get(url)
        if r is not None:
            t = text(r.text)
            p = passages(t)
            if p:
                rows.append({**v, "url": url, "opening": t[:900], "passages": p, "length": len(t)})
        if i % 200 == 0:
            print(i, "of", len(hits), "kept", len(rows), flush=True)
            (to / "sec.json").write_text(json.dumps(rows, ensure_ascii=False))
        if i > 4500:
            break
    (to / "sec.json").write_text(json.dumps(rows, ensure_ascii=False))
    (to / "sec_log.json").write_text(json.dumps({"retrieved": time.strftime("%Y-%m-%d"), "found": len(hits), "kept": len(rows), "totals": totals}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
