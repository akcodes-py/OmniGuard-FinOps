# WORKFLOWS.md — Development, Testing, Debugging, Deployment

The procedures that actually work in this repository. Commands are given for Windows PowerShell
first (the current host) and POSIX second where they differ. If a command here stops working,
fix this file in the same commit that fixes the code.

Line count is not a virtue: every step below has been run at least once on this host.

---

## 0. Prerequisites

| Requirement | Version | Check |
|---|---|---|
| Python | 3.11+ (3.14 on this host) | `python --version` |
| pip | bundled | `python -m pip --version` |
| Git | any recent | `git --version` |
| Browser | Chrome/Edge for UI checks | — |
| Docker | optional, for the full stack | `docker --version` |

No Node.js is required for the console. Node is only needed for the separate React `ui/` and for
the promo-video renderer.

## 1. First-time setup

```powershell
cd "C:\Users\Atul Kumar\omniguard-aml"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

POSIX:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env
```

`.env` is git-ignored. The console needs **no** keys; `GROQ_API_KEY` only switches the verifier
from simulation to live inference.

## 2. Run the console

```powershell
python -m uvicorn src.fintech_core.api:app --port 8000
```

If 8000 is occupied (it is on this host):

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object OwningProcess
python -m uvicorn src.fintech_core.api:app --port 8020
```

Then open `http://127.0.0.1:8020`.

Smoke check without a browser:

```powershell
Invoke-RestMethod http://127.0.0.1:8020/api/health
Invoke-RestMethod http://127.0.0.1:8020/api/reconciliation | ConvertTo-Json -Depth 4
```

The app holds state in memory. Restarting the process restores the seeded ledger, feed and events.

## 3. Testing

```powershell
python -m pytest tests/test_fintech_core.py -q
python -m pytest tests/test_fintech_core.py -q -k rag
python -m pytest tests/test_fintech_core.py -vv
python -m pytest tests/ -q
```

Expected: 8 passed for the fintech suite, 40 passed for the whole repository (the 32 AML tests
require `python scripts/seed.py --reset` and `python scripts/train.py` first).

When adding a test:

1. Name it for the behaviour (`test_delta_duplicate_is_rejected`), not the function.
2. Assert the failure code, not just "an error happened".
3. Never depend on wall-clock time; build timestamps explicitly.
4. Keep it offline: simulation LLM, no HTTP.

## 4. Lint and types

```powershell
python -m ruff check src/fintech_core tests/test_fintech_core.py
python -m ruff check src/fintech_core --fix
python -m mypy
python -m ruff format --check src/fintech_core
```

`mypy` reads `pyproject.toml` and type-checks `src/fintech_core` with
`disallow_untyped_defs = true`. `ruff format --check` is informational only: the house style keeps
spaces around `=` in keyword arguments, so the tree is intentionally not ruff-formatted.

One-command gate:

```powershell
.\scripts\verify.ps1
```

## 5. Debug playbook

| Symptom | Likely cause | Action |
|---|---|---|
| `Address already in use` | another process owns the port | `Get-NetTCPConnection -LocalPort 8020 -State Listen` then `Stop-Process -Id <pid>` or pick another port |
| Console loads but tables are empty | API call failed | open DevTools → Network, check `/api/reconciliation` status |
| UI shows stale markup after edit | browser cache | hard refresh (`Ctrl+Shift+R`), confirm `app.js` 200 not 304 |
| `THRESHOLD_MISMATCH` in the UI | correct behaviour: the simulated claim is wrong | use `simulate_mode: "VALID"` to see the verified path |
| `QUOTE_NOT_FOUND` | LLM paraphrased the quote | quote must be copied verbatim; verifier normalises case/punctuation only |
| `INVALID_CHUNK_ID` | claim cites a chunk that was not retrieved | claim must cite one of the returned chunks |
| `EMPTY_CLAIMS` | model returned no citations, or the call raised | inspect `failures[0].detail`; Groq failures are surfaced here |
| Duplicate event still mutates state | idempotency key missing or reused wrongly | check `TransactionEvent.idempotency_key`; rejection must leave `events` unchanged |
| `ModuleNotFoundError: fintech_core` in tests | `src` not on `sys.path` | run pytest from the repo root; `tests/conftest.py` adds `src` |
| `mypy` complains about a missing annotation | new function without types | annotate args and return, then rerun |
| `git push` → `did not receive expected object` | shallow clone | `git fetch --unshallow origin` then push again |
| Video render produces black frames | scene not active at that timestamp | check `renderAt(t)` scene window in `video.html` |

Debug order: reproduce with the smallest command → read the failure code → fix the cause →
add the regression test → rerun the gate. Never "fix" by widening a tolerance or catching broader.

