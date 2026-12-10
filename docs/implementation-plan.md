# Budget-Manager Expense Capture & Shortcuts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a personal-use-only daily expense capture and monthly budget manager supporting iPhone Apple Shortcuts (Apple Pay, SMS bank notifications, manual quick-entry), a FastAPI + PostgreSQL/Neon DB backend, and a React + Vite TypeScript ledger UI.

**Architecture:** A stateless FastAPI REST API (`/api/v1`) authenticates a single-owner Bearer token with per-IP sliding-window rate limiting, deterministically parses SMS proofs (`raw_text`) with `re` + `Decimal` into integer `amount_cents`, and persists records in PostgreSQL (Neon DB `-pooler` compatible via `psycopg_pool` with `prepare_threshold=None`). A React + Vite TypeScript frontend authenticates via `TokenGate`, displays timezone-aware monthly summaries/budget caps, provides quick-entry and ledger proof inspection/editing, and ships copyable Apple Shortcuts templates.

**Tech Stack:** Python 3.10.11, FastAPI, Pydantic v2, psycopg v3 + psycopg-pool, PostgreSQL 17 / Neon DB, pytest, ruff, pip-audit, React + Vite + TypeScript (strict), Vitest + Testing Library, GitHub Actions.

**Spec:** `SPEC.md` (Teamwork state spec for `feat/expense-capture-shortcuts` off `dev`, baseline `98b9c65`).

## Global Constraints

- Follow strict GitHub branching `main` -> `dev` -> `feat/expense-capture-shortcuts`; never commit feature code directly to `main`, and never delete/overwrite existing branch `capture_expense_shortcuts` without explicit user approval.
- Never commit `.env`, `.env.*` (except `.env.example`), `CAPTURE_BEARER_TOKEN`, or `DATABASE_URL` credentials; never place secrets into `VITE_*` frontend variables or copyable Shortcuts snippets (always `<YOUR_CAPTURE_TOKEN>`).
- Represent all monetary amounts as integer `BIGINT amount_cents` using uniform minor-unit=2 scaling (`amount * 100` rounded via `ROUND_HALF_UP`).
- Enforce `sslmode=require` (or `verify-ca`/`verify-full`) on all non-localhost PostgreSQL DSNs; configure `psycopg_pool.ConnectionPool` with `prepare_threshold=None`, `connect_timeout=10`, and `check=ConnectionPool.check_connection`.
- Fail closed (`503 SERVICE_UNAVAILABLE`) when `CAPTURE_BEARER_TOKEN` is unset/empty; verify tokens via `hmac.compare_digest` (`401` + `WWW-Authenticate: Bearer`); never echo `Authorization`, `raw_text`, or stack tracebacks in error envelopes or logs.
- Render all user/SMS text (`merchant`, `raw_text`, `notes`) as React text nodes only (never `dangerouslySetInnerHTML`), and use `font-variant-numeric: tabular-nums` on monetary amounts, budget totals, and timestamps.

## Review Focus

