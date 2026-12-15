# AGENTS.md — Engineering Rules

This file is the contract for anyone (human or agent) changing this repository. It encodes the
rules that were already used to build OmniGuard and the rules that apply to every change after it.
If a rule here conflicts with a convenience, the rule wins.

Companion documents:

| File | Holds |
|---|---|
| [`MEMORY.md`](MEMORY.md) | Project knowledge, module map, runtime facts, gotchas |
| [`DECISIONS.md`](DECISIONS.md) | Every technical decision, its context and its consequence |
| [`WORKFLOWS.md`](WORKFLOWS.md) | Dev, test, debug, release and deployment procedures |
| [`standards.config`](standards.config) | Machine-readable standards: SOLID, OWASP, WCAG, prod readiness |

Update the companion document in the same commit as the code change. A rule change is a
`DECISIONS.md` entry, not a silent edit.

---

## 1. Scope and isolation

- `src/omniguard/` is the AML platform. Do not rename, move or delete anything inside it.
- `src/fintech_core/` and `src/fintech_ui/` are the OmniGuard-Finops console. New console work
  stays inside those two directories plus `tests/test_fintech_core.py`.
- Product name is **OmniGuard-Finops** in UI copy, page title, FastAPI title, logs and docs.
  Class and directory names keep the `fintech_` prefix; do not mass-rename modules.
- `ui/` is a separate React surface. Do not add Node, Vite, Tailwind, bundlers or a build step to
  `src/fintech_ui/`. The console ships as plain HTML, CSS and JS served by `StaticFiles`.

## 2. Non-negotiable correctness rules

1. **Money is `decimal.Decimal`.** Never `float`, never `round()`, never a model for arithmetic.
   Construct from strings (`Decimal("10000.00")`), serialize with `str()`.
2. **Fail closed.** If a citation, chunk id, quote or threshold cannot be verified, the answer is
   withheld and the case is escalated to a human. Three attempts is the ceiling. No best-effort
   explanation may survive verification failure.
3. **The model never decides money or status.** LLM output is a proposal; deterministic code
   computes variance, totals and final state.
4. **Idempotency is explicit.** Every ingested event carries a key; duplicates are rejected with
   `DUPLICATE_IDEMPOTENCY_KEY` and must never mutate state.
5. **Append-only records.** Delta alerts and audit entries are never edited or deleted. Pydantic
   models are frozen where immutability is claimed.
6. **No silent exception swallowing.** Catch narrowly, log or surface, and document why.

## 3. Python style

- Target `python >= 3.11`; use `from __future__ import annotations` and builtin generics
  (`list[X]`, `dict[K, V]`, `X | None`).
- Spaces around operators, including keyword arguments: `status_code = 404`, `top_k = 3`.
  This is deliberate house style; do not run `ruff format` over the tree.
- No inline `#` comments explaining what the next line does. Allowed: no comments at all, or a
  short comment that explains a non-obvious *why* (a workaround, a regulatory rule, a footgun).
  Docstrings only where a module has a real contract to state.
- Functions carry full type annotations. `mypy` runs with `disallow_untyped_defs` on `fintech_core`.
- Names: `snake_case` functions, `PascalCase` classes, `UPPER_SNAKE` constants, no abbreviations
  that are not domain terms (TDS, CTR, KYB, UTR are domain terms and stay).
- Pure functions where possible; engine classes own state and expose read-only properties.
- Keep modules small and single-purpose. A new capability is a new module, not another branch in
  `api.py`.

## 4. API rules

- Every endpoint returns JSON-serializable data; `Decimal` leaves the process as a string.
- Human decisions go through `POST /api/reconciliation/{bank_tx_id}/decision` and are validated
  against the current state (404 unknown id, 409 illegal transition).
- New endpoints need: schema, happy-path test, at least one negative test, and a row in both
  `src/fintech_core/README.md` and the root `README.md` API table.
