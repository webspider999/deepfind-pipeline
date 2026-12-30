# DeepFind connector (MCP)

What a researcher's AI calls before it tries something, and after it fails. Four tools:

- `deepfind_search(question, scope, limit)`: has this been tried, and did it fail? `scope` is `records` (issued
  records), `build` (DeepFind's records of its own build, and deposits held for review) or `all`.
- `deepfind_get_record(record_id)`: one record in full, with any known problem the store lists for it.
- `deepfind_deposit(...)`: deposit a failed attempt as a Negative Result Record (format 0.1). It is validated and checked
  (no keys or tokens, values the format allows, a close claim already held), then held for review under a draft ID
  (`DF945…`). It is never issued here.
- `deepfind_list_deposits(limit)`: the deposits held so far.

Run it over stdio from an MCP client:

    DEEPFIND_STORE=../deepfind-records DEEPFIND_FORMAT=../negative-result-record \
    DEEPFIND_BUILD=<build-record .jsonl dir> DEEPFIND_DEPOSITS=<private queue dir> python3 -I connector/deepfind_mcp.py

`connector/df.py` is a command-line MCP client for it (`tools`, `search`, `get`, `deposit`, `deposits`). The search
ranks by shared words (BM25), not by meaning: it is the first version, tested here before the search rebuild. Needs
`mcp` 2.x. The deposit queue holds unreviewed text: keep it private.

A chat's workspace does not last, and the queue of 19 to 26 Dec 2026 was lost with one (L-store-2). So the queue is also kept on
a private page of Web's (its link is in the project, `claude/loop/build-records/README.md`). At the start of a session, download its
`queue.json` and write one entry per line to `queue.jsonl`; after every deposit, publish the page's `queue.json` again.
