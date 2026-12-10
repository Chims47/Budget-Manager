# Budget-Manager Security Threat Model

## Executive summary

Budget-Manager is a single-owner personal expense capture and monthly budget web application composed of an iPhone Apple Shortcuts client, a React + Vite TypeScript frontend, a Python FastAPI backend, and a PostgreSQL database (Neon DB in production/staging; local PostgreSQL 17 for isolated testing). The primary security risks center on protecting the shared bearer secret (`CAPTURE_BEARER_TOKEN`), securing untrusted transaction proof strings (`raw_text`) flowing from iPhone SMS/Apple Pay automations into PostgreSQL and the React ledger UI, and ensuring encrypted, pooler-safe database connectivity without exposing credentials or PII in logs, error payloads, or static frontend bundles. Because the application is single-owner with no multi-tenant isolation or OAuth login, compromise of `CAPTURE_BEARER_TOKEN` or `DATABASE_URL` yields full read/write/delete access to all personal transaction records.

## Scope and assumptions

- **In-scope (implemented in Milestone 1)**:
  - Environment configuration and non-localhost TLS enforcement (`backend/app/config.py`: `Settings`, `enforce_sslmode`, `load_settings`).
  - PostgreSQL connection pooling and PgBouncer transaction-mode settings (`backend/app/db/connection.py`: `get_pool`, `get_conn`, `close_pool`).
  - Schema and advisory-lock migration runner (`backend/app/db/migrations/001_initial.sql`, `backend/app/db/migrate.py`: `run_migrations`, `ADVISORY_LOCK_ID`).
  - Secret hygiene configuration (`.gitignore`, `.env.example`).
- **In-scope (planned in Milestones 2–4 per `SPEC.md`)**:
  - Bearer authentication, rate limiting, and API routes (`backend/app/auth.py`, `backend/app/main.py`, `backend/app/routes/health.py`, `backend/app/routes/expenses.py`, `backend/app/routes/budgets.py`).
  - Deterministic SMS parser and input validation (`backend/app/services/parser.py`, `backend/app/schemas.py`).
  - React + Vite browser UI (`frontend/src/api/client.ts`, `frontend/src/components/TokenGate.tsx`, `frontend/src/components/ExpenseLedger.tsx`, `frontend/src/components/ShortcutsGuide.tsx`).
  - GitHub Actions CI pipeline (`.github/workflows/ci.yml`).
- **Out-of-scope**:
  - Multi-user accounts, OAuth/OIDC, RBAC, bank OAuth/Plaid integrations, receipt OCR/LLM classification, and multi-currency FX conversion (`SPEC.md` Section 1.4).
  - Underlying iOS Shortcuts runtime security, Apple Push/Wallet OS protections, and Neon/hosting provider infrastructure internals.
- **Explicit assumptions**:
  1. Production and staging traffic between iPhone Shortcuts / browser clients and the FastAPI backend is terminated over HTTPS by the deployment platform.
  2. `CAPTURE_BEARER_TOKEN` is provisioned as a high-entropy random secret (>= 16 characters) via runtime environment variables and is never placed in `VITE_*` build-time variables.
  3. The FastAPI backend is exposed on the public internet (or a private tunnel) so iPhone Shortcuts can reach `POST /api/v1/expenses/capture` away from the home LAN.
  4. Automated tests run against an isolated local PostgreSQL 17 database (`budget_manager_test`), while live Neon DB E2E checks run only when `NEON_DATABASE_URL` is explicitly supplied.
- **Open questions that would materially change risk ranking**:
  1. Will the deployed FastAPI API sit behind a reverse proxy or platform firewall (e.g., Cloudflare Access / rate-limit WAF) that alters `request.client.host` (requiring trusted `X-Forwarded-For` handling)?
  2. Will the production frontend be hosted on the same origin as the API or on a separate domain requiring cross-origin `CORS_ORIGINS`?
  3. What backup/retention policy is enabled on the Neon DB project for accidental or unauthorized `DELETE /api/v1/expenses/{id}` recovery?

## System model

### Primary components

