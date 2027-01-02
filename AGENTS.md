# AGENTS.md — grounded-cv-jd-tailor

Repository-wide guidance for coding agents working on **Grounded CV & JD Tailor** (Dual-Index Hybrid RAG Resume Tailor & Cover Letter Generator). Keep tool-specific worker rules in `GEMINI.md` intact; do not overwrite or symlink `GEMINI.md`.

## Repository Map

- `app/` — FastAPI backend (Python 3.11+):
  - `app/api/` — HTTP routers (`routes_ingest.py`, `routes_tailor.py`, `routes_judge.py`, `routes_export.py`, `routes_auth.py`, `routes_admin.py`) and DI container (`deps.py`).
  - `app/auth/` — Scrypt password hashing, JWT cookie + Bearer auth, Google OAuth 2.0, ownership guards.
  - `app/ingestion/` — 0-token 4-layer `input_guardrails.py`, `file_parser.py`, `style_extractor.py`, async `cv_extractor.py` & `jd_extractor.py`.
  - `app/llm/` — `base.py`, `providers.py` (`AsyncOpenAI` + model routing + fallback), `mock_client.py`, `usage_tracker.py` (with DeepSeek prefix-cache pricing).
  - `app/pipeline/` — `coverage.py`, `drafter.py`, `verifier.py`, `judge.py`, `refiner.py`, `translator.py`.
  - `app/retrieval/` — Dual-Index Hybrid Search (`pgvector_store.py`, `sqlite_store.py`, `hybrid_retriever.py` with RRF).
  - `app/export/` — `assembler.py`, `docx_exporter.py` (in-place style preservation), `pdf_exporter.py`, `markdown_exporter.py`.
  - `app/schemas/` & `app/utils/` — Pydantic schemas, `text.py`, `timing.py` (`StageTimer` + `Server-Timing` + canonical CV prefix).
- `frontend/` — React 18 + TypeScript + Vite + Tailwind CSS SPA (`src/components/`, `src/lib/`, `src/types/`).
- `tests/` — Pytest integration and latency/parallelization test suites (`test_pipeline.py`, `test_latency_optimization.py`).
- `eval/` — Offline guardrails & RAG eval (`run_eval.py`), latency benchmark (`bench_latency.py`), datasets/fixtures, and reports (`eval/reports/`).
- `.github/workflows/ci.yml` — Sole CI/CD gate (checks -> GHCR Docker build + Render deploy hook + Vercel prebuilt deploy).
- `.agents/skills/` — Project-scoped agent skills (`rag-observability-evals`, `advanced-evaluation`, `ai-prompt-regression-testing`, `better-accessibility`).
- Reference docs: `README.md`, `DEPLOY.md`, `EVAL.md`, `GUIDE.md`.

## Local Environment & Dev Commands

