"""Score checkers on a test set with known answers (loop run 1, round 4, 3 Dec 2026).

  python -I review/score_checker.py --records test5_records.json --answers answers.json \
      --result "session agents" result_t1.json result_t2.json result_t3.json --result haiku results_claude-haiku-5-5.json ...

`answers.json` maps each source ID to "clean", "bad (...): <what is wrong>" or "disputed: <why>" (left out of the score).
A bad record is caught when the checker's verdict is anything but `ok`; a clean record is a false alarm when it is not
`ok`, and a strong false alarm when it is `misleading` or `wrong` (an `unclear` on a clean record is a wording call).
Records a checker did not answer (cap reached, error, unparsed) are counted apart, never as caught.
"""
import argparse
import json

VERDICTS = {"ok", "misleading", "wrong", "unclear"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--answers", required=True)
    ap.add_argument("--result", nargs="+", action="append", required=True, metavar=("NAME", "FILE"))
    a = ap.parse_args()
    sid = {r["id"]: r["source"]["record_id"] for r in json.load(open(a.records))}
    ans = json.load(open(a.answers))
    table = {}
    for name, *files in a.result:
        got = {}
        for f in files:
            for x in json.load(open(f)):
                got[sid.get(x.get("id"), x.get("source_id"))] = (x.get("verdict") or "").strip().lower()
        bad = [s for s, v in ans.items() if v.startswith("bad")]
        clean = [s for s, v in ans.items() if v == "clean"]
        caught = [s for s in bad if got.get(s) in VERDICTS - {"ok"}]
        missed = [s for s in bad if got.get(s) == "ok"]
        alarms = [s for s in clean if got.get(s) in VERDICTS - {"ok"}]
        strong = [s for s in clean if got.get(s) in ("misleading", "wrong")]
        none = [s for s in ans if got.get(s) not in VERDICTS and not ans[s].startswith("disputed")]
        table[name] = got
        print(f"{name}: caught {len(caught)} of {len(bad)} bad "
              f"(planted {sum(ans[s].startswith('bad (planted') for s in caught)} of {sum(ans[s].startswith('bad (planted') for s in bad)}, "
              f"natural {sum(ans[s].startswith('bad (natural') for s in caught)} of {sum(ans[s].startswith('bad (natural') for s in bad)}); "
              f"false alarms {len(alarms)} of {len(clean)} clean ({len(strong)} misleading or wrong); no answer {len(none)}")
        for s in missed:
            print(f"   missed  {s}: {ans[s]}")
        for s in alarms:
            print(f"   alarm   {s} ({got[s]})")
    print("\nper record: " + " | ".join(table))
    for s in sorted(ans, key=lambda s: (ans[s] == "clean", s)):
        print(f"  {s} {ans[s][:14]:14} " + " | ".join(table[n].get(s, '-') for n in table))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