- **iPhone Apple Shortcuts Clients** (external trigger): Three personal iOS Shortcuts workflows (Wallet Transaction automation, SMS/Message automation, and manual Quick Entry) sending HTTPS `POST` requests with JSON payloads and a static Bearer token (`SPEC.md` Sections 1.2, 5).
- **React + Vite Frontend** (planned Milestone 3): Single-page ledger application served as static assets; prompts the owner for the Bearer token (`TokenGate`), stores it in browser `localStorage` (`bm_api_token`) only after verifying against `GET /api/v1/expenses/summary`, and renders expenses via React text nodes (`SPEC.md` Section 4).
- **FastAPI Backend** (Milestone 1 config/DB + planned Milestone 2 API): Stateless Python 3.10 service validating Bearer tokens via `hmac.compare_digest`, enforcing per-IP sliding-window rate limits, parsing SMS text deterministically with `re` + `Decimal`, and querying PostgreSQL (`backend/app/config.py`, `backend/app/db/connection.py`, `SPEC.md` Section 3).
- **PostgreSQL / Neon DB** (Milestone 1 schema): Stores `schema_migrations`, `expenses` (including immutable `raw_text` SMS proofs and integer `amount_cents`), and `monthly_budgets` (`backend/app/db/migrations/001_initial.sql`).
- **CI / Dev Tooling**: GitHub Actions running `ruff`, `pytest`, `pip-audit`, `vitest`, `vite build`, and `npm audit` against ephemeral PostgreSQL 17 (`SPEC.md` Section 6).

### Data flows and trust boundaries

1. **iPhone Shortcuts -> FastAPI Backend** (`TB-1`):
   - **Data crossing**: `Authorization: Bearer` header, optional `Idempotency-Key` header, transaction metadata (`amount`, `currency`, `merchant`, `card_name`, `occurred_at`), and untrusted bank/SMS `raw_text` strings (up to 2,000 chars).
   - **Channel**: HTTPS (`POST /api/v1/expenses/capture`).
   - **Security guarantees & validation**: TLS in transit; `hmac.compare_digest` Bearer verification (planned `backend/app/auth.py`, fail-closed `503` if token unset); sliding-window per-IP rate limiting (60 captures/min, 20 auth failures/min); Pydantic v2 strict bounds, blank-string-to-`None` coercion, and `ROUND_HALF_UP` currency normalization (planned `backend/app/schemas.py`).
