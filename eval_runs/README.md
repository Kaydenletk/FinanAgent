# Eval runs

Local-only outputs of `finagent finbench` and `finagent eval`. Per-run JSONs
live here and are git-ignored. The exception is **`financebench-canonical.json`**,
which is the headline run referenced in the project README.

## Reproducing the canonical run

```bash
make up && make seed                # boot stores + load demo + XBRL grounding
finagent finbench --n 150           # ~15 min, ~$1.50 in OpenAI tokens
cp eval_runs/finbench-<latest>.json eval_runs/financebench-canonical.json
```

## What's in the canonical file

```json
{
  "run_id": "finbench-<timestamp>",
  "n_items": 124,                   // 150 minus companies not in our ticker map
  "numeric_accuracy": 0.70,
  "exact_accuracy": 0.20,
  "audit_verified_rate": 0.00,      // structurally 0 — companies need XBRL pre-load
  "mean_hallucination_score": 0.60,
  "mean_iterations": 1.65,
  "items": [
    { "fb_id": "...", "company": "...", "ticker": "...",
      "question": "...", "gold_answer": "...", "agent_answer": "...",
      "numeric_match": true, "exact_match": false,
      "audit_all_verified": false, "hallucination_score": 1.0,
      "iterations": 1
    }
  ]
}
```

## Audit-verified rate interpretation

`audit_verified_rate = 0` is **structural**, not a quality regression:

* The agent's deterministic auditor only marks a claim "verified" when the
  numeric value matches an XBRL `Metric` node in Neo4j (±2 %).
* FinanceBench references ~37 issuers — pre-loading XBRL for all of them is
  expensive and outside the harness scope today.
* Refusing to certify ungrounded claims is the **correct** auditor behavior,
  not a bug. Recruiters reviewing the numbers should know: the audit gate
  is honest, not theatrical.

To see the audit rate work properly, run a query against the three tickers
whose XBRL we _do_ load (AAPL / MSFT / TSLA) in the dashboard at
`http://localhost:3001`.
