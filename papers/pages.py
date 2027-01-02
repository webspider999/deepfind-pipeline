"""The named pages a few drafts rest on (2 Jan 2027: ten results pages of the EU Clinical Trials Register, four medicine pages
of the European Medicines Agency), each fetched once, with a pause, for the gate's packets. Not a crawler: only the pages in
papers/pages.txt, at most 20, and none that the site's robots.txt closes. Prints IDs and sizes only.

  python -m papers.pages papers/pages.txt data/gate-texts/pages.json
"""
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

UA = "DeepFind record check (hello@deepfind.com)"
MOST, PAUSE = 20, 20


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def text_of(page):
    """the page's words, a table row to a line, its cells split by ' | '"""
    page = re.sub(r"(?is)<(script|style|nav|header|footer|noscript)\b.*?</\1>", " ", page)
    page = re.sub(r"(?i)</t[dh]>\s*<t[dh]\b[^>]*>", " | ", page)
    page = re.sub(r"(?i)<(br|/p|/div|/tr|/li|/h\d|/table)\b[^>]*>", "\n", page)
    page = html.unescape(re.sub(r"<[^>]+>", " ", page))
    lines = (re.sub(r"[ \t\xa0]+", " ", x).strip(" |") for x in page.split("\n"))
    return "\n".join(x for x in lines if x)


def allowed(robots, url):
    p = urllib.robotparser.RobotFileParser()
    p.parse(robots.splitlines())
    return p.can_fetch(UA, url)


def main(src, out):
    rows = [x.rstrip("\n").split("\t") for x in open(src) if x.strip()]
    if len(rows) > MOST:
        sys.exit(f"refused: {len(rows)} pages; this fetches at most {MOST} named ones")
    robots, got = {}, {}
    for i, url in rows:
        host = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(url))
        if host not in robots:
            try:
                robots[host] = get(host + "/robots.txt")
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    sys.exit(f"stopped: {host}/robots.txt answered {e.code}")
                robots[host] = ""
        if not allowed(robots[host], url):
            print(i, "closed by robots.txt: not fetched")
            continue
        try:
            t = text_of(get(url))
        except urllib.error.HTTPError as e:
            print(i, "answered", e.code, "- not tried again")
            continue
        got[i] = {"url": url, "text": t}
        print(i, len(t), "characters")
        time.sleep(PAUSE)
    json.dump(got, open(out, "w"), ensure_ascii=False)


if __name__ == "__main__":
    main(*sys.argv[1:3])
