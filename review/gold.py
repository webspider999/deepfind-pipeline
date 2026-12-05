"""Gate on the gold set: re-maps every gold trial from its fetched registry entry and fails on any broken expectation.

Every finding goes in at once (Web, 3 Dec 2026: "all the loops are never forgotten"). An item still to fix is
`"status": "open"`: it is checked and reported on every run but does not fail it; the commit that fixes it sets it to
"fixed" (the default), and from then on a break fails the run. An open item that already holds is reported so it is
marked fixed.

  python -I review/gold.py --repo . --gold review/gold-ctgov.json --remap <remap.json from review/remap.py>
"""
import argparse
import json
import sys


KNOWN = {"held", "skipped", "claim_has", "summary_has", "claim_lacks", "summary_lacks", "outcome_lacks", "outcome_has",
         "counts", "not_counts"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", required=True)
    ap.add_argument("--remap", required=True)
    ap.add_argument("--quiet", action="store_true", help="name the trial and the expectation only, never record text (public logs)")
    ap.add_argument("--allow-missing", action="store_true", help="a run with --limit maps only some trials")
    a = ap.parse_args()
    gold = json.load(open(a.gold))["items"]
    unknown = sorted({f"{g['nct']}: {k}" for g in gold for k in g["expect"] if k not in KNOWN})
    if unknown:  # L-audit-13 class: a check that reads nothing passes everything
        sys.exit("gold items with expectations gold.py does not check: " + ", ".join(unknown))
    d = json.load(open(a.remap))
    bad = missing = 0
    still_open, now_holds = [], []
    for g in gold:
        if a.allow_missing and g["nct"] not in d:
            missing += 1
            continue
        rec, why = d.get(g["nct"], (None, "not fetched"))
        ok = True
        for k, v in g["expect"].items():
            if k == "held":
                ok &= rec is None and bool(why) and why.startswith("held for review") and v in why
            elif k == "skipped":
                ok &= rec is None and bool(why) and not why.startswith("held for review")
            elif k == "claim_has":
                ok &= bool(rec) and v in rec["claim"]
            elif k == "summary_has":
                ok &= bool(rec) and v in rec["summary"]
            elif k == "claim_lacks":
                ok &= rec is None or v not in rec["claim"]
            elif k == "summary_lacks":  # round 4: what a record must never say again (Web, 3 Dec 2026)
                ok &= rec is None or v not in rec["summary"]
            elif k == "outcome_lacks":
                ok &= rec is None or v not in rec["outcome"]["description"]
            elif k == "outcome_has":
                ok &= bool(rec) and v in rec["outcome"]["description"]
            elif k == "counts":
                ok &= bool(rec) and rec["counts_against_claim"] == v
            elif k == "not_counts":
                ok &= rec is None or rec["counts_against_claim"] != v
        if g.get("status") == "open":
            (now_holds if ok else still_open).append(g["nct"])
            continue
        if not ok:
            bad += 1
            print("BROKEN", g["nct"], g["lesson"], g["expect"], *(() if a.quiet else ("|", (rec["claim"][:120] if rec else why[:120]))))
    fixed = len(gold) - missing - len(still_open) - len(now_holds)
    print(f"{fixed - bad} of {fixed} gold expectations hold"
          + (f" ({missing} trials not in this run)" if missing else ""))
    print(f"open findings: {len(still_open)} still to fix" + (f"; {len(now_holds)} now hold, mark them fixed: "
          + ", ".join(now_holds) if now_holds else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
