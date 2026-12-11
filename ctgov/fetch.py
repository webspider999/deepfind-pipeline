"""Fetch terminated and withdrawn trials from the ClinicalTrials.gov API v2.

  python -m ctgov.fetch --out work/studies.jsonl [--limit N]

Polite by design: one request at a time, a pause between pages, backoff on 429
and server errors, and a User-Agent that says who is asking.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import requests

API = "https://clinicaltrials.gov/api/v2/studies"
UA = "DeepFind-mapper/0.1 (+https://deepfind.com; negative results index)"
FIELDS = ",".join([
    "protocolSection.identificationModule",
    "protocolSection.statusModule",
    "protocolSection.conditionsModule",
    "protocolSection.descriptionModule.briefSummary",  # mapper 0.10: the registry's own summary, for readers and Kelp
    # mapper 0.13.4 (A-114): a stop reason may send the reader here ("See Detailed Description"); 83 trials did on 6 Dec
    "protocolSection.descriptionModule.detailedDescription",
    "protocolSection.designModule",
    "protocolSection.armsInterventionsModule",
    "protocolSection.outcomesModule",
    "protocolSection.referencesModule",
    "derivedSection.conditionBrowseModule",
    "derivedSection.interventionBrowseModule",
    "hasResults",
    "resultsSection.outcomeMeasuresModule",  # mapper 0.10: posted values of the first primary outcome
])


def get(params: dict, tries: int = 6) -> dict:
    wait = 5.0
    for attempt in range(tries):
        r = requests.get(API, params=params, headers={"User-Agent": UA}, timeout=120)
        if r.status_code == 200:
            return r.json()
        if r.status_code == 400 and "fields" in params:
            raise ValueError(f"API refused the field list: {r.text[:300]}")
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(wait)
            wait *= 2
            continue
        r.raise_for_status()
    raise RuntimeError(f"gave up after {tries} tries")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=0, help="stop after this many studies (0 = all)")
    ap.add_argument("--page-size", type=int, default=1000)
    ap.add_argument("--pause", type=float, default=1.5)
    a = ap.parse_args(argv)

    params = {
        "filter.overallStatus": "TERMINATED,WITHDRAWN",
        "pageSize": a.page_size,
        "countTotal": "true",
        "fields": FIELDS,
        "format": "json",
    }
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    n, total, token = 0, None, None
    with out.open("w", encoding="utf-8") as f:
        while True:
            if token:
                params["pageToken"] = token
            try:
                page = get(params)
            except ValueError:
                params.pop("fields")  # fall back to whole records
                page = get(params)
            total = total or page.get("totalCount")
            for study in page.get("studies", []):
                f.write(json.dumps(study, ensure_ascii=False) + "\n")
                n += 1
                if a.limit and n >= a.limit:
                    break
            token = page.get("nextPageToken")
            print(f"fetched {n} of {total}", file=sys.stderr)
            if not token or (a.limit and n >= a.limit):
                break
            time.sleep(a.pause)
    meta = {"api": API, "filter": params["filter.overallStatus"], "total_in_registry": total,
            "fetched": n, "retrieved": time.strftime("%Y-%m-%d", time.gmtime())}
    out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(json.dumps(meta))
    return 0


if __name__ == "__main__":
    sys.exit(main())