- **Shell note (Windows)**: Default local shell is Windows PowerShell 5.1; chain commands with `;` and check `$LASTEXITCODE` instead of `&&`/`||`. Local Python virtualenv is `.venv\`.
- **Install backend deps** (repo root):
  ```powershell
  .\.venv\Scripts\pip.exe install -r requirements.txt ruff
  ```
- **Run backend locally** (repo root; use port `8001` on Windows to avoid `WinError 10013` on port `8000`; `Dockerfile` also defaults to `${PORT:-8001}`):
  ```powershell
  .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8001 --reload
  ```
- **Optional local PostgreSQL + pgvector** (repo root, `docker-compose.yml`):
  ```powershell
  docker compose up -d
  ```
- **Install & run frontend** (from `frontend/`):
  ```powershell
  npm ci
  npm run dev
  ```

## Verification & Validation Checks

### Required before handoff (mirrors `.github/workflows/ci.yml`)

1. **Backend lint** (repo root; rules in `ruff.toml`):
   ```powershell
   .\.venv\Scripts\ruff.exe check app/ tests/
   ```
2. **Backend tests** (repo root; config in `pytest.ini`):
   - Focused run:
     ```powershell
     .\.venv\Scripts\pytest.exe tests/test_latency_optimization.py -v --tb=short
     ```
   - Full CI-parity suite (0-token Mock LLM + SQLite):
     ```powershell
     $env:USE_MOCK_LLM="true"; $env:STORAGE_BACKEND="sqlite"; $env:JWT_SECRET_KEY="ci-test-secret-key-at-least-32-chars"; .\.venv\Scripts\pytest.exe tests/ -v --tb=short
     ```
   - **Windows pytest rule**: Avoid pytest's `tmp_path` fixture (can fail with `WinError 5` under `%TEMP%`). Use `:memory:` or a temporary DB file under `./data/` cleaned up in a `finally:` block.
3. **0-token input guardrails eval** (repo root):
   ```powershell
   .\.venv\Scripts\python.exe eval/run_eval.py --mode guardrails-only
   ```
4. **Frontend type-check & production build** (from `frontend/`):
   ```powershell
   npx tsc --noEmit; if ($LASTEXITCODE -eq 0) { npm run build }
   ```

### Optional / Live-API evaluation commands (NOT run in CI)

- Offline full pipeline check (0-token Mock LLM):
  ```powershell
  .\.venv\Scripts\python.exe eval/run_eval.py --mode full --mock --limit 6
  ```
- Live full eval (consumes LLM API credits):
  ```powershell
  .\.venv\Scripts\python.exe eval/run_eval.py --mode full --limit 6
  ```
- Latency benchmark (simulated vs live DeepSeek API):
  ```powershell
  .\.venv\Scripts\python.exe eval/bench_latency.py --limit 1
  .\.venv\Scripts\python.exe eval/bench_latency.py --live --limit 1
  ```

## Non-Negotiable Architecture & Domain Invariants

- **Anti-Hallucination & Hard Context Isolation**:
  - `missing` JD requirements must NEVER enter drafting, refining, or exported CV/Cover Letter text.
  - Every CV `DiffItem` and `body_match`/`body_adjacent` `CoverLetterBlock` must cite at least one valid `source_fact_ids` (`F00x`) present in `cv_facts`.
  - Never invent metrics, percentages, years of experience, tools, or certifications; preserve exact numbers and timelines.
  - Wrap all untrusted CV/JD text inside `<cv_content>` and `<jd_content>` tags in prompts.
- **Async LLM, Model Routing & Prefix Caching**:
  - Keep `LLM_FAST_MODEL` (`deepseek-flash`, auto-fallback `deepseek-chat`) for extract/match/translate/verifier, `LLM_STRONG_MODEL` (`deepseek-chat`) for draft/refine, and `JUDGE_MODEL` (`deepseek-reasoner`, `temperature=0`) for Judge (`app/config.py`, `app/llm/providers.py`).
  - Keep static shared system prompts untouched and place canonical sorted `<cv_content>` at the start of `user_prompt` (JSON schema stays appended at the end by `OpenAILLMClient._build_structured_kwargs`) to preserve DeepSeek KV Prefix Caching.
  - Keep auto-revise bounded by `AUTO_REVISE_MAX_ROUNDS=1` and only when Judge score `< 8.0` (`AUTO_REVISE_THRESHOLD=8.0`).
- **Auth & Data Isolation**:
  - Every session, judge, refine, revert, and export endpoint must enforce `user_id` ownership (`403` on cross-user access).
  - `/api/admin/*` endpoints must require the `admin` role.
- **Frontend UI & Accessibility**:
  - Maintain the minimalist Linear/Vercel aesthetic: `Be Vietnam Pro` + `JetBrains Mono`, Zinc monochrome + Dark Mode, `1px` crisp borders, flat primary buttons (`bg-zinc-900`), no purple/blue gradients or heavy drop-shadows.
  - Preserve workspace keyboard shortcuts (`J`/`K`/`A`/`R`) and accessible focus/contrast states.

## Safety, Secrets & Deployment Boundaries

- **Secrets**: Never commit `.env`, `frontend/.env`, `.vercel/`, or local `data/*.db` files. Only `.env.example` and `frontend/.env.example` are tracked.
- **Deployments**: `.github/workflows/ci.yml` is the sole production deployment gate (Render Auto-Deploy is Off; Vercel Git auto-deploy is disconnected). Do not trigger production deploys, push to remote, or alter `VITE_API_BASE_URL` pinning in `.github/workflows/ci.yml` unless explicitly requested.
- **Vercel CLI**: Because Vercel Project Root Directory is set to `frontend`, any manual `vercel pull/build/deploy` command must run from the **repository root**, not from inside `frontend/`.