- Never log secrets, full request bodies from live feeds, or LLM keys.

## 5. UI rules (OmniGuard-Finops console)

- Flat surfaces only. Background `#0B0D10`, panel `#12151A`, border `#232830`. No gradients,
  no glass, no glow, no drop shadows, no emoji, no hero section, no marketing copy.
- Status colours are muted and semantic: green verified/approved, amber pending, red escalated.
  Colour is never the only signal — every badge carries text.
- Amounts, ids and statuses use monospace with `font-variant-numeric: tabular-nums`.
- Tables are the product. Density over whitespace, but no clipped or overlapping text at any
  supported width (1280, 1440, 1920, and 390 mobile).
- Keyboard: `1`/`2`/`3` switch views, `r` refreshes, `Esc` closes an expanded row. Visible focus
  ring on every interactive element. `aria-live` announces async results.
- Any state shown in the UI must come from the API. No hard-coded numbers in `app.js` beyond
  formatting, thresholds for display, and copy.
- Failure states are rendered, not hidden: a verification failure shows the error code and the
  numbers that disagreed.

## 6. Testing rules

- Every behavioural change adds or updates a test in `tests/test_fintech_core.py`.
- Negative paths are mandatory: duplicate event, unverifiable citation, invalid transition,
  malformed payload.
- Tests must not need network, keys, Docker or a database. Simulation LLM only.
- Determinism: no sleeps, no wall-clock assertions, no random ordering assumptions.
- The gate is `python -m pytest tests/test_fintech_core.py -q`, plus `ruff` and `mypy`
  (`scripts/verify.ps1` runs all three).

## 7. Change management

- Conventional commits: `feat(finops):`, `fix(finops):`, `docs:`, `test:`, `chore:`. One logical
  change per commit. The body states what was verified and how.
- Record, in `DECISIONS.md`, any change that alters an invariant, a dependency, a public endpoint,
  a storage format, or a delivery pipeline. Use the next `D<n>` id and a status.
- Record, in `MEMORY.md`, any change to how the system runs: ports, env vars, commands, data files,
  external links, or known-broken things.
- Never force-push `main`. Never commit secrets, `.env`, `data/`, `models/`, `mlruns/`, generated
  video assets, or `node_modules/`.

## 8. Delivery rules

- Push target is `https://github.com/akcodes-py/OmniGuard-FinOps` (remote `finops`,
  local `master` → remote `main`).
- The promo video is committed as `docs/demo.mp4` with an animated `docs/demo.gif` embedded at the
  top of the README, so GitHub visitors see the product move without leaving the page. Frames,
  stills and the ffmpeg tooling stay outside the repository in
  `C:\Users\Atul Kumar\omniguard-video\`. Keep both deliverables under 2 MB.
- A release is: clean tree → `scripts/verify.ps1` green → commit → push → remote SHA confirmed.

## 9. Definition of done

A change is done when all of the following are true:

- [ ] `ruff check` clean on `src/fintech_core` and the fintech test file
- [ ] `mypy` clean on `src/fintech_core`
- [ ] `pytest tests/test_fintech_core.py` green
- [ ] Negative path covered
- [ ] Docs updated (`README.md`, `src/fintech_core/README.md` if endpoints changed)
- [ ] `DECISIONS.md` / `MEMORY.md` updated if an invariant, command or runtime fact changed
- [ ] Verified in a browser when the UI changed
- [ ] Committed with a conventional message and pushed, or explicitly left local and said so

## 10. Things that are forbidden

- Floats for money; LLM-authored arithmetic; LLM-authored final status.
- Auto-closing a suspicious case without a human decision.
- Regenerating an explanation after verification failure instead of escalating.
- Adding a paid API, a hosted vector database or a cloud dependency to the zero-budget demo path.
- Shipping a Node build step into `src/fintech_ui/`.
- Rewriting `src/omniguard/` to make fintech work, or vice versa.
- Claiming a fix works without running the gate.
