# MEMORY.md — Project Knowledge

Living record of how this project actually works: what exists, where it lives, what was verified,
and what will bite the next person. Update it whenever reality changes. Facts here outrank
recollection.

Last updated: 2026-12-15 · Branch `master` → remote `main` at `akcodes-py/OmniGuard-FinOps`

---

## 1. Identity

| Field | Value |
|---|---|
| Repository | `https://github.com/akcodes-py/OmniGuard-FinOps` |
| Local path | `C:\Users\Atul Kumar\omniguard-aml` |
| Product name | **OmniGuard-Finops** (console), OmniGuard AML (platform) |
| Runtime | Python 3.14 locally, 3.11+ supported, 3.12 in CI |
| Money type | `decimal.Decimal`, serialized as `str` |
| Paid dependencies | none on the demo path; Groq is optional via `GROQ_API_KEY` |
| Frontend build | none for `src/fintech_ui/` (static HTML/CSS/JS) |

## 2. The three pillars

1. **Reconciliation** (`reconciliation.py`, `seed_data.py`)
   Exact reference + amount match → `EXACT_DETERMINISTIC`, auto-reconciled.
   Reference/account hit with a short-pay inside a 20% tolerance → `PARTIAL_OR_FUZZY_LLM`,
   confidence 0.85 (reference hit) or 0.6 (account hit), always `PENDING_HUMAN_APPROVAL`.
   Nothing matched → `UNMATCHED`, amount becomes the variance.
   A human decision (`APPROVED` / `REJECTED`) is the only way a pending row leaves the queue, and
   it writes one append-only audit entry.

2. **Late-event delta engine** (`delta_engine.py`)
   72 hour rolling window per account, threshold INR 2,00,000.
   Duplicate `idempotency_key` → rejected, no state change.
   Alert is emitted only when the window total *crosses* the threshold
   (`previous <= threshold < new`), so repeat ingestions cannot re-alert.
   `is_late_arrival` is true when `received_timestamp - event_timestamp > 1h`.
   `DeltaAlert` is frozen: mutation raises a Pydantic `ValidationError` (covered by a test).

3. **Citation-locked RAG** (`retriever.py`, `verifier.py`, `rag_pipeline.py`, `corpus.py`)
   Retrieval is pure-Python TF-IDF over four seeded policy documents, no vectors, no network.
   Three verification gates per claim: chunk was actually retrieved, quote exists in the chunk
   after normalisation, extracted threshold appears among the numbers in the quote.
   Three attempts maximum. Any surviving failure → `ESCALATED_TO_HUMAN`, `summary` is `None`,
   failure codes returned verbatim (`INVALID_CHUNK_ID`, `QUOTE_NOT_FOUND`, `THRESHOLD_MISMATCH`,
   `EMPTY_CLAIMS`).

## 3. Module map

| File | Responsibility |
|---|---|
| `src/fintech_core/api.py` | FastAPI app, 6 endpoints, simulation + optional Groq LLM, static mount |
| `src/fintech_core/schemas.py` | Frozen Pydantic models, Decimal fields, status literals |
| `src/fintech_core/reconciliation.py` | Bank-feed ↔ ledger matching engine, decision gate |
| `src/fintech_core/delta_engine.py` | Rolling window, idempotency, delta alerts |
| `src/fintech_core/corpus.py` | Policy documents, normalisation, chunking |
| `src/fintech_core/retriever.py` | TF-IDF index and cosine retrieval |
| `src/fintech_core/verifier.py` | Deterministic citation/threshold verifier |
| `src/fintech_core/rag_pipeline.py` | Attempt loop, fail-closed escalation |
| `src/fintech_core/seed_data.py` | Seeded ledger, bank feed, events |
| `src/fintech_ui/index.html` | Console shell, three views |
| `src/fintech_ui/app.js` | Fetch, render, filters, sorting, keyboard, toasts |
| `src/fintech_ui/styles.css` | Design tokens, tables, badges, responsive rules |
| `tests/test_fintech_core.py` | 8 tests covering all three pillars and the API |

## 4. API surface

| Method | Path | Notes |
|---|---|---|
| GET | `/api/health` | `{"status": "ok"}` |
| GET | `/api/reconciliation` | matches, bank rows, ledger summary, audit log |
| POST | `/api/reconciliation/{bank_tx_id}/decision` | body `{"decision": "APPROVED"}` or `{"decision": "REJECTED"}`; 404 unknown, 409 illegal state |
| GET | `/api/delta/state` | threshold, window, events, alerts |
| POST | `/api/delta/ingest` | body `TransactionEvent`; duplicate keys rejected |
| POST | `/api/rag/verify` | `simulate_mode`: `VALID`, `RETRY_FIX`, `HALLUCINATE_FAIL` |
| GET | `/` | static console (mounted last so it cannot shadow the API) |

## 5. Seed data as demo truth

- Ledger: 3 entries (`LED-1001` 125000, `LED-1002` 100000, `LED-1003` 44500).
- Bank feed: `BNK-NEFT-9001` exact 125000; `BNK-NEFT-9002` 90000 against `INV-1002` → TDS
  short-pay, variance 10000; `BNK-IMPS-9003` 44500 with an unreadable narration → unmatched.