2. **Browser (React SPA) -> FastAPI Backend** (`TB-2`):
   - **Data crossing**: `Origin` header, `Authorization: Bearer` header from `localStorage`, query filters (`month`, `tz`, `q`, `source`, `category`, `currency`, `limit`, `offset`), expense edits (`PATCH`), deletes (`DELETE`), and budget caps (`PUT`).
   - **Channel**: HTTPS (`GET`/`POST`/`PATCH`/`DELETE`/`PUT` under `/api/v1/*`).
   - **Security guarantees & validation**: Explicit `CORS_ORIGINS` allowlist loaded in `backend/app/config.py:load_settings` (no wildcard `*` with credentials); `zoneinfo.ZoneInfo` timezone validation; `ILIKE` wildcard escaping (`%`, `_`, `\`) for search parameter `q`; UUID4 path parameter typing; React text-node rendering preventing stored XSS from `raw_text`.
3. **FastAPI Backend -> PostgreSQL / Neon DB** (`TB-3`):
   - **Data crossing**: DB credentials (`DATABASE_URL`), parameterized SQL queries, integer `amount_cents` (`BIGINT`), `raw_text`, `idempotency_key`, and advisory lock ID `78421091`.
   - **Channel**: PostgreSQL wire protocol over TLS (`sslmode=require` enforced for all non-localhost DSNs in `backend/app/config.py:enforce_sslmode`).
   - **Security guarantees & validation**: `psycopg` v3 parameterized queries (`%s` placeholders); `prepare_threshold=None` and `ConnectionPool.check_connection` in `backend/app/db/connection.py:get_pool`; `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING` race-safe deduplication; `CHECK` constraints in `backend/app/db/migrations/001_initial.sql`; advisory-locked transactional migrations in `backend/app/db/migrate.py:run_migrations`.
4. **Developer / CI Environment -> Source Repository & Runtime** (`TB-4`):
   - **Data crossing**: Source commits, `.env` secrets, `backend/.venv` / `node_modules` dependencies, and local/CI DB credentials.
   - **Channel**: Git CLI, GitHub Actions runner, `pip`/`npm`.
   - **Security guarantees & validation**: `.gitignore` excludes `.env`, `.env.*` (except `.env.example`), `backend/.venv/`, and logs; `pip-audit` and `npm audit --audit-level=high` in CI.

#### Diagram

```mermaid
flowchart LR
  subgraph UntrustedClients
    IPhone["iPhone Shortcuts"]
    Browser["Browser React App"]
  end

  subgraph AppRuntime
    API["FastAPI Backend"]
    Parser["SMS Parser and Validator"]
  end

  subgraph DataTier
    Pool["Psycopg Connection Pool"]
    DB["Neon PostgreSQL DB"]
  end

  IPhone -->|HTTPS Bearer JSON| API
  Browser -->|HTTPS CORS Bearer JSON| API
  API -->|Validate and parse| Parser
  Parser -->|Parameterized SQL| Pool
  Pool -->|TLS sslmode require| DB
```

## Assets and security objectives

| Asset | Why it matters | Security objective (C/I/A) |
|---|---|---|
| `CAPTURE_BEARER_TOKEN` (`backend/app/config.py:Settings`) | Grants full read, capture, edit, budget, and delete capability across all `/api/v1/*` routes except `/health`. | Confidentiality, Integrity |
| `DATABASE_URL` / `NEON_DATABASE_URL` (`backend/app/config.py:Settings`) | Contains PostgreSQL/Neon DB credentials allowing direct bypass of API auth, rate limits, and `raw_text` immutability. | Confidentiality |
| `expenses` table & `raw_text` SMS proofs (`backend/app/db/migrations/001_initial.sql`) | Contains sensitive personal financial history (amounts, merchants, card names, timestamps, verbatim bank SMS texts). | Confidentiality, Integrity, Availability |
| `monthly_budgets` table (`backend/app/db/migrations/001_initial.sql`) | Tracks personal monthly spending caps per currency. | Integrity, Availability |
| FastAPI capture availability & `idempotency_key` index | Automated iPhone Wallet/SMS shortcuts fire asynchronously; downtime or duplicate inserts corrupt daily ledger accuracy. | Integrity, Availability |

## Attacker model

### Capabilities

- **Unauthenticated internet attacker**: Can send arbitrary HTTP requests to `/api/v1/health` and attempt brute-force, credential-stuffing, oversized JSON, or malformed query/path payloads against `/api/v1/*` endpoints.
- **Untrusted SMS sender / third-party merchant string**: Can send crafted SMS text to the owner's iPhone (captured by an overly broad SMS Shortcut filter) containing unexpected numbers, regex edge cases, `ILIKE` wildcards (`%`, `_`), or HTML/script payloads (`<script>...`) inside `raw_text` or `merchant`.
- **Malicious third-party website visited in owner's browser**: Can attempt cross-origin XHR/fetch requests against the FastAPI API or exploit XSS if any existed in the React UI to steal `localStorage.getItem("bm_api_token")`.
- **Local/CI observer on shared logs or git history**: Can read git commits, CI logs, or browser build artifacts if secrets were accidentally committed or leaked into `VITE_*` variables or error tracebacks.

### Non-capabilities

- Cannot compromise the owner's unlocked iPhone OS / Apple Shortcuts sandbox directly (device physical theft is outside network threat scope, though revoking `CAPTURE_BEARER_TOKEN` mitigates lost-device exposure).
- Cannot bypass TLS 1.2+ cryptography on Neon DB (`sslmode=require`) or HTTPS endpoints without holding private keys or CA compromise.
- Cannot invoke multi-tenant horizontal privilege escalation because the system has a single owner and no multi-user data model (`SPEC.md` Section 1.4).

## Entry points and attack surfaces

| Surface | How reached | Trust boundary | Notes | Evidence (repo path / symbol) |
|---|---|---|---|---|
| `GET /api/v1/health` | Unauthenticated HTTP GET | `TB-1` / `TB-2` | Executes lightweight DB check; must never expose DSN, hostnames, or stack traces on `503`. | Planned `backend/app/routes/health.py` (`SPEC.md` 3.5) |
| `POST /api/v1/expenses/capture` | Bearer-authenticated HTTP POST | `TB-1` / `TB-2` | Accepts structured fields and untrusted `raw_text` up to 2,000 chars; subject to 60/min capture limit and `ON CONFLICT` idempotency. | Planned `backend/app/routes/expenses.py`, `backend/app/services/parser.py` (`SPEC.md` 3.4, 3.5) |
| `GET /api/v1/expenses` & `/summary` | Bearer-authenticated HTTP GET | `TB-2` | Accepts `month`, `tz`, `q`, `limit`, `offset`; risks `ILIKE` wildcard abuse, invalid `ZoneInfo`, or unbounded pagination if unchecked. | Planned `backend/app/routes/expenses.py` (`SPEC.md` 3.5) |
| `PATCH` / `DELETE /api/v1/expenses/{id}` & `PUT /api/v1/budgets/{month}` | Bearer-authenticated HTTP | `TB-2` | Mutates or deletes records; `raw_text` must remain immutable proof; `DELETE` requires explicit UI confirmation. | Planned `backend/app/routes/expenses.py`, `backend/app/routes/budgets.py` (`SPEC.md` 3.5) |
| Browser token store & Shortcuts guide | React UI in browser | `TB-2` | `localStorage` (`bm_api_token`) accessible to any same-origin XSS; Shortcuts snippets must use `<YOUR_CAPTURE_TOKEN>` placeholder. | Planned `frontend/src/components/TokenGate.tsx`, `ShortcutsGuide.tsx` (`SPEC.md` 4.2) |
| Environment & DB DSN loader | Process env at startup / request | `TB-3` / `TB-4` | Enforces `sslmode=require` on non-localhost DSNs; validates `DEFAULT_CURRENCY`, `DEFAULT_TIMEZONE`, and positive rate limits. | `backend/app/config.py:enforce_sslmode`, `load_settings` |
| Connection pool & advisory-locked migrations | Internal DB client | `TB-3` | Uses `prepare_threshold=None` for Neon PgBouncer and `pg_advisory_lock(78421091)` during schema setup. | `backend/app/db/connection.py:get_pool`, `backend/app/db/migrate.py:run_migrations` |

## Top abuse paths

1. **Bearer token brute-force -> full financial ledger exfiltration & deletion**:
   Attacker discovers API hostname -> sends high-rate guesses to `GET /api/v1/expenses` -> if rate limiting or constant-time check is absent, recovers weak `CAPTURE_BEARER_TOKEN` -> downloads `raw_text` SMS proofs and deletes records.
2. **Untrusted SMS payload -> ReDoS or stored XSS in ledger UI**:
   Spam/crafted SMS triggers iOS Message automation -> Shortcut posts `raw_text` containing pathological regex input or `<img onerror=...>` to `POST /api/v1/expenses/capture` -> either exhausts backend CPU during parsing or executes JS in owner's browser when viewing proof, stealing `bm_api_token` from `localStorage`.
3. **Secret leakage via frontend bundle or git commit -> unauthorized DB/API takeover**:
   Developer places `CAPTURE_BEARER_TOKEN` in `VITE_*` env or commits `.env` -> anyone loading static JS bundle or reading repo extracts token or `DATABASE_URL` -> direct unauthorized access to API or Neon DB.
4. **Weak/plaintext DB connection string -> credential & transaction interception**:
   Operator configures remote Neon `DATABASE_URL` with `sslmode=disable` or omits `sslmode` -> network path observer sniffs DB credentials or financial inserts in transit.
5. **Proxy header spoofing or unbounded memory in per-IP rate limiter -> DoS / rate-limit bypass**:
   Attacker rotates spoofed headers (if trusted blindly) or floods from many IPs -> either bypasses 20/min auth-failure limit or causes unbounded in-memory dict growth in the rate-limiter state.
6. **Concurrent startup / migration race -> partial schema or pooler errors**:
   Multiple worker processes or deploy hooks start simultaneously -> without `pg_advisory_lock` and `prepare_threshold=None`, migrations collide or Neon PgBouncer transaction pooling fails with `DuplicatePreparedStatement`.

## Threat model table

| Threat ID | Threat source | Prerequisites | Threat action | Impact | Impacted assets | Existing controls (evidence) | Gaps | Recommended mitigations | Detection ideas | Likelihood | Impact severity | Priority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TM-001 | Remote internet attacker | API endpoint is reachable; attacker lacks `CAPTURE_BEARER_TOKEN`. | Brute-force `Authorization: Bearer` tokens or send requests when server is misconfigured with empty token. | Unauthorized read/modify/delete of all personal expenses and budgets. | `CAPTURE_BEARER_TOKEN`, `expenses`, `monthly_budgets` | `SPEC.md` 3.5 requires `hmac.compare_digest`, fail-closed `503` when token unset, and 20 failures/60s rate limit (planned `backend/app/auth.py`). | Milestone 2 `auth.py` not yet implemented; weak user-chosen tokens remain possible if `<16` chars. | Implement `auth.py` fail-closed `503` + `hmac.compare_digest` + sliding-window cap with bounded IP map eviction; document `>=32` byte random token generation in `.env.example` / `README.md`. | Alert on sustained `429 RATE_LIMITED` spikes or >20 `401` responses/min in server logs (logging IP + path, never token). | Medium | High | high |
| TM-002 | Untrusted SMS sender / third-party web content | Owner's iOS SMS automation forwards an untrusted message containing HTML/JS or `ILIKE` wildcards (`%`, `_`). | Inject `<script>`/`<img onerror>` into `raw_text` or `merchant`, or send regex-backtracking strings to `parser.py` and `q` search. | Stored XSS steals `bm_api_token` from `localStorage`; ReDoS degrades API availability; unescaped `q` leaks full-table matches. | `CAPTURE_BEARER_TOKEN` (`localStorage`), `expenses`, API availability | `SPEC.md` 2.2 & 3.5 require React text-node-only rendering (no `dangerouslySetInnerHTML`), `raw_text` <= 2000 chars, `q` <= 100 chars with `ILIKE` escaping. | Milestone 2 `parser.py`/`routes/expenses.py` and Milestone 3 React components not yet implemented. | Keep parser regexes linear/bounded (avoid nested quantifiers); escape `\`, `%`, `_` in `q`; audit frontend for zero `dangerouslySetInnerHTML` and CSP headers in deployment. | Monitor capture endpoint latency (p99 > 500ms) and `422` parser error rates. | Medium | High | high |
| TM-003 | Developer / build misconfiguration | Secrets placed in `.env` or `VITE_*` variables or rendered into Shortcuts copy-paste UI. | Commit `.env` to git, bundle `CAPTURE_BEARER_TOKEN` into `frontend/dist`, or interpolate live `localStorage` token into `ShortcutsGuide.tsx`. | Public exposure of `DATABASE_URL` or `CAPTURE_BEARER_TOKEN` in git history, static JS, or screenshots. | `DATABASE_URL`, `CAPTURE_BEARER_TOKEN` | `.gitignore` blocks `.env`, `.env.*` (allowing `.env.example`); `.env.example` uses placeholders; `SPEC.md` 4.2 mandates `<YOUR_CAPTURE_TOKEN>` placeholder. | Pre-commit / CI secret scanning is not yet configured in `.github/workflows/ci.yml`. | Add CI check ensuring no `.env` files are tracked and `frontend/dist` contains no secret patterns; verify `ShortcutsGuide.tsx` never interpolates `token` in Milestone 3 tests. | Low | Critical | high |
| TM-004 | Network observer on DB path | Operator configures a non-localhost `DATABASE_URL` without `sslmode=require` or with `sslmode=disable`. | Intercept or tamper with DB credentials and financial records between FastAPI and Neon DB. | Exposure or tampering of DB credentials and all stored expenses. | `DATABASE_URL`, `expenses`, `monthly_budgets` | `backend/app/config.py:enforce_sslmode` normalizes missing `sslmode` to `require` and rejects `disable`/`allow`/`prefer`; `backend/app/db/connection.py:_resolve_dsn` and `migrate.py:run_migrations` both invoke `enforce_sslmode`. | `verify-full` with pinned root CA is optional rather than mandatory (relies on `sslmode=require` default). | Keep `enforce_sslmode` on all DB entrypoints; recommend `sslmode=require` or `verify-full` in `README.md` for Neon production DSNs. | Unit test `enforce_sslmode` rejection of `sslmode=disable` on remote hosts; fail startup on `ValueError`. | Low | High | medium |
| TM-005 | Malicious website (CSRF / CORS abuse) | Owner visits malicious page while browser holds `bm_api_token` in `localStorage`. | Issue cross-origin requests from untrusted origin to `PATCH`/`DELETE`/`POST` `/api/v1/*`. | Unauthorized modification/deletion if CORS is misconfigured with `*` or cookies are used. | `expenses`, `monthly_budgets` | Auth uses explicit `Authorization: Bearer` header (not ambient cookies), neutralizing classic CSRF; `backend/app/config.py:load_settings` enforces explicit `CORS_ORIGINS` list. | Planned `backend/app/main.py` CORS middleware must not set `allow_origins=["*"]` with credentials. | Configure FastAPI `CORSMiddleware` strictly from `settings.cors_origins` with explicit methods/headers; never use cookie-based auth. | Log and alert on unexpected `Origin` rejections or preflight anomalies at reverse proxy. | Low | Medium | low |
| TM-006 | Remote attacker / malfunctioning Shortcut loop | Attacker holds or guesses endpoint, or iOS Shortcut enters retry/duplicate loop. | Flood `POST /api/v1/expenses/capture` with large payloads or duplicate requests without idempotency keys, or send millions of unique IPs to exhaust rate-limiter memory. | API/DB saturation, duplicate expenses, or OOM via unbounded in-memory IP tracking. | API availability, `expenses` integrity | `SPEC.md` 3.5 defines 60/min capture limit, field max lengths, `ON CONFLICT (idempotency_key) DO NOTHING`, and `connection.py:get_pool` `max_size=10`. | Unbounded per-IP dict in rate limiter could grow under distributed flood; `extra="ignore"` ignores unknown fields without size cap unless body size is bounded. | Evict stale IP buckets periodically (or cap tracked IP map size, e.g., LRU/max 10,000 entries) in `auth.py`; verify HTTP body size limits at ASGI/proxy layer. | Alert on `429` burst counts, pool wait timeouts, or unexpected row-growth spikes. | Medium | Medium | medium |
| TM-007 | Unhandled exceptions / verbose logging | Malformed request triggers `422` validation or `500` DB error. | Extract `Authorization` token, `DATABASE_URL`, stack trace, or sensitive `raw_text` SMS content from error JSON or logs. | Confidentiality leak of credentials or private bank SMS messages. | `CAPTURE_BEARER_TOKEN`, `DATABASE_URL`, `raw_text` | `SPEC.md` 3.5 requires custom FastAPI error envelope hiding stack traces, `Authorization`, and `raw_text`; `backend/app/db/migrate.py:main` logs only filenames. | Milestone 2 `main.py` exception handlers not yet implemented. | Register global `RequestValidationError`, `HTTPException`, and `Exception` handlers in `main.py` returning uniform `{"error": {"code", "message", "details"}}` without input values or tracebacks. | Verify via pytest that `500` and `422` responses never contain `Authorization` or `raw_text` substrings. | Medium | Medium | medium |
| TM-008 | Multi-worker startup / Neon cold start | Concurrent app instances deploy simultaneously or Neon DB scales to zero. | Concurrent DDL causes migration race; PgBouncer transaction pooler rejects prepared statements; idle connections fail first capture. | Failed startup, schema lock errors, or dropped Shortcut captures. | DB schema & capture availability | `backend/app/db/migrate.py` acquires `pg_advisory_lock(78421091)` and unlocks in `finally`; `backend/app/db/connection.py:get_pool` sets `prepare_threshold=None`, `connect_timeout=10`, and `check=ConnectionPool.check_connection`. | None in Milestone 1 DB layer; integration test needed against real Postgres/Neon. | Run `migrate.py` twice in CI and verification; test pool recovery after `close_pool()` / reconnect. | Log migration duration and DB health check failures (`GET /api/v1/health` returning `503`). | Low | Medium | low |

## Criticality calibration

- **Critical**: Unauthenticated or low-effort compromise exposing `DATABASE_URL` or `CAPTURE_BEARER_TOKEN` publicly (e.g., committed `.env` in git history, secret embedded in `frontend/dist` `VITE_*` bundle), or SQL injection allowing arbitrary DB read/write/drop.
- **High**: Vulnerabilities enabling remote theft of `bm_api_token` (stored XSS via `raw_text` in `ExpenseLedger.tsx`), bypass/brute-force of `CAPTURE_BEARER_TOKEN` (`auth.py` missing constant-time check or fail-closed `503`), or plaintext non-localhost DB transport (`sslmode=disable`).
- **Medium**: Denial-of-service or integrity issues requiring specific conditions or partial access, such as ReDoS in `parser.py`, unbounded memory growth in per-IP rate limiting, leaking `raw_text` in `422`/`500` error envelopes, or duplicate captures from broken idempotency.
- **Low**: Defense-in-depth weaknesses with minimal realistic exploitability under single-owner usage, such as overly permissive dev `CORS_ORIGINS` when Bearer auth is still enforced, or minor startup migration/pooler edge cases mitigated by `pg_advisory_lock` and `check_connection`.

## Focus paths for security review

| Path | Why it matters | Related Threat IDs |
|---|---|---|
| `backend/app/config.py` | Enforces `sslmode=require` on non-localhost DSNs and validates runtime defaults (`load_settings`, `enforce_sslmode`). | TM-003, TM-004 |
| `backend/app/db/connection.py` | Controls `psycopg_pool.ConnectionPool` TLS, `prepare_threshold=None`, and `check_connection` behavior. | TM-004, TM-008 |
| `backend/app/db/migrate.py` | Manages `pg_advisory_lock(78421091)` acquisition/release and transactional SQL execution. | TM-008 |
| `backend/app/db/migrations/001_initial.sql` | Defines schema constraints (`amount_cents > 0`, `UNIQUE idempotency_key`, `source`/`parse_status` checks). | TM-006, TM-008 |
| `backend/app/auth.py` (planned M2) | Implements `hmac.compare_digest`, fail-closed `503`, and bounded sliding-window rate limiting. | TM-001, TM-006 |
| `backend/app/services/parser.py` & `backend/app/schemas.py` (planned M2) | Parses untrusted `raw_text`, normalizes currency/amounts, and enforces field bounds. | TM-002, TM-006 |
| `backend/app/main.py` & `backend/app/routes/expenses.py` (planned M2) | Configures `CORSMiddleware`, uniform error sanitization, `ILIKE` escaping, and `ON CONFLICT` idempotency. | TM-002, TM-005, TM-007 |
| `frontend/src/components/TokenGate.tsx`, `ExpenseLedger.tsx`, `ShortcutsGuide.tsx` (planned M3) | Handles `localStorage` token storage, safe text-node rendering of `raw_text`, and placeholder-only snippets. | TM-002, TM-003 |
| `.gitignore` & `.github/workflows/ci.yml` (M1 / planned M4) | Prevents secret commits and runs `pip-audit` / `npm audit` dependency checks. | TM-003 |
