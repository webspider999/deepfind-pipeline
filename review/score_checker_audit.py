"""Score a checker run against a reader audit's verdicts (15 Dec 2026, FORRT checker test).

  python -I review/score_checker_audit.py --answers answers_forrt.json --result results_claude-opus-5-5.json

`answers_forrt.json` (kept outside the repository, with the packets key) holds {"order": [[keys of packets_t1], [..t2], [..t3]],
"answers": {key: verdict}}, keys "<audit>:<draft ID>". The checker keeps packet order, so records read in two audits (the same
draft ID under two mapper versions) are matched by position. A record counted against is caught when the checker says
anything but `ok`; a pass is what matters for the gate: no record an auditor judged misleading or wrong may pass.
"""
import argparse
import collections
import json

V = ["ok", "unclear", "misleading", "wrong"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers", required=True)
    ap.add_argument("--result", required=True)
    a = ap.parse_args()
    k = json.load(open(a.answers))
    keys = [x for part in k["order"] for x in part]
    res = json.load(open(a.result))
    if len(res) != len(keys):
        raise SystemExit(f"{len(res)} results for {len(keys)} packets")
    m = collections.Counter()
    for key, r in zip(keys, res):
        if key.split(":", 1)[1] != r["id"]:
            raise SystemExit(f"order mismatch at {key}: {r['id']}")
        m[(k["answers"][key], (r.get("verdict") or "").lower())] += 1
    print("auditor \\ checker", *V, "other")
    for t in V:
        print(t, *[m[(t, g)] for g in V], sum(n for (tt, g), n in m.items() if tt == t and g not in V))
    bad = sum(n for (t, g), n in m.items() if t in ("misleading", "wrong"))
    passed_bad = sum(n for (t, g), n in m.items() if t in ("misleading", "wrong") and g == "ok")
    ok = sum(n for (t, g), n in m.items() if t == "ok")
    strong = sum(n for (t, g), n in m.items() if t == "ok" and g in ("misleading", "wrong"))
    print(f"misleading or wrong passed: {passed_bad} of {bad}; auditors' ok flagged misleading or wrong: {strong} of {ok}")
    return 1 if passed_bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