- Events: `ACC-904` reaches 160000, then a 50000 late arrival pushes it to 210000,
  `EVT-904-003` triggers the single alert. Duplicate `EVT-904-001` must stay rejected.
- Two of the four policy documents contain the numbers the verifier checks: `1,000,000` in
  `DOC_RBI_CTR_01`, `50,000` in `DOC_FIU_STRUCT_02`.

## 6. Runtime facts

| Fact | Value |
|---|---|
| Run | `python -m uvicorn src.fintech_core.api:app --port 8000` |
| Port used in this workspace | **8020** (8000 is held by another local service) |
| Console URL | `http://127.0.0.1:8020` |
| Tests | `python -m pytest tests/test_fintech_core.py -q` → 8 passed |
| Lint | `python -m ruff check src/fintech_core tests/test_fintech_core.py` |
| Types | `python -m mypy` (config in `pyproject.toml`, scoped to `fintech_core`) |
| Full gate | `scripts/verify.ps1` |
| Optional live LLM | set `GROQ_API_KEY`; without it the simulation is used |

`src/fintech_core/api.py` mounts `StaticFiles` at `/` **after** all API routes are declared. Adding
a route below the mount makes it unreachable.

## 7. External assets

| Asset | Location |
|---|---|
| Demo video (MP4, 20.6 s, 1080p, 1.16 MB) | `docs/demo.mp4` (committed) |
| Animated README preview (GIF, 1280x720, 15 fps, 1.22 MB) | `docs/demo.gif` (committed) |
| Video build source | `C:\Users\Atul Kumar\omniguard-video\` (`video.html`, `render.cjs`, `frames/`) |
| Hosted mirror (optional) | `https://drive.google.com/file/d/1cVgIQ6bvIzYONgl4iy_ULpfvPWsse-6b/view` |
| brag skill checkout | `C:\Users\Atul Kumar\brag` (reference only, never pushed here) |

Build artefacts (frames, stills, ffmpeg tooling) stay outside the repository. The two deliverables
that the README needs are committed so the demo renders on the repo page with no external host.

## 8. Verified behaviour (what "green" means)

- Exact match auto-reconciles; TDS short-pay lands pending with variance `10000.00`;
  garbled narration stays unmatched.
- Duplicate event rejected with `DUPLICATE_IDEMPOTENCY_KEY`, event count unchanged.
- Late arrival produces one immutable alert (160000 → 210000, threshold 200000) and assignment
  to a frozen field raises `ValidationError`.
- `VALID` verifies on attempt 1; `RETRY_FIX` verifies on attempt 2; `HALLUCINATE_FAIL` escalates
  on attempt 3 with `THRESHOLD_MISMATCH` and `summary is None`.
- `GET /` serves the console and contains "Deterministic Ops Console".
- Lint, types and tests all pass; the UI was checked at 1280/1440/1920 widths and 390 mobile.

## 9. Mother platform (do not disturb)

`src/omniguard/` is the AML platform: dual-chain LLM investigation, ScenarioLab, PostgreSQL +
pgvector, Redis/ARQ worker, MLflow, React `ui/`. It has its own 32 tests and its own measured
results with an explicit honesty caveat in `README.md` (toy-data ML scoring is flat at 0.2913;
those numbers prove plumbing, not production accuracy). Console work must not touch it.

## 10. Operational gotchas

1. **Port 8000 is occupied on this machine.** Use 8020 locally or stop the other service.
2. **PowerShell 5.1** does not support `&&`, `xargs` or multi-value `-Filter`; use
   `;`, explicit arrays and `ForEach-Object`.
3. **Git push needs the full history.** The clone was shallow; `git fetch --unshallow` is required
   before pushing to a different remote or GitHub rejects with `did not receive expected object`.
4. **Credentials:** HTTPS with stored credentials, no `gh` CLI, no SSH key configured.
5. **Playwright's bundled ffmpeg** only decodes mjpeg and muxes webm; a full ffmpeg comes from
   `pip install --target .\tools imageio-ffmpeg`.
6. **`ruff format` is not used.** House style keeps spaces around `=` in keyword arguments;
   formatting the tree would rewrite every module.
7. **`.gitignore`** already excludes `.env`, `data/`, `models/`, `mlruns/`, `node_modules/`,
   `*.db`. Do not commit generated video frames or screenshots.
8. **UI caching:** the browser can hold stale `app.js`; a hard refresh is the first debugging step.

## 11. Known limitations

- State is in-process memory: a restart resets reconciliation, delta alerts and audit log.
- No authentication on the console; it is a local operator surface, not a multi-tenant service.
- Retrieval quality is TF-IDF; it will not generalise to a large policy corpus without embeddings.
- Groq path is best-effort: any exception fails closed, never silently degrades.
- The `ui/` React app and the static console are separate surfaces with separate APIs.

## 12. Update protocol

| When this changes | Update |
|---|---|
| module added or moved | §3 module map |
| endpoint added or changed | §4 API surface, both READMEs |
| env var, port, command | §6 runtime facts, `.env.example` |
| seed data | §5 seed data |
| external asset or link | §7 external assets |
| invariant or dependency | `DECISIONS.md` + §1–2 here |
| test count or gate | §8 verified behaviour, `WORKFLOWS.md` |
| new footgun discovered | §10 gotchas |
