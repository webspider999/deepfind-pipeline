"""Downloads the registry's list of Alzheimer's trials for review/scope_check.py: python -I review/scope_fetch.py out.json"""
import json
import sys
import time
import urllib.parse
import urllib.request

FIELDS = "NCTId,BriefTitle,OfficialTitle,OverallStatus,WhyStopped,StudyType,Condition,Keyword,BriefSummary"


def fetch(params):
    out, token = [], None
    while True:
        q = {**params, "fields": FIELDS, "pageSize": 1000, **({"pageToken": token} if token else {})}
        for attempt in range(5):
            try:
                with urllib.request.urlopen("https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode(q), timeout=90) as r:
                    d = json.load(r)
                break
            except OSError:
                if attempt == 4:
                    raise
                time.sleep(5 * (attempt + 1))
        out += d["studies"]
        token = d.get("nextPageToken")
        if not token:
            return out
        time.sleep(1)


if __name__ == "__main__":
    seen = {}
    for key in ("query.cond", "query.term"):
        for s in fetch({key: "Alzheimer"}):
            seen[s["protocolSection"]["identificationModule"]["nctId"]] = s
    if len(seen) < 4000:
        sys.exit(f"refused: only {len(seen)} trials came back; 4,402 did on 28 Dec 2026")
    json.dump(list(seen.values()), open(sys.argv[1], "w"))
    print(len(seen), "trials")
