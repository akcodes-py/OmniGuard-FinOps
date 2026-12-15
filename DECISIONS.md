# DECISIONS.md — OmniGuard AML decision log

Every entry: context → decision → consequence. Statuses: ACCEPTED (implemented),
PROPOSED (upcoming, needs owner call), SUPERSEDED (replaced).

## Accepted (during build, 2026-10-15)

### D1. PKs are TEXT holding UUID strings — ACCEPTED
Context: PRD says UUID, starter `schema.sql` says TEXT.
Decision: TEXT columns, app generates `uuid4` strings; Postgres default
`gen_random_uuid()::text`. Canonical DDL: `db/schema_canonical.sql`.
Consequence: satisfies both docs; no migration needed either way.

### D2. Embedding dim frozen at 1024 (Titan v2), HNSW — ACCEPTED
Context: PRD assumed 1536 (OpenAI), starter used 1024 (Titan v2).
Decision: keep 1024 + HNSW per starter; recorded in `config.EMBEDDING_DIM`.
Consequence: PRD §4 text is stale on this point; update it if OpenAI
embeddings are ever adopted (requires re-embed + index rebuild).

### D3. Table name `policy.policy_notes`, field `body` — ACCEPTED
Context: PRD says `typology_notes.content`, starter says `policy_notes.body`.
Decision: starter naming wins (it ships the vector index).
Consequence: code + retrieval use `policy_notes.body`.

### D4. Transactions keep src/dst + add PRD-compat columns — ACCEPTED
Context: NetworkX needs directed edges; PRD lists direction/currency/
counterparty/alert_id fields the starter lacks.
Decision: superset schema (both). Memo stays RAW, never modified.
Consequence: graph + PRD queries both work; `is_laundering` is train/eval-only.

### D5. Audit stays append-only, TRUNCATE guards extended — ACCEPTED
Context: starter already stricter than PRD (TRUNCATE + `app_worker` role).
Decision: kept stricter version; extended to `scenario.control_runs` +
`expected_outcomes`; added missing `audit.model_promotions`.
Consequence: `seed --reset` cannot DELETE — it rebuilds the SQLite file
(this exact failure was caught by re-verification and fixed).

### D6. Added missing PRD tables — ACCEPTED
`core.graph_features`, `audit.model_promotions`, full `scenario.*`
(risk_concerns, scenario_sets, expected_outcomes, control_runs).
Consequence: DDL diff vs PRD §4 = 0 (table-level).

### D7. Local runtime fallbacks (no Docker on host) — ACCEPTED
SQLite + in-process queue + mock LLM + file-based MLflow locally;
canonical Postgres+pgvector / Redis+ARQ / Bedrock ships in
`docker-compose.yml` and is selected purely by env
(`DATABASE_URL`, `REDIS_URL`, `MOCK_LLM`).
Consequence: everything runs here with zero infra; deploy path untested.

### D8. LightGBM with HistGradientBoosting fallback — ACCEPTED
`ml.py` tries LightGBM, falls back to sklearn HistGB (logged as
`histgb_fallback` in `models/meta.json`). This host ran LightGBM 4.7.0.
Consequence: training never hard-fails on missing wheels.

### D9. Mock LLM is deterministic + schema-conformant — ACCEPTED
`llm.py` mock emits the same strict JSON schemas as Bedrock path; token
counts estimated; live path auto-falls-back to mock on any exception.
Consequence: CI/eval cost = 0; single-vs-dual baseline ties 0.0/0.0 on mock
(reported honestly — real differentiation needs Bedrock).

### D10. Single parallel LLM pass, boolean adjudicator — ACCEPTED (PRD §12)
No multi-round debate, no LLM judge, no LLM math, no Text-to-SQL,
no transaction vector search, never auto-close.
Consequence: enforced in `verifier.py`; eval asserts it.

### D11. SQLite needs single-event triggers — ACCEPTED
This SQLite build rejects `BEFORE UPDATE OR DELETE`; each guard table got
two single-event triggers. Postgres canonical keeps combined triggers.
Consequence: dev-only DDL quirk, documented in `db/schema_sqlite.sql`.