## 6. API verification recipes

```powershell
$base = "http://127.0.0.1:8020"

Invoke-RestMethod "$base/api/health"

$body = @{ decision = "APPROVED" } | ConvertTo-Json
Invoke-RestMethod "$base/api/reconciliation/BNK-NEFT-9002/decision" -Method Post -Body $body -ContentType "application/json"

$event = @{
  event_id = "EVT-904-004"; account_id = "ACC-904"; amount = "25000.00"
  event_timestamp = "2026-01-01T10:00:00Z"; received_timestamp = "2026-01-01T10:05:00Z"
  idempotency_key = "EVT-904-004"
} | ConvertTo-Json
Invoke-RestMethod "$base/api/delta/ingest" -Method Post -Body $event -ContentType "application/json"

$verify = @{ alert_id = "A-1"; alert_context = "cash transaction reporting threshold 1000000"; simulate_mode = "HALLUCINATE_FAIL" } | ConvertTo-Json
Invoke-RestMethod "$base/api/rag/verify" -Method Post -Body $verify -ContentType "application/json"
```

POSIX equivalent uses `curl -s -X POST -H "Content-Type: application/json" -d '<json>'`.

## 7. UI verification

1. Serve the app (section 2).
2. Check three widths: 1280, 1440, 1920; plus 390 for mobile.
3. Confirm: no horizontal scroll, no clipped cells, badges readable, monetary columns aligned,
   keyboard shortcuts (`1` `2` `3`, `r`, `Esc`) work, focus ring visible, failure banner appears
   for `HALLUCINATE_FAIL`.
4. With Playwright available, capture a viewport screenshot and read it back before claiming the
   UI is correct. A build that returns 200 is not proof of layout.

## 8. Continuous integration

`.github/workflows/ci.yml` runs on every push and pull request:

1. Install Python 3.12 and Node 20.
2. Install `requirements.txt`.
3. Seed and train the AML platform on SQLite with the mock LLM (existing job).
4. `pytest -q` for the whole repository.
5. Build the React `ui/` (existing job).
6. `quality` job: install `requirements-dev.txt`, run `ruff` and `mypy` on `fintech_core`, then
   `pytest tests/test_fintech_core.py`.

A red quality job means a lint, type or console-test failure; it never blocks on network access.

## 9. Deployment

### Local (the only fully verified path)

```powershell
python -m uvicorn src.fintech_core.api:app --host 127.0.0.1 --port 8020
```

### Docker (AML platform, optional)

```powershell
docker compose --profile full up -d
```

Default `docker compose up` starts only Postgres and Redis. Port 5432 is owned by a host Postgres
instance on this machine; the container maps 5433. See `DECISIONS.md` D14.

### Static console behind a reverse proxy

The console is static files plus JSON; any proxy that forwards `/api/*` and serves `/` works.
Set no cache on `index.html` if you iterate on the UI.

### Release

```powershell
.\scripts\verify.ps1
git status --porcelain          # must be clean or intentionally staged
git add -A
git commit -m "feat(finops): <what changed>"
git push finops master:main
Invoke-RestMethod "https://api.github.com/repos/akcodes-py/OmniGuard-FinOps/commits?per_page=1"
```

Confirm the remote SHA equals local `git rev-parse HEAD` before calling it shipped.

## 10. Promo video production

The video is built outside the repository with the brag workflow (no paid renderer):

```powershell
cd "C:\Users\Atul Kumar\omniguard-video"
node render.cjs                                   # 618 frames at 30 fps
python -c "import sys; sys.path.insert(0,'tools'); import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"
& $ff -y -framerate 30 -i "frames\f_%05d.jpg" -i <music.mp3> -filter_complex "<fades>" `
      -c:v libx264 -crf 18 -pix_fmt yuv420p -c:a aac -b:a 160k -shortest -movflags +faststart brag.mp4
```

Rules: source of truth is the console itself, one claim per scene, no invented metrics, music from
the brag asset library only. Output stays outside the repo; only the hosted link goes in the README.

## 11. Rollback

| Situation | Action |
|---|---|
| Bad UI change | `git revert <sha>` and re-run the gate |
| Bad API change | revert the commit; state is in memory so a restart also restores seeds |
| Broken remote push | `git fetch finops main`, inspect, then push the corrected history; never force-push `main` |
| Console unusable in a demo | run the previous commit in a worktree on another port |

## 12. Routine maintenance

- Weekly: run `scripts/verify.ps1`; confirm the GitHub Actions badge is green.
- Monthly: bump `requirements.txt`/`requirements-dev.txt` pins, re-run the gate, record the bump in
  `DECISIONS.md`.
- After any dependency bump: restart the server, click through all three views, re-run the video
  only if the UI visibly changed.
