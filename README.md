# Budget-Manager

A personal-use daily expense capture and monthly budget manager designed to record real-time transaction proofs from an iPhone (via Apple Shortcuts) and manual web quick-entry, persist them durably in PostgreSQL / Neon DB, and display a fast editorial web ledger.

## Architecture Overview

- **iPhone Capture (`Apple Shortcuts`)**:
  - **Workflow A (`apple_pay`)**: Automatic Wallet Transaction capture.
  - **Workflow B (`sms`)**: Automatic Bank SMS capture with deterministic amount/merchant extraction and verbatim `raw_text` proof preservation.
  - **Workflow C (`shortcut_manual`)**: Interactive manual quick-entry from Home Screen, Action Button, or Siri.
  - Full step-by-step setup: [`docs/iphone-shortcuts-setup.md`](docs/iphone-shortcuts-setup.md).
- **Backend (`FastAPI` + `Pydantic v2` + `psycopg v3`)**:
  - Single-owner Bearer authentication (`hmac.compare_digest`, fail-closed `503` if unset) and sliding-window per-IP rate limiting (`auth.py`).
  - Deterministic `re` + `Decimal` SMS parser (`services/parser.py`) storing monetary amounts as integer `BIGINT amount_cents` (uniform minor-unit=2 scaling).
  - Race-safe idempotent capture via `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING`.
  - Advisory-locked SQL migrations (`backend/app/db/migrate.py`) and Neon `-pooler` compatible connection pooling (`prepare_threshold=None`, `check_connection`).
- **Database (`PostgreSQL 17` / `Neon DB`)**:
  - `expenses`, `monthly_budgets`, and `schema_migrations` tables defined in `backend/app/db/migrations/001_initial.sql`.
  - Non-localhost `DATABASE_URL` strings enforce `sslmode=require` (or `verify-ca`/`verify-full`).
- **Frontend (`React` + `Vite` + `TypeScript`)**:
  - Token verification gate (`TokenGate`, persisted to `localStorage` only after server verification — never baked into `VITE_*` build variables).
  - Timezone-aware monthly summary & budget cap controls (`SummaryStrip`), web quick-entry (`QuickEntryForm`), filterable ledger with expandable `raw_text` proof viewer and inline edit/delete (`ExpenseLedger`), and copyable Shortcut templates (`ShortcutsGuide`).

---

## Local Setup

### Prerequisites
- Python `3.10+` (verified on `3.10.11`)
- Node.js `20+` / `22+` and `npm`
- PostgreSQL `17` locally (for offline development & tests) or a **Neon DB** project

### 1. Environment Configuration

Copy `.env.example` to `.env` (never commit `.env` to git) and configure your values:

```bash
cp .env.example .env
```

Key variables:
- `DATABASE_URL`:
  - **Neon DB (staging/production)**: Use the pooled Neon connection string with `sslmode=require`:
    ```text
    postgresql://<user>:<password>@ep-<endpoint>-pooler.<region>.aws.neon.tech/<dbname>?sslmode=require
    ```
  - **Local PostgreSQL 17 (dev/test)**:
    ```text
    postgresql://postgres:postgres@localhost:5432/budget_manager_test
    ```
- `NEON_DATABASE_URL` *(optional)*: Live Neon DSN used only when explicitly running live Neon E2E smoke checks.
- `CAPTURE_BEARER_TOKEN`: High-entropy personal secret (>= 16–32 chars). Generate one with:
  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(32))"
  ```
- `CORS_ORIGINS`: Comma-separated allowed browser origins (default `http://localhost:5173,http://127.0.0.1:5173`).
- `DEFAULT_CURRENCY`: Fallback 3-letter ISO-4217 currency code (default `MYR`, displayed as `RM`; `"RM"` alias accepted).
- `DEFAULT_TIMEZONE`: Fallback IANA timezone for monthly summaries (default `UTC`).

### 2. Backend Setup & Database Migration

**Windows (PowerShell):**
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python -m pip install --upgrade pip
backend\.venv\Scripts\python -m pip install -r backend\requirements.txt

# Set environment variables for your current session (or load from .env)
$env:DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/budget_manager_test"
$env:CAPTURE_BEARER_TOKEN = "replace-with-your-generated-token"

# Run idempotent SQL migrations
Push-Location backend
.\.venv\Scripts\python -m app.db.migrate
.\.venv\Scripts\python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
Pop-Location
```

**macOS / Linux:**
```bash
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install --upgrade pip
backend/.venv/bin/python -m pip install -r backend/requirements.txt

export DATABASE_URL="postgresql://postgres:postgres@localhost:5432/budget_manager_test"
export CAPTURE_BEARER_TOKEN="replace-with-your-generated-token"

cd backend
.venv/bin/python -m app.db.migrate
.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

> **Neon DB Verification:** To initialize and verify against your Neon DB project, export `DATABASE_URL` to your Neon `-pooler` DSN (with `?sslmode=require`) and run `python -m app.db.migrate` twice; the second run will report `Database schema is up to date (0 migrations applied).`

### 3. Frontend Setup

In a second terminal (`frontend/vite.config.ts` proxies `/api/*` to `http://127.0.0.1:8000` in dev mode):

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`, enter your `CAPTURE_BEARER_TOKEN` in the **Connect** bar, and start logging or viewing expenses.

---

## Testing, Linting & Security Checks

### Backend
From `backend/` (with `DATABASE_URL` pointing to an isolated local `budget_manager_test` database):

```bash
# Lint
ruff check .

# Run automated test suite (from backend/ or with PYTHONPATH=backend)
pytest tests -v

# Dependency vulnerability audit (install pip-audit outside requirements.txt)
pip install pip-audit
pip-audit -r requirements.txt
# PowerShell equivalent:
# .\.venv\Scripts\python -m pip install pip-audit; .\.venv\Scripts\python -m pip_audit -r requirements.txt
```

### Frontend
From `frontend/`:

```bash
npm test
npm run build
npm audit --audit-level=high
```

---

## Security & Documentation

- **iPhone Shortcuts Setup Guide**: [`docs/iphone-shortcuts-setup.md`](docs/iphone-shortcuts-setup.md)
- **Security Threat Model**: [`docs/security-threat-model.md`](docs/security-threat-model.md)
- **Implementation Plan**: [`docs/implementation-plan.md`](docs/implementation-plan.md)
- **Secret Hygiene Rules**:
  - Never commit `.env` or real tokens/DSNs to git (`.gitignore` excludes `.env` and `.env.*` while keeping `.env.example`).
  - Never embed `CAPTURE_BEARER_TOKEN` in `VITE_*` frontend build variables; the UI prompts for the token at runtime and verifies it against `GET /api/v1/expenses/summary` before storing it in `localStorage`.
  - All untrusted `raw_text` SMS proofs and merchant fields are rendered as React text nodes (never `dangerouslySetInnerHTML`) and queried via parameterized `psycopg` SQL with escaped `ILIKE` search patterns.
