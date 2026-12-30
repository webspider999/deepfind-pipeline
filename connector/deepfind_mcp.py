"""DeepFind as a connector (MCP server): what a researcher's AI calls before it tries something, and after it fails.

Tools
  deepfind_search(question, scope, limit)  has this been tried, and did it fail? Issued records, and DeepFind's records of
                                           its own build (drafts, never issued), ranked by BM25 over their words
  deepfind_get_record(id)                  one record in full, with any known problem the store lists for it
  deepfind_deposit(...)                    an agent deposits a failed attempt as a Negative Result Record (format 0.1):
                                           validated, checked, given a draft ID and held for review, never issued here
  deepfind_list_deposits(limit)            the deposits held so far, newest first

  DEEPFIND_STORE=<deepfind-records checkout> DEEPFIND_FORMAT=<negative-result-record checkout> \
  DEEPFIND_BUILD=<dir of DeepFind build-record .jsonl files> DEEPFIND_DEPOSITS=<dir for the deposit queue> \
  python3 -I connector/deepfind_mcp.py            (stdio; run by an MCP client)

Day 19, 19 Dec 2026 (Web: "create the plugin/connector ... and test how everything will work right here"). The box on
deepfind.com reads exact tested names; this reads the question's words, so an agent can ask in its own terms. The
deposit queue is local and private: a deposit is a draft until DeepFind's checks and a blind read clear it.
"""
import collections
import datetime
import glob
import importlib.util
import json
import math
import os
import re

from mcp.server.mcpserver import MCPServer   # mcp 2.x (FastMCP before)

STORE = os.environ.get("DEEPFIND_STORE", "")
FORMAT = os.environ.get("DEEPFIND_FORMAT", "")
BUILD = os.environ.get("DEEPFIND_BUILD", "")
DEPOSITS = os.environ.get("DEEPFIND_DEPOSITS", "")

# Draft running numbers for deposits through the connector: 9,450,000,000 up (9,41x to 9,44x are DeepFind's build records)
DEPOSIT_FROM = 9_450_000_000
# Numbers up to 99 were given out from 19 to 26 Dec 2026 by a queue that was lost with its workspace. A new or partly
# recovered queue must never give one of them to another finding, so numbering starts after them (L-store-2, 29 Dec 2026).
DEPOSIT_USED = 99
STOP = set("a an the of in on to for and or is are was were be by with as at it its this that from not no does do did "
           "has have been can could would will what which who how when why than then".split())
