# OmniGuard-Finops

Deterministic operations console for bank-feed reconciliation, late-event exposure deltas, and citation-locked policy explanations.

## Pillars

1. **Reconciliation** - exact reference/amount matching, then bounded fuzzy matching for partial payments such as TDS short-pays. Currency math uses `Decimal` only.
2. **Late-Event Delta Engine** - idempotent ingestion over a 72 hour rolling window with append-only alerts for late arrivals.
3. **Citation-Locked RAG** - TF-IDF retrieval over the policy corpus, deterministic chunk/quote/threshold verification, and fail-closed escalation to a human after three attempts.
4. **Ops Console** - flat dark UI served directly by FastAPI `StaticFiles`. No Node.js, no build step.

## Run

```
uvicorn src.fintech_core.api:app --reload --port 8000
```

The console is available at `http://127.0.0.1:8000`.

## Engineering contract

| Document | Purpose |
|---|---|
| [`AGENTS.md`](../../AGENTS.md) | Coding and engineering rules, definition of done |
| [`MEMORY.md`](../../MEMORY.md) | Project knowledge, module map, runtime facts |
| [`DECISIONS.md`](../../DECISIONS.md) | Technical decision log (D23-D33 cover this console) |
| [`WORKFLOWS.md`](../../WORKFLOWS.md) | Dev, test, debug and deployment procedures |
| [`standards.config`](../../standards.config) | SOLID, OWASP, WCAG and production-readiness standards |

Gate: `.\scripts\verify.ps1` (ruff, mypy, pytest).

## Test

```
pytest tests/test_fintech_core.py -v
```

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Liveness probe |
| GET | `/api/reconciliation` | Matches, bank rows, ledger summary, audit log |
| POST | `/api/reconciliation/{bank_tx_id}/decision` | Approve or reject a pending match |
| GET | `/api/delta/state` | Ingested events and append-only delta alerts |
| POST | `/api/delta/ingest` | Ingest an event with idempotency and late-arrival handling |
| POST | `/api/rag/verify` | Run the citation-locked verifier in a deterministic simulation mode |

## Configuration

`GROQ_API_KEY` enables live Groq inference for the verifier. Without it the console uses an offline deterministic simulation, so every demo works with zero paid APIs.
