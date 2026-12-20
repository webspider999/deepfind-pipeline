"""What the search and the connector read beside each issued ClinicalTrials.gov record, from its registry entry
(release gate of 21 Dec 2026, A2, B3 and B4): other names, MeSH headings for interventions, and the trial's arms.

Live tests, 20 Dec 2026: "Nexavar" listed nothing although sorafenib trials are issued (the registry lists Nexavar as
sorafenib's other name); "ancrod acute ischemic stroke" listed nothing because the ancrod trials file their condition
as "Stroke" (the registry's MeSH heading for acute ischemic stroke sits under it); "type 2 diabetes" missed TAK-559
with metformin, filed under "Diabetes Mellitus" though its title says type 2. A record carries none of these names; the
registry entry does. This writes them into one file of the store, beside the records, so that the site's search reads
only what the store holds (L-search-16: every name table is closed over the store).

  python -m ctgov.names --studies studies.jsonl.gz --store deepfind-records --run 48827860566 --out registry/clinicaltrials-gov.json

For each issued, active ClinicalTrials.gov record, from the entry of its trial (source.record_id):
  interventions      for each intervention the record's method line names, the registry's other names for it, kept
                     only when they read as a name (at most six words, no "placebo", "sham", "arm", "group" or
                     "control"); the site's search says whether that intervention is the treatment tested or one given
                     beside it
  intervention_mesh  the registry's MeSH headings for its interventions (derivedSection.interventionBrowseModule.meshes)
  arms               the trial's arm groups as the registry lists them: label, type and the interventions each got.
                     A record lists the interventions, not which group got what; blind-graded answers (pipeline run
                     50680307423) named "metformin alone" for TAK-559 trials, true in the registry (NCT00762957's
                     "Metformin QD" arm) but in nothing the model was given. The connector now shows the arms.
Nothing here is DeepFind's judgment: each name is the registry's, and the file says which entries it was read from.
Condition headings are left out: the registry maps them automatically, and some do not fit the trial (NCT00762957, a
type 2 diabetes trial, carries "Diabetes Mellitus, Lipoatrophic"). The search reads a condition from the record's own
conditions and its trial's title instead.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys

NOT_A_NAME = re.compile(r"(?i)\b(placebo|sham|arm|group|control|cohort|vehicle|standard of care|usual care)\b")


def name_like(s: str) -> bool:
    s = (s or "").strip()
    return bool(s) and len(s.split()) <= 6 and not NOT_A_NAME.search(s) and len(s) <= 80


def tested_names(record: dict) -> list[str]:
    """The interventions the record names, as its method line lists them ("Interventions: A (drug); B (drug)")."""
    m = re.search(r"Interventions: (.*)$", (record.get("method") or {}).get("description", ""))
    if not m:
        return []
    return [re.sub(r"\s*\((?:drug|biological|device|procedure|behavioral|radiation|dietary supplement|genetic|"
                   r"combination product|diagnostic test|other)\)\s*$", "", p, flags=re.I).strip()
            for p in m.group(1).split("; ")]


def entry_names(study: dict, record: dict) -> dict:
    ps, ds = study.get("protocolSection", {}), study.get("derivedSection", {})
    named = {n.casefold() for n in tested_names(record)}
    ivs = []
    for iv in ps.get("armsInterventionsModule", {}).get("interventions", []) or []:
        if named and (iv.get("name") or "").casefold() not in named:
            continue
        if NOT_A_NAME.search(iv.get("name") or ""):
            continue
        other = sorted({o.strip() for o in iv.get("otherNames") or [] if name_like(o)}, key=str.casefold)
        if other:
            ivs.append({"intervention": iv["name"], "other_names": other})
    arms = [{"label": a.get("label", ""), "type": (a.get("type") or "").replace("_", " ").lower(),
             "interventions": [re.sub(r"^[A-Za-z ]+: ", "", n) for n in a.get("interventionNames") or []]}
            for a in ps.get("armsInterventionsModule", {}).get("armGroups", []) or [] if a.get("label")]
    mesh = lambda mod, key: [{"id": "MeSH:" + x["id"], "term": x["term"]}
                             for x in (ds.get(mod) or {}).get(key) or [] if x.get("id") and x.get("term")]
    return {"nct": record["source"]["record_id"],
            "interventions": ivs,
            "intervention_mesh": mesh("interventionBrowseModule", "meshes"),
            "arms": arms}


def issued_trials(store: str) -> dict:
    out = {}
    for root, _, files in os.walk(os.path.join(store, "records")):
        for f in files:
            if f.endswith(".json"):
                r = json.load(open(os.path.join(root, f), encoding="utf-8"))
                if r["source"]["name"] == "ClinicalTrials.gov" and r.get("status", "active") == "active":
                    out[r["source"]["record_id"]] = r
    return out


def build(studies: str, store: str, run: str, retrieved: str) -> dict:
    want = issued_trials(store)
    found = {}
    with gzip.open(studies, "rt", encoding="utf-8") as f:
        for line in f:
            s = json.loads(line)
            nct = s.get("protocolSection", {}).get("identificationModule", {}).get("nctId")
            if nct in want:
                found[want[nct]["id"]] = entry_names(s, want[nct])
    missing = sorted(want[n]["id"] for n in want if want[n]["id"] not in found)
    if missing:
        sys.exit(f"refused: {len(missing)} issued records have no entry in these studies, e.g. {missing[:3]}")
    return {"about": ("What DeepFind's search and connector read beside each issued ClinicalTrials.gov record, each the "
                      "registry's own words: the other names of the interventions the record names, the registry's MeSH "
                      "headings for its interventions, and the trial's arms as the registry lists them. It is not part "
                      "of any record. "
                      "Written by deepfind-pipeline ctgov/names.py; read by the site's search."),
            "source": {"name": "ClinicalTrials.gov", "entries_read": f"pipeline run {run}, retrieved {retrieved}",
                       "licence": ("ClinicalTrials.gov terms and conditions; MeSH headings are the U.S. National Library "
                                   "of Medicine's, as the registry gives them")},
            "records": dict(sorted(found.items()))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--studies", required=True)
    ap.add_argument("--store", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--retrieved", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    d = build(a.studies, a.store, a.run, a.retrieved)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"{len(d['records'])} records; {sum(bool(v['interventions']) for v in d['records'].values())} with other names")
    return 0


if __name__ == "__main__":
    sys.exit(main())