SECRET = re.compile(r"sk-ant-[\w-]{10,}|sk-[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
                    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[abp]-[\w-]{10,}")
NO_RECORD = ("No record matched. That does not mean it was never tried: DeepFind holds only what has been deposited or "
             "imported so far.")

mcp = MCPServer("deepfind", title="DeepFind", website_url="https://deepfind.com", instructions=(
    "DeepFind is a library of failed attempts. Before you try a treatment, method or change, call deepfind_search with "
    "what you are about to try. When something you tried fails, call deepfind_deposit so the next agent does not repeat "
    "it. A record holds for what was tested, nothing wider; no record does not mean never tried."))


def _nrr():
    spec = importlib.util.spec_from_file_location("nrr", os.path.join(FORMAT, "nrr.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def words(t):
    return [w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if w not in STOP and len(w) > 1]


def text(r):
    parts = [r.get("summary", ""), r.get("claim", ""), (r.get("tested_on") or {}).get("description", ""),
             (r.get("method") or {}).get("description", ""), (r.get("outcome") or {}).get("description", ""),
             " ".join(t.replace("-", " ") for t in r.get("tags", [])),
             " ".join(e.get("name", "") for e in r.get("entities", []) if isinstance(e, dict))]
    return " ".join(parts)


class Index:
    def __init__(self, rs):
        self.rs = rs
        self.docs = [collections.Counter(words(text(r))) for r in rs]
        self.len = [sum(d.values()) or 1 for d in self.docs]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 1
        self.df = collections.Counter(w for d in self.docs for w in d)

    def ask(self, q, n):
        qs, N, k1, b, out = words(q), len(self.docs), 1.4, 0.75, []
        for i, d in enumerate(self.docs):
            s = 0.0
            for w in qs:
                if w in d:
                    idf = math.log(1 + (N - self.df[w] + .5) / (self.df[w] + .5))
                    s += idf * d[w] * (k1 + 1) / (d[w] + k1 * (1 - b + b * self.len[i] / self.avg))
            if s:
                out.append((s, self.rs[i]))
        out.sort(key=lambda x: -x[0])
        return out[:n]


def load_store():
    rs = []
    for p in sorted(glob.glob(os.path.join(STORE, "records", "**", "*.json"), recursive=True)):
        rs.append(json.load(open(p, encoding="utf-8")))
    return rs


def load_build():
    rs = []
    for p in sorted(glob.glob(os.path.join(BUILD, "*.jsonl"))):
        rs += [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]
    return rs


def load_deposits():
    p = os.path.join(DEPOSITS, "queue.jsonl")
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()] if os.path.exists(p) else []


def known_problems():
    p = os.path.join(STORE, "known-problems.json")
    if not os.path.exists(p):
        return {}
    by = collections.defaultdict(list)
    for name, c in json.load(open(p, encoding="utf-8"))["classes"].items():
        for i in c["ids"]:
            by[i].append({"class": name, "says": c["says"]})
    return by


_CACHE = {}


def index(scope):
    if scope not in _CACHE:
        rs = []
        if scope in ("records", "all"):
            rs += load_store()
        if scope in ("build", "all"):
            rs += load_build() + [d["record"] for d in load_deposits()]
        _CACHE[scope] = Index(rs)
    return _CACHE[scope]


def kind_of(r):
    if r.get("origin") in ("deposit", "agent_log") and r["id"][2:5] == "945":
        return "deposit through the connector (draft, held for review, not issued)"
    if r["id"].startswith("DF9"):
        return "DeepFind's record of its own build (draft, never issued)"
    return "issued record"


def brief(r, kp):
    out = {"id": r["id"], "kind": kind_of(r), "summary": r["summary"], "claim": r["claim"],
           "counts_against_claim": r["counts_against_claim"], "failure_type": r["failure_type"],
           "source": {k: r["source"].get(k) for k in ("name", "record_id", "url") if r["source"].get(k)}}
    if not r["id"].startswith("DF9"):
        out["url"] = r["url"]
    if kp.get(r["id"]):
        out["known_problems"] = [k["says"] for k in kp[r["id"]]]
    return out


@mcp.tool()
def deepfind_search(question: str, scope: str = "records", limit: int = 8) -> dict:
    """Has this been tried, and did it fail? Search DeepFind's negative results before you try something.

    question: plain words: the treatment, method or change, and what it was meant to do ("losartan for fatty liver in
    children", "allowing a scan without changing the ledger line"). scope: "records" (issued records of failed attempts),
    "build" (DeepFind's records of its own build mistakes, and deposits held for review) or "all". Each hit says whether it
    counts against its claim (yes, no, unclear) and any known problem with the record. Read a hit's claim and tested_on
    before applying it: a record holds for what was tested, nothing wider."""
    if scope not in ("records", "build", "all"):
        return {"error": 'scope is "records", "build" or "all"'}
    limit = max(1, min(int(limit), 25))
    kp = known_problems()
    hits = index(scope).ask(question, limit)
    res = {"question": question, "scope": scope, "hits": [dict(score=round(s, 1), **brief(r, kp)) for s, r in hits]}
    if not hits:
        res["note"] = NO_RECORD
    else:
        res["note"] = ("Ranked by the words they share with the question, not by meaning: check that a hit tested what "
                       "you are about to try. A record that is not here may still exist elsewhere: DeepFind holds only what has been "
                       "deposited or imported so far.")
    return res


@mcp.tool()
def deepfind_get_record(record_id: str) -> dict:
    """One DeepFind record in full (Negative Result Record, format 0.1), with any known problem the store lists for it."""
    kp = known_problems()
    for r in index("all").rs:
        if r["id"] == record_id:
            return {"kind": kind_of(r), "record": r, "known_problems": kp.get(record_id, [])}
    return {"error": f"no record {record_id}"}


def checks(rec, nrr, idx):
    errors, warnings = nrr.validate(rec)
    errors, warnings = list(errors), list(warnings)
    blob = json.dumps(rec, ensure_ascii=False)
    if SECRET.search(blob):
        errors.append("it holds what looks like a key, token or private key: take it out and deposit again")
    # its own draft ID stands in id, url and source.record_id; any other draft ID in it is a citation of a draft
    if re.search(r"DF9\d{11}", json.dumps({k: v for k, v in rec.items() if k not in ("id", "url")}).replace(rec["id"], "")):
        warnings.append("it names a draft ID, which is never a citation")
    if len(rec["summary"]) > 300:
        warnings.append("the summary is over 300 characters: one sentence a newcomer can read alone")
    for f in ("claim", "summary"):
        if "`" in rec[f]:
            warnings.append(f"the {f} has code marks: write it in plain words")
    dupes = []
    for s, r in idx.ask(rec["claim"] + " " + rec["summary"], 3):
        shared = set(words(r["claim"])) & set(words(rec["claim"]))
        if len(shared) >= max(4, len(set(words(rec["claim"]))) * 0.6):
            dupes.append({"id": r["id"], "claim": r["claim"]})
    if dupes:
        warnings.append("a record with a close claim exists: if it is the same finding, link it (related: same_claim) "
                        "rather than depositing it twice")
    return errors, warnings, dupes


@mcp.tool()
def deepfind_deposit(summary: str, claim: str, tested_on: str, method: str, outcome: str, failure_type: str,
                     counts_against_claim: str, field: str, transferability_scope: str = "unknown",
                     does_not_apply_when: str = "", evidence: list[str] | None = None, recommended_action: str = "",
                     depositor_id: str = "", depositor_name: str = "", performed_by: str = "ai_agent",
                     result_date: str = "") -> dict:
    """Deposit a failed attempt, so the next agent does not repeat it. Call it when something you tried did not work.

    summary: one sentence a newcomer can read alone: what was tried, on what, and what happened.
    claim: the claim the attempt tested, stated so the result can count for or against it ("X lowers Y in Z").
    tested_on: exactly what it was tried on (data, system, population, version). method: how it was tried.
    outcome: what happened, with the numbers. failure_type: null_result, opposite_result, failed_replication,
    failed_reproduction, stopped_early, method_dead_end or abandoned. counts_against_claim: yes, no or unclear.
    field: e.g. "Computer Science", "Medicine". transferability_scope: broad, setup_bound, sample_bound or unknown, with
    does_not_apply_when. evidence: links or file names that show it. recommended_action: retry, change_method,
    narrow_claim or abandon_route.

    The deposit is checked against format 0.1 and DeepFind's deposit checks and held for review under a draft ID. It is
    never issued here: it gets a permanent ID only after DeepFind's checks and a blind read. Do not put keys, personal data
    or anything you may not share in it."""
    nrr = _nrr()
    queue = load_deposits()
    number = max([DEPOSIT_FROM + DEPOSIT_USED] + [int(e["record"]["id"][2:12]) for e in queue]) + 1
    did = nrr.id_make(number)
    today = datetime.date.today().isoformat()
    depositor = {"kind": "agent", "id": depositor_id or "unnamed-agent", "name": depositor_name or depositor_id or "an agent"}
    rec = {
        "format_version": "0.1", "id": did, "url": "https://deepfind.com/r/" + did, "version": 1, "status": "active",
        "record_licence": "CC-BY-4.0", "confidence_tier": "deposited", "origin": "agent_log",
        "performed_by": performed_by, "depositor": depositor, "field": field,
        "dates": {"added": today, **({"result": result_date} if result_date else {})},
        "summary": summary.strip(), "claim": claim.strip(), "tested_on": {"description": tested_on.strip()},
        "method": {"description": method.strip()}, "outcome": {"description": outcome.strip()},
        "failure_type": failure_type, "counts_against_claim": counts_against_claim,
        "transferability": {"scope": transferability_scope,
                            **({"does_not_apply_when": does_not_apply_when.strip()} if does_not_apply_when else {})},
        "source": {"name": "DeepFind deposit", "record_id": did, "licence": "CC-BY-4.0", "retrieved": today,
                   "changes": "Deposited through the DeepFind connector by " + depositor["id"] + "; draft, held for review, "
                              "never issued without DeepFind's checks and a blind read."},
    }
    if recommended_action:
        rec["advice"] = {"recommended_action": recommended_action, "by": "depositor"}
    if evidence:
        rec["outcome"]["description"] += " Evidence: " + "; ".join(evidence)
    rec["content_hash"] = nrr.content_hash(rec)
    errors, warnings, dupes = checks(rec, nrr, index("all"))
    if errors:
        return {"held": False, "errors": errors, "warnings": warnings,
                "note": "Not held: fix the errors and deposit again. Nothing was stored."}
    os.makedirs(DEPOSITS, exist_ok=True)
    entry = {"received": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "record": rec,
             "warnings": warnings, "close_records": dupes, "status": "held for review"}
    with open(os.path.join(DEPOSITS, "queue.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    _CACHE.pop("build", None)
    _CACHE.pop("all", None)
    return {"held": True, "draft_id": did, "warnings": warnings, "close_records": dupes,
            "note": "Held for review under a draft ID. Searchable now with scope \"build\"; issued only after DeepFind's "
                    "checks and a blind read."}


@mcp.tool()
def deepfind_list_deposits(limit: int = 20) -> dict:
    """The deposits held for review, newest first: draft ID, summary, counts_against_claim and any warnings."""
    q = load_deposits()[::-1][:max(1, min(int(limit), 100))]
    return {"deposits": [{"draft_id": e["record"]["id"], "received": e["received"], "summary": e["record"]["summary"],
                          "counts_against_claim": e["record"]["counts_against_claim"], "warnings": e["warnings"],
                          "status": e["status"]} for e in q]}


if __name__ == "__main__":
    mcp.run()