1. **Multi-number SMS alerts with card suffixes and available balances**: An SMS like `"Card ending in 1234 spent $18.50 at Blue Bottle; Avail Bal $942.10"` must extract `1850` (`Blue Bottle`), not `123400` or `94210`; pinned in Task 3 (`test_parser.py`).
2. **Apple Shortcuts blank variable strings (`""` / `"   "`)**: When a Shortcut sends `"currency": ""` or `"idempotency_key": "   "`, omitting blank-to-`None` coercion would break `^[A-Za-z]{3}$` validation or cause `UNIQUE` collisions on `""`; pinned in Task 2 & Task 6 (`test_shortcuts_payloads.py`).
3. **Timezone month-boundary drift on `GET /api/v1/expenses` and `/summary`**: A purchase at `2026-12-01T02:00:00Z` belongs to `2026-11` in `America/Los_Angeles`, and an invalid `tz` must return `422 VALIDATION_ERROR` (not `500`); pinned in Task 5 (`test_expenses_api.py`).
4. **Search wildcard injection (`%`, `_`, `\`) in `GET /api/v1/expenses?q=...`**: Searching `q="100%"` must match literal `"100%"` via `ILIKE ... ESCAPE '\'` rather than matching every row; pinned in Task 5 (`test_expenses_api.py`).
5. **Unbounded rate-limiter memory or stale `localStorage` token in frontend**: Rate limiter must evict expired IP entries, and `TokenGate` must verify a token via `GET /api/v1/expenses/summary` before persisting to `localStorage` and clear/re-prompt on `401`; pinned in Task 4 (`test_auth_and_health.py`) and Task 7 (`App.test.tsx`).

---

## Milestone 1 — Security Threat Model, Implementation Plan, Repo Hygiene & Backend Database Layer

### Task 1: Repo Hygiene, Threat Model, Implementation Plan, Config & Database Migration Layer

**Files:**
- Create: `.gitignore`
- Create: `.env.example`
- Create: `docs/security-threat-model.md`
- Create: `docs/implementation-plan.md`
- Create: `backend/requirements.txt`
- Create: `backend/pyproject.toml`
- Create: `backend/app/__init__.py`
- Create: `backend/app/config.py`
- Create: `backend/app/db/__init__.py`
- Create: `backend/app/db/connection.py`
- Create: `backend/app/db/migrate.py`
- Create: `backend/app/db/migrations/001_initial.sql`

**Interfaces:**
- Produces (`backend/app/config.py`):
  - `enforce_sslmode(dsn: str) -> str`
  - `Settings(database_url: str, capture_bearer_token: str, cors_origins: list[str], default_currency: str, default_timezone: str, rate_limit_capture_per_min: int, rate_limit_auth_fail_per_min: int)`
  - `load_settings() -> Settings`, `get_settings() -> Settings`
- Produces (`backend/app/db/connection.py`):
  - `get_pool(dsn: str | None = None) -> ConnectionPool`
  - `close_pool() -> None`
  - `get_conn(dsn: str | None = None) -> Iterator[psycopg.Connection]`
- Produces (`backend/app/db/migrate.py`):
  - `ADVISORY_LOCK_ID = 78421091`
  - `run_migrations(dsn_or_conn: str | psycopg.Connection | None = None) -> list[str]`

- [ ] **Step 1: Add `.gitignore`, `.env.example`, `docs/security-threat-model.md`, and `docs/implementation-plan.md`**
  Document all required environment variables, complete the repo-grounded threat model (`TM-001`..`TM-008` + Mermaid diagram), and record this plan.

- [ ] **Step 2: Create `backend/requirements.txt` and `backend/pyproject.toml`**
  Pin FastAPI, Uvicorn, Pydantic v2, `psycopg[binary]>=3.2,<4`, `psycopg-pool>=3.2,<4`, `tzdata>=2024.1`, `httpx`, `pytest`, `ruff`, and `pip-audit`; configure Ruff (`line-length = 100`, `target-version = "py310"`) and Pytest (`pythonpath = ["."]`, `testpaths = ["tests"]`).

- [ ] **Step 3: Implement `backend/app/config.py`, `backend/app/db/connection.py`, `backend/app/db/migrations/001_initial.sql`, and `backend/app/db/migrate.py`**
  Enforce `sslmode=require` on non-localhost DSNs, initialize `ConnectionPool` with `prepare_threshold=None`, `connect_timeout=10`, and `ConnectionPool.check_connection`, and protect SQL migrations with `pg_advisory_lock(78421091)`.

- [ ] **Step 4: Provision `backend/.venv`, create `budget_manager_test`, and verify idempotent migrations + lint**
  Run:
  - `python -m venv backend/.venv` and `backend/.venv/Scripts/python -m pip install -r backend/requirements.txt`
  - Run `python -m app.db.migrate` **twice** from `backend/` against `budget_manager_test` (first run applies `001_initial.sql`; second run applies `0` migrations).
  - Run `backend/.venv/Scripts/python -m ruff check backend` (expected: `All checks passed!`).

---

## Milestone 2 — Backend Parser, Auth, REST API & Automated Test Suite

### Task 2: Pydantic Input Schemas & Normalization

**Files:**
- Create: `backend/app/schemas.py`
- Test: `backend/tests/test_shortcuts_payloads.py`

**Interfaces:**
- Consumes (`backend/app/config.py`): `Settings`
- Produces (`backend/app/schemas.py`):
  - `ExpenseSource = Literal["apple_pay", "sms", "shortcut_manual", "web_manual"]`
  - `ParseStatus = Literal["structured", "parsed", "needs_review"]`
  - `CaptureExpenseRequest`, `UpdateExpenseRequest`, `ExpenseOut`, `CaptureExpenseResponse`, `ExpenseListResponse`
  - `BudgetPutRequest`, `BudgetOut`, `CurrencySummaryOut`, `CategorySummaryOut`, `SourceSummaryOut`, `ExpenseSummaryResponse`
  - `ErrorDetail`, `ErrorBody`, `ErrorResponse`
  - `normalize_amount_to_cents(value: Decimal | int | float | str) -> int`

- [ ] **Step 1: Write failing schema normalization tests in `backend/tests/test_shortcuts_payloads.py`**
  Assert blank-string coercion (`""`, `"   "` -> `None`) for optional strings, string amount parsing (`"$18.50"`, `"1,234.50"` -> `1850`, `123450`), `NaN`/`Inf`/zero rejection, and `amount` vs `amount_cents` mismatch rejection (`422`).

- [ ] **Step 2: Run pytest to verify failure**
  Run: `backend/.venv/Scripts/python -m pytest backend/tests/test_shortcuts_payloads.py -v`

- [ ] **Step 3: Implement `backend/app/schemas.py`**
  Use `ConfigDict(extra="ignore")` on `CaptureExpenseRequest`, pre-validators to trim/coerce blank strings to `None`, `Decimal` with `ROUND_HALF_UP` for uniform minor-unit=2 scaling (`<= 1_000_000_000` cents), and UTC normalization for `occurred_at`.

- [ ] **Step 4: Run pytest to verify schema tests pass**
  Run: `backend/.venv/Scripts/python -m pytest backend/tests/test_shortcuts_payloads.py -v`

### Task 3: Deterministic SMS / Message Parser

**Files:**
- Create: `backend/app/services/__init__.py`
- Create: `backend/app/services/parser.py`
- Test: `backend/tests/test_parser.py`

**Interfaces:**
- Produces (`backend/app/services/parser.py`):
  - `class UnparseableAmountError(ValueError)`
  - `@dataclass(frozen=True) class ParsedExpense(amount_cents: int, currency: str, merchant: str, parse_status: Literal["structured", "parsed", "needs_review"])`
  - `parse_expense_inputs(*, raw_text: str | None, amount_cents: int | None, currency: str | None, merchant: str | None, default_currency: str = "USD") -> ParsedExpense`

- [ ] **Step 1: Write failing parser tests in `backend/tests/test_parser.py`**
  Test: multi-number SMS excluding card suffix (`ending in 1234`) and balance (`Avail Bal $942.10`), currency detection (`CA$`, `€`, `£`, `RMB`/`￥`, `¥`+`JPY`, `$` fallback), ordered merchant extraction (`at ...`, `paid ... to ...`, `merchant: ...`, `在...消费`), `"Unknown Merchant"` + `"needs_review"` fallback, and `UnparseableAmountError` when no positive transaction amount exists.

- [ ] **Step 2: Run pytest to verify failure**
  Run: `backend/.venv/Scripts/python -m pytest backend/tests/test_parser.py -v`

- [ ] **Step 3: Implement `backend/app/services/parser.py`**
  Use linear non-backtracking regexes, `Decimal(..., ROUND_HALF_UP)`, exclusion of card-suffix/balance numbers, and deterministic `parse_status` resolution (`"structured"`, `"parsed"`, `"needs_review"`).

- [ ] **Step 4: Run pytest to verify parser tests pass**
  Run: `backend/.venv/Scripts/python -m pytest backend/tests/test_parser.py -v`

### Task 4: Bearer Auth, Sliding-Window Rate Limiter & Health Endpoint

**Files:**
- Create: `backend/app/auth.py`
- Create: `backend/app/routes/__init__.py`
- Create: `backend/app/routes/health.py`
- Create: `backend/app/main.py` (initial app + error handlers + auth/health)
- Create: `backend/tests/__init__.py`
- Create: `backend/tests/conftest.py`
- Create: `backend/tests/test_auth_and_health.py`

**Interfaces:**
- Consumes (`backend/app/config.py`): `Settings`, `load_settings`
- Consumes (`backend/app/db/connection.py`): `get_conn`, `get_pool`, `close_pool`
- Consumes (`backend/app/db/migrate.py`): `run_migrations`
- Produces (`backend/app/auth.py`):
  - `SlidingWindowRateLimiter` (bounded IP buckets with stale eviction)
  - `require_bearer_token(request: Request) -> str`
  - `enforce_capture_rate_limit(request: Request) -> None`
  - `reset_rate_limiters() -> None`
- Produces (`backend/app/main.py`):
  - `create_app() -> FastAPI`, `app: FastAPI`

- [ ] **Step 1: Create `backend/tests/conftest.py` and failing tests in `backend/tests/test_auth_and_health.py`**
  Configure test fixture running `run_migrations()` against `budget_manager_test` and truncating `expenses`/`monthly_budgets` per test; test unauthenticated `GET /api/v1/health`, `503` when `CAPTURE_BEARER_TOKEN` is unset, `401` + `WWW-Authenticate: Bearer` on bad token, `429 RATE_LIMITED` + `Retry-After` after 20 auth failures and 60 captures, and uniform JSON error envelope with zero `Authorization`/`raw_text` leakage.

- [ ] **Step 2: Run pytest to verify failure**
  Run: `backend/.venv/Scripts/python -m pytest backend/tests/test_auth_and_health.py -v`

- [ ] **Step 3: Implement `backend/app/auth.py`, `backend/app/routes/health.py`, and `backend/app/main.py`**
  Implement `hmac.compare_digest`, fail-closed `503`, `CORSMiddleware` from `settings.cors_origins`, lifespan hook (`run_migrations()` + `close_pool()`), and custom FastAPI exception handlers.

- [ ] **Step 4: Run pytest to verify auth & health tests pass**
  Run: `backend/.venv/Scripts/python -m pytest backend/tests/test_auth_and_health.py -v`

### Task 5: Expenses & Monthly Budgets REST Endpoints

**Files:**
- Create: `backend/app/routes/expenses.py`
- Create: `backend/app/routes/budgets.py`
- Modify: `backend/app/main.py` (register `expenses` and `budgets` routers)
- Create: `backend/tests/test_expenses_api.py`
- Modify: `backend/tests/test_shortcuts_payloads.py` (end-to-end payload tests for all 3 Apple Shortcuts workflows)

**Interfaces:**
- Consumes: `get_conn`, `load_settings`, `require_bearer_token`, `enforce_capture_rate_limit`, `parse_expense_inputs`, `schemas.*`
- Produces:
  - `POST /api/v1/expenses/capture` (`201` / `200` deduplicated)
  - `GET /api/v1/expenses` (filters: `month`, `tz`, `source`, `category`, `currency`, `parse_status`, `q`, `limit`, `offset`)
  - `GET /api/v1/expenses/summary` (`month`, `tz`, `totals_by_currency`, `by_category`, `by_source`, `needs_review_count`)
  - `PATCH /api/v1/expenses/{id}` (auto-promotes `needs_review` -> `structured` when merchant resolved; `raw_text` immutable)
  - `DELETE /api/v1/expenses/{id}`
  - `PUT /api/v1/budgets/{month}`

- [ ] **Step 1: Write failing API tests in `backend/tests/test_expenses_api.py` and `backend/tests/test_shortcuts_payloads.py`**
  Cover `POST` capture (`201` + `200 deduplicated: true` via header/body `idempotency_key`), `422 UNPARSEABLE_AMOUNT`, timezone `tz` month boundary filtering (`2026-12-01T02:00:00Z` in `America/Los_Angeles` vs `UTC`), invalid `tz -> 422`, `q` wildcard escaping (`100%`), budget with 0 expenses included in `summary`, `PATCH` auto-promotion & immutable `raw_text`, `DELETE`, and all 3 Apple Shortcuts workflows.

- [ ] **Step 2: Run pytest to verify failure**
  Run: `backend/.venv/Scripts/python -m pytest backend/tests/test_expenses_api.py backend/tests/test_shortcuts_payloads.py -v`

- [ ] **Step 3: Implement `backend/app/routes/expenses.py`, `backend/app/routes/budgets.py`, and wire routers in `backend/app/main.py`**
  Use `psycopg` `%s` parameterized SQL exclusively, `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING RETURNING *`, `ZoneInfo(tz)` UTC bounds, and `ILIKE %s ESCAPE '\'`.

- [ ] **Step 4: Run full backend verification**
  Run:
  - `backend/.venv/Scripts/python -m ruff check backend`
  - `backend/.venv/Scripts/python -m pytest backend/tests -v`
  - `backend/.venv/Scripts/python -m pip_audit -r backend/requirements.txt`

---

## Milestone 3 — React + Vite + TypeScript Frontend & Tests

### Task 6: Vite Project Scaffold, Design Tokens & Typed API Client

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/package-lock.json`
- Create: `frontend/index.html`
- Create: `frontend/tsconfig.json`
- Create: `frontend/tsconfig.app.json`
- Create: `frontend/tsconfig.node.json`
- Create: `frontend/vite.config.ts`
- Create: `frontend/src/styles/tokens.css`
- Create: `frontend/src/styles/app.css`
- Create: `frontend/src/types/expense.ts`
- Create: `frontend/src/api/client.ts`

**Interfaces:**
- Produces (`frontend/src/types/expense.ts`): `Expense`, `ExpenseSource`, `ParseStatus`, `ExpenseListResponse`, `ExpenseSummaryResponse`, `CaptureExpenseInput`, `UpdateExpenseInput`, `BudgetOut`, `ApiErrorPayload`
- Produces (`frontend/src/api/client.ts`): `ApiClientError`, `getStoredToken`, `setStoredToken`, `clearStoredToken`, `fetchSummary`, `fetchExpenses`, `captureExpense`, `updateExpense`, `deleteExpense`, `upsertBudget`

- [ ] **Step 1: Initialize `frontend/` configs, design tokens (`tokens.css`), and strict TypeScript models (`expense.ts`)**
  Include exact CSS variables from `SPEC.md` Section 4.1 (`#FBFBF9`, `#FFFFFF`, `#F3F2EE`, `#E4E3DD`, `#161615`, `#5C5C58`, `#0F766E`, `#B45309`, `#B91C1C`) and `/api` Vite proxy to `http://127.0.0.1:8000`.

- [ ] **Step 2: Implement `frontend/src/api/client.ts`**
  Read `bm_api_token` from `localStorage`, pass `tz = Intl.DateTimeFormat().resolvedOptions().timeZone` on list/summary calls, and surface structured `ApiClientError` including `401` handling.

### Task 7: UI Components, App Shell & Automated Frontend Tests

**Files:**
- Create: `frontend/src/main.tsx`
- Create: `frontend/src/App.tsx`
- Create: `frontend/src/components/TokenGate.tsx`
- Create: `frontend/src/components/SummaryStrip.tsx`
- Create: `frontend/src/components/QuickEntryForm.tsx`
- Create: `frontend/src/components/ExpenseLedger.tsx`
- Create: `frontend/src/components/ShortcutsGuide.tsx`
- Create: `frontend/src/test/setup.ts`
- Create: `frontend/src/test/App.test.tsx`

**Interfaces:**
- Consumes: `frontend/src/api/client.ts`, `frontend/src/types/expense.ts`

- [ ] **Step 1: Write failing component/integration tests in `frontend/src/test/App.test.tsx`**
  Test: `TokenGate` verifies token via `GET /api/v1/expenses/summary` before storing in `localStorage` and handles `401` disconnect; `QuickEntryForm` submits `source: "web_manual"`; `ExpenseLedger` renders `raw_text` safely as text (no HTML execution), supports inline `PATCH` and confirmed `DELETE`; `ShortcutsGuide` never interpolates stored token (uses `<YOUR_CAPTURE_TOKEN>`).

- [ ] **Step 2: Run Vitest to verify failure**
  Run: `cd frontend; npm install; npm test`

- [ ] **Step 3: Implement `TokenGate.tsx`, `SummaryStrip.tsx`, `QuickEntryForm.tsx`, `ExpenseLedger.tsx`, `ShortcutsGuide.tsx`, `App.tsx`, and `main.tsx`**
  Ensure tabular numerals (`tabular-nums`), responsive mobile-first layout, and zero `dangerouslySetInnerHTML`.

- [ ] **Step 4: Verify frontend tests, TypeScript build, and security audit**
  Run:
  - `cd frontend; npm test`
  - `cd frontend; npm run build`
  - `cd frontend; npm audit --audit-level=high`

---

## Milestone 4 — iPhone Shortcuts Documentation, README, CI Pipeline & Phase 6 Ship

### Task 8: Shortcuts Setup Guide, README, CI Workflow & Final Verification

**Files:**
- Create: `docs/iphone-shortcuts-setup.md`
- Modify: `README.md`
- Create: `.github/workflows/ci.yml`

**Interfaces:**
- Cross-checks: `backend/tests/test_shortcuts_payloads.py`, `frontend/src/components/ShortcutsGuide.tsx`

- [ ] **Step 1: Author `docs/iphone-shortcuts-setup.md` and update `README.md`**
  Document Workflows A (Apple Pay), B (SMS), and C (Manual Quick-Entry) matching `SPEC.md` Section 5 and `test_shortcuts_payloads.py` field-for-field using `<YOUR_CAPTURE_TOKEN>`, plus local setup and Neon DB verification instructions.

- [ ] **Step 2: Create `.github/workflows/ci.yml`**
  Trigger on PRs and pushes to `dev` and `main`; run backend job (Postgres 17 service, `ruff`, `pytest`, `pip-audit`) and frontend job (`npm ci`, `npm test`, `npm run build`, `npm audit --audit-level=high`).

- [ ] **Step 3: Run final Phase 6 verification & Obsidian memory sync**
  Verify all backend/frontend tests, builds, `pip-audit`, `npm audit`, and `git status`; save verified architecture to `02_Projects/Budget-Manager.md` in Obsidian; notify Jin for PR review (`feat/expense-capture-shortcuts -> dev`) and deployment confirmation.