### D12. Eval reuses 3 seeded alerts (honest smoke eval) — SUPERSEDED (see D21: 50 distinct cases; PaySim later ingested — D20)
50 runs, not 50 distinct cases; no PaySim/IBM ingestion locally.
Consequence: metrics (citation 1.000 etc.) prove plumbing, not production
accuracy. Do not cite them as production claims.

### D13. ENV is the only config surface; JEV dropped — ACCEPTED (2026-10-16)
`config.py` carries the full surface (`LLM_PROVIDER`, NIM keys/models,
`STRICT_LLM`, rate limit); `.env.example` documents, `.env` ignored;
compose secrets fail fast (`:?`); grep gate `tests/test_phase1_env.py`.
JEV removed from scope per owner call — no JEV keys, no JEV client.

### D14. Phase 2: lean Docker on 8GB, PG18 coexistence — ACCEPTED (2026-10-16)
Host Postgres 18 owns port 5432 (service left running, untouched — stopping
needs admin). Container remapped to host **5433** (`DATABASE_URL`
`postgresql://omniguard@…:5433/omniguard`); compose `api/worker/mlflow`
moved to `full` profile — default `up` runs postgres+redis only (~350MB).
WSL2 capped at 3GB via `.wslconfig`. Redis must use `127.0.0.1` (Docker
proxy doesn't answer `::1`; redis-py has no Happy-Eyeballs fallback).
Central `db.run/fetchone/fetchall` (`?`→`%s` for psycopg); real booleans
for PG boolean cols; `Vector.to_list()` for pgvector reads; `text[]` gets
a real list. Verified: 16/16 on Postgres AND SQLite, ARQ burst→audit row,
HNSW top-4 identical to numpy fallback.

### D15. Phase 3: NIM dual-routing, mock-verified, key pending — SUPERSEDED (final routing: see D18 note + README Models line)
`llm.py` provider switch (`mock|nim|bedrock`); Investigator/Author →
`NIM_REASON_MODEL` (DeepSeek-V4.1-Flash; final = `nvidia/nemotron-3-super-120b-a12b`, see README Models), Challengers → `NIM_FAST_MODEL`
(Nemotron 3.5 Lightning); temperature 0, `response_format json_object`,
schema validation + repair retry, 429/backoff, per-provider pacing at
`RATE_LIMIT_PER_MIN`; real `usage` tokens into `token_cost`; STRICT raises,
non-strict degrades loudly. 21/21 pass (5 new NIM gates, no live key).
Live smoke (1 NIM investigation) pending owner adding `NIM_API_KEY` to `.env`.

### D16. Phase 3 remainder: 5-piece resilience, live findings — ACCEPTED (2026-10-16)
`llm.py`: (1) external idle timeout (pump thread + queue, 30s — in-loop
checks can't see keep-alive stalls); (2) 300s shared deadline; (3) smart
retries (retry timeout/429/5xx, fallback on 404, fatal on 401/400/403/422);
(4) fallback chain 552B→30B with `fallback:true` + real model_id in
`token_cost`; (5) cached fail-soft preflight. Plus: per-attempt timeout fit
inside remaining budget; idle-stall jumps straight to fallback (requeueing
loses queue position); per-attempt stderr logging.
Live truth: challenger on Lightning PROVEN (real usage: 996 tokens).
552B free tier currently serves keep-alives, never tokens — layer bounds it
(30s kills, fallback, degrade) instead of hanging. Pump shape proven
correct offline against a fake SSE server (openai v3 yields proper
ChatCompletionChunk; a matrix-probe pop() bug of mine briefly suggested
otherwise — probe bug, not SDK bug — caught and documented, not hidden).
28/28 pass (incl. idle-enforcement + idle-to-fallback offline tests).

### D18. Investigator promoted to Lightning, fallback Super-120B — SUPERSEDED (see note below: final = Super-120B primary, Lightning fallback)
552B dropped from the chain (free tier serves keep-alives, never tokens).
Primary investigator/author = Lightning-30B (proven live); fallback =
`nvidia/nemotron-3-super-120b-a12b` (proven invocable in 2s). Rejected
fallbacks (all 404/fast-fail on this free account): nemotron-70b,
mistral-7b, granite-8b, minitron-8b, gemma-3-4b. Live proof: Lightning
stalled → 30s idle kill → Super-120B answered, 672 real tokens,
`fallback:true` logged. Investigator+challenger share the Lightning brain
(limited independence loss — challenger is evidence-gated, not open
reasoning). 29/29 pass.
SUPERSEDED by D19-phase work: primary investigator/author is now Super-120B
(fast, proven), fallback Lightning-30B — the 552B is out entirely. The
rejected-candidates list and fallback-logging design above still stand.

### D20. Phase 5C: honest split + validated family shipping — ACCEPTED (2026-10-16)
GroupShuffleSplit by account (no leakage). Final ledger (n=338, account-first
PaySim): LightGBM flat_graph F1 0.545 vs flat_only 0.529 (graph +0.016 —
negligible); HistGB 0.457/0.529. Shipped = held-out argmax (LightGBM;
`ml.train(family=…)`), recorded in models/meta.json + MLflow. (An earlier
thin-sample round showed HistGB 0.833 — voided with the dataset that
produced it; ID-collision across loads silently measured stale windows,
fixed by per-generation namespaces ps2/eval3.)
Root-caused the 0.000s: LGBM with min_child_samples=20 starved on 142 train
rows, not a data bug.

### D19. Phase 5 live eval + README with real numbers — ACCEPTED (2026-10-16)
6-case NIM smoke on Postgres (Super-120B inv / Lightning challenger): citation
0.667 (both misses = title-cites caught to human review), injection 1/1,
dual escalate 0/6, single FP 3/3 (fair payloads), tokens 12.7k dual vs 9.9k
single, 1 challenger mock-degrade (logged). Returned `token_cost` was missing
from run_investigation (audit-only) — now forwarded. Scorer outputs 0.2913 for
every alert (toy-data ML failure, stated in README — not a pipeline verdict).
Single-arm lobotomized-payload history voided; fair comparison only from this
run. README measured-results rewritten with live table + caveat + phases.

### D17. Phase 4: one-page React UI — ACCEPTED (2026-10-16)
`ui/` (Vite + React 19, plain CSS, no framework): key bar (memory only),
Health, Investigate (submit → poll → disposition card → review form),
ScenarioLab (concern → poll → approve → results). `VITE_API_URL`
overridable, default `http://localhost:8000`; dev CORS allow-listed in
`api.py`. Found + fixed latent bug: status response lacked `set_id`, so
approve-by-concern-id 500'd — covered by new scenario end-to-end test.
Verified: `npm run build` clean, API+preview boot together and serve,
29/29 pass. Manual browser click-through left to owner (no browser here).

### D21. All phases complete — ACCEPTED (2026-10-16)
50 distinct cases (PaySim account-first + synth, eval3 set): TP 4 esc/11
conflict/0 close, TN 8 close, injection 5/5 quarantined, citation 1.000.
Fraud is never auto-cleared; clean mostly closes. Challenger exoneration on
random KYC is noise (stated) — real KYC feed required for that signal to mean
anything. Edges: CI workflow, DEMO.md script, clean-clone compose verified
(fail-fast messages + config), UI click-through ready.
32 tests green on SQLite; verified complete.

### D22. MLflow file store re-enabled + train metrics split — ACCEPTED (2026-10-17)
Context: verification pass found MLflow 3.x raises on the `./mlruns` file
store by default, and `train.py` logged a string (`shipped_family`) via
`log_metrics` — both swallowed by `except: pass`, so zero experiment data
existed (`mlruns/` absent) while docs claimed tracking. Found during
codebase verification (the behavior would silently recur with any mlflow>=3).
Decision: `config.py` sets `MLFLOW_ALLOW_FILE_STORE=true` via `setdefault`
(real env still wins); `train.py` logs numeric metrics only + `shipped_family`
as a param, and warns to stderr instead of silently skipping.
Consequence: `mlruns/` now holds real runs (train_split: 14 metrics matching
README table P/R/F1; train: pos_rate). File store is MLflow "maintenance
mode" — v2 should migrate to `sqlite:///mlflow.db` or the compose server.

## Proposed (v2 Roadmap)

### P1. Dedicated Production LLM Endpoints — PROPOSED
Call: Set `LLM_PROVIDER=nim` (dedicated NIM) or `LLM_PROVIDER=bedrock` (AWS
Bedrock Claude 3.5 Sonnet) for high-volume production throughput beyond
free-tier rate limits.

### P2. Canonical Deploy Verification — PROPOSED
Call: Run full multi-container stack (api, worker, postgres+pgvector, redis, mlflow)
in Docker Desktop environment with live ARQ job queues and persistent pgvector indices.

### P3. Real-Time Streaming Architecture — PROPOSED
Call: Transition from windowed batch processing to Apache Kafka / Apache Flink
streaming ingestion for sub-second anomaly detection.

---

## Console decisions (OmniGuard-Finops, 2026-12-14 → 2026-12-15)

### D23. Console isolated in `fintech_core/` + `fintech_ui/` — ACCEPTED (2026-12-14)
Context: the repo already ships the AML platform in `src/omniguard/`, a React `ui/` and a
Postgres schema. Shipping a second product inside it risked breaking the first.
Decision: all console backend code lives in `src/fintech_core/`, all console frontend in
`src/fintech_ui/`, tests in `tests/test_fintech_core.py`. Directory names keep the `fintech_`
prefix; only product branding says OmniGuard-Finops.
Consequence: both surfaces coexist and run independently; a fintech change cannot regress the 32
AML tests. The cost is two similarly named trees, documented in `MEMORY.md` §3.

### D24. Money is `Decimal`, serialized as a string — ACCEPTED (2026-12-14)
Context: floats lose paise and let a model "explain" arithmetic that is wrong.
Decision: every monetary field is `decimal.Decimal`, constructed from strings; `model_dump(mode =
"json")` then emits strings; variance, sums and threshold comparisons are done in Python only.
Consequence: `10000.00` stays `10000.00` across API, UI and video. No rounding helper exists, so a
future contributor cannot accidentally reintroduce float math without failing review.

### D25. Citation-locked verification with a three-attempt fail-closed ceiling — ACCEPTED (2026-12-14)
Context: the AML platform already proves that unverified LLM output is the main risk; the console
needed the same guarantee without its infrastructure.
Decision: three deterministic gates per claim (chunk was retrieved, quote exists after
normalisation, extracted threshold appears in the quote). Failures feed back for at most three
attempts, then `ESCALATED_TO_HUMAN` with `summary = None` and the failure codes preserved.
Consequence: the demo can show a real failure (`HALLUCINATE_FAIL`) instead of asserting safety.
Latency is bounded at three model calls.

### D26. Pure-Python TF-IDF instead of pgvector for retrieval — ACCEPTED (2026-12-14)
Context: the console must run on a laptop with no Docker, no keys and no GPU, and must be
deterministic in CI.
Decision: a small TF-IDF index over four seeded policy documents (`retriever.py`), no embeddings,
no vector store.
Consequence: zero infrastructure and reproducible ranking; retrieval quality will not scale to a
large corpus, which is recorded as a known limitation rather than hidden.

### D27. Console UI is static files served by FastAPI `StaticFiles` — ACCEPTED (2026-12-14)
Context: the React `ui/` needs Node and a build step; the console had to be one command to run.
Decision: plain HTML/CSS/JS mounted at `/` after all API routes.
Consequence: no Node on the demo path and no build artefacts to commit. The mount must remain the
last statement in `api.py`, otherwise it shadows the API.

### D28. Deterministic simulation LLM by default, Groq optional — ACCEPTED (2026-12-14)
Context: a live provider makes demos flaky, slow and dependent on a key.
Decision: `_build_simulation_llm` is the default and reproduces three scripted behaviours
(`VALID`, `RETRY_FIX`, `HALLUCINATE_FAIL`). `GROQ_API_KEY` switches to a real call, and any
exception on that path becomes a verification failure, never a silent fallback to a canned answer.
Consequence: every test and every demo is offline and reproducible; the live path is exercised
only when a key exists, and fails closed when it does not work.

### D29. Terminal-grade UI constraints, full-width layout — ACCEPTED (2026-12-15)
Context: the first console draft read as a marketing dashboard; the audience is compliance
operators who live in tables.
Decision: flat palette (`#0B0D10`, `#12151A`, `#232830`), muted semantic status colours, monospace
tabular numerals, no gradients, glass, shadows, emoji or hero copy. Layout is full-width, panels
fill the viewport height, dense rows with filters, sorting and expand.
Consequence: the UI looks like an internal tool rather than a landing page. `AGENTS.md` §5 makes
the constraint binding for future changes.

### D30. Lint and type gates scoped to the console; `ruff format` not adopted — ACCEPTED (2026-12-15)
Context: the repo had no lint or type gate, and `ruff format` would rewrite every module because
house style keeps spaces around `=` in keyword arguments.
Decision: `ruff` (E, F, W, I, N, UP, B, C4, SIM, RUF, S, ASYNC, PIE, RET) and `mypy`
(`disallow_untyped_defs`) run over `src/fintech_core` from `pyproject.toml`; `ruff format` is
deliberately not enforced.
Consequence: 96 mechanical issues were fixed, 3 real type bugs were found in `corpus.py` and
`rag_pipeline.py` (a `list[PolicyChunk]` that actually held strings, an untyped retriever
parameter), and the gate is reproducible locally and in CI. Formatting churn stays out of history.

### D31. Promo video built with brag-slim, captured frame-by-frame — ACCEPTED (2026-12-15)
Context: `latent-spaces/brag` routes to Hyperframes, which needs CLI access/keys not available
here; Playwright's bundled ffmpeg only handles mjpeg/webm.
Decision: use the brag-slim workflow: a deterministic `video.html` composition, `render.cjs`
driving Playwright at 30 fps (618 frames), and a full ffmpeg from
`pip install --target .\tools imageio-ffmpeg` to encode H.264 + AAC with music from the brag asset
library.
Consequence: a 20.6 s 1080p MP4 with no paid renderer. Build artefacts stay in
`C:\Users\Atul Kumar\omniguard-video\`; the MP4 and an animated GIF preview are committed under
`docs/` (see D34).

### D32. README roadmap removed, demo link surfaced at the top — ACCEPTED (2026-12-15)
Context: the owner asked for the roadmap section gone and for visitors to see the demo immediately.
Decision: delete `## 🗺️ What's Next (v2 Roadmap)` and place a demo block directly under the badges,
above the Overview.
Consequence: the README leads with proof instead of promises. P1–P3 above remain internal
proposals; they are no longer published as a roadmap.

### D33. Governance documents become the change contract — ACCEPTED (2026-12-15)
Context: rules lived in conversation and in one agent's memory; a second contributor would have
had to rediscover them.
Decision: `AGENTS.md` (rules, definition of done), `MEMORY.md` (project knowledge and runtime
facts), `DECISIONS.md` (this log), `WORKFLOWS.md` (dev/test/debug/deploy) and `standards.config`
(SOLID, OWASP, WCAG, prod readiness, testing, lint, types, edge cases, documentation, references).
Enforcement is `scripts/verify.ps1` locally and the `quality` job in CI.
Consequence: a change is reviewable against written rules, and every future decision has a home.
The documents are updated in the same commit as the change they describe.

### D34. README embeds the demo as an animated GIF, not a link — ACCEPTED (2026-12-15)
Context: the first version put a Drive thumbnail in the README, which still asked a visitor to click
through to another site to see anything move. GitHub strips iframe and video tags from Markdown,
so an embedded player is not available.
Decision: commit the encoded MP4 as `docs/demo.mp4` and embed a 1280x720, 15 fps, 128-colour
animated GIF as `docs/demo.gif` (1.22 MB) at the top of the README; the GIF is the click target
for the MP4. Encoding uses ffmpeg palettegen/paletteuse with a static palette, which keeps a flat
dark UI legible and small.
Consequence: the demo plays on the repository page with no external host and no redirect. The
repository grows by 2.4 MB, which is acceptable for a launch README. The Drive copy remains an
optional mirror recorded in `MEMORY.md` but is no longer required for the demo to work.

