# iPhone Apple Shortcuts Setup Guide

Connect your iPhone to **Budget-Manager** so Apple Pay taps, bank SMS alerts, and quick manual entries are captured automatically over HTTPS into your PostgreSQL / Neon DB ledger.

> **Security rule:** Never share or commit your real `CAPTURE_BEARER_TOKEN`. Always store it only inside your iPhone Shortcuts action headers (and your server environment variables), replacing `<YOUR_CAPTURE_TOKEN>` below.

---

## 1. Prerequisites

1. **Public HTTPS API Endpoint**
   Your FastAPI backend must be reachable from your iPhone over HTTPS (for example `https://budget.example.com`), yielding:
   ```text
   https://<your-api-host>/api/v1/expenses/capture
   ```
   *(Local `http://localhost:8000` only works from the machine running the server, not from an iPhone away from your computer.)*

2. **Personal Bearer Token (`<YOUR_CAPTURE_TOKEN>`)**
   Use the same high-entropy secret configured as `CAPTURE_BEARER_TOKEN` on your backend (at least 16–32+ random characters).

3. **Required HTTP Headers (All 3 Workflows)**
   In every **Get Contents of URL** action, set **Method** to `POST` and add these two headers:
   ```text
   Authorization: Bearer <YOUR_CAPTURE_TOKEN>
   Content-Type: application/json
   ```
   Set **Request Body** to **JSON**.

4. **Idempotency Keys (Retry Safety)**
   Each workflow generates a per-event UUID via the Shortcuts **UUID** action (`ap-...`, `sms-...`, `manual-...`). If iOS retries a flaky cellular request with the same `idempotency_key`, the backend deduplicates it safely (`200 OK`, `"deduplicated": true`) instead of creating duplicate rows, while back-to-back purchases within the same minute get distinct UUIDs.

---

## 2. Workflow A — Apple Pay / Wallet Transaction Automation

Captures every Apple Pay tap automatically the moment it happens.

### Trigger Setup
1. Open the **Shortcuts** app on your iPhone and tap the **Automation** tab.
2. Tap **+** (New Automation) and choose **Transaction**.
3. Select the Apple Pay card(s) you want to track (leave **Merchant** / **Category** unfiltered to capture all purchases).
4. Select **Run Immediately** (recommended: turn off *Notify When Run* so it runs silently) and tap **Next**.
5. Tap **New Blank Automation**.

### Actions
1. Add **UUID** (generates a unique ID per tap).
2. Add **Get Contents of URL**:
   - **URL**: `https://<your-api-host>/api/v1/expenses/capture`
   - **Method**: `POST`
   - **Headers**:
     - `Authorization`: `Bearer <YOUR_CAPTURE_TOKEN>`
     - `Content-Type`: `application/json`
   - **Request Body**: `JSON`

### JSON Body (matches `SPEC.md` Section 5.1 & `ShortcutsGuide.tsx`)
Bind the Shortcut Input variables and Current Date (formatted as ISO 8601 with seconds) into the JSON dictionary:

```json
{
  "source": "apple_pay",
  "amount": "<Shortcut Input: Amount>",
  "currency": "MYR",
  "merchant": "<Shortcut Input: Merchant>",
  "card_name": "<Shortcut Input: Name>",
  "occurred_at": "<Current Date (ISO 8601 with seconds)>",
  "idempotency_key": "ap-<Shortcut UUID>"
}
```

> **Tip:** Default currency is `MYR` (Malaysian Ringgit, displayed as `RM`; `"RM"` is also accepted as an alias). If your Wallet card uses another currency, change `"currency"` to your 3-letter ISO-4217 code (e.g., `"SGD"`, `"USD"`, `"EUR"`). Blank optional fields (`""`) are safely coerced to `null` by the backend.

---

## 3. Workflow B — SMS / Bank Notification Automation

Captures bank or card transaction SMS messages and preserves the exact message text (`raw_text`) as an immutable audit proof.

### Trigger Setup
1. Open **Shortcuts** -> **Automation** -> **+**.
2. Choose **Message**.
3. Set **Message Contains** to a bank keyword (for example `spent`, `charged`, `purchase`, or `Apple Pay`) or filter by your bank's **Sender** contact/short code. *(Create separate automations if you want multiple independent keyword filters.)*
4. Select **Run Immediately** and tap **Next** -> **New Blank Automation**.

### Actions
1. Add **UUID** (or **Calculate Hash** of `Shortcut Input: Content` + timestamp).
2. Add **Get Contents of URL**:
   - **URL**: `https://<your-api-host>/api/v1/expenses/capture`
   - **Method**: `POST`
   - **Headers**:
     - `Authorization`: `Bearer <YOUR_CAPTURE_TOKEN>`
     - `Content-Type`: `application/json`
   - **Request Body**: `JSON`

### JSON Body (matches `SPEC.md` Section 5.2 & `ShortcutsGuide.tsx`)

```json
{
  "source": "sms",
  "raw_text": "<Shortcut Input: Content>",
  "occurred_at": "<Current Date (ISO 8601 with seconds)>",
  "idempotency_key": "sms-<Shortcut UUID>"
}
```

### Parsing & `needs_review` Guarantee
- The backend's deterministic parser (`re` + `Decimal`) extracts the transaction amount (ignoring card suffixes such as `ending in 1234` and balance figures such as `Avail Bal $942.10`), detects currency symbols/ISO codes, and extracts the merchant name.
- **`raw_text` is always preserved verbatim** in the database and cannot be erased via `PATCH`.
- Even if a bank SMS format has no recognizable merchant name, the backend **never drops the transaction** — it saves it with `merchant = "Unknown Merchant"` and `parse_status = "needs_review"` so you can inspect the verbatim SMS proof and edit the merchant/category in the web UI.

---

## 4. Workflow C — Manual Quick-Entry Shortcut

Fast interactive entry for cash purchases, tips, or receipts from your Home Screen, iPhone Action Button, or Siri.

### Trigger Setup
1. Open **Shortcuts** -> **Shortcuts** tab -> **+**.
2. Name the shortcut (e.g., `Log Expense`).
3. Optional: tap the share/info menu to **Add to Home Screen** or bind it to the **Action Button** in iOS Settings.

### Actions
1. **Ask for Input**: Prompt `"Amount"`, Input Type **Number** -> save/use as `<Provided Amount>`.
2. **Ask for Input**: Prompt `"Merchant"`, Input Type **Text** -> save/use as `<Provided Merchant>`.
3. **Choose from List**: Provide your personal categories (e.g., `food`, `groceries`, `transport`, `utilities`, `shopping`, `entertainment`, `health`, `other`) -> `<Chosen Category>`.
4. **UUID** -> `<Shortcut UUID>`.
5. **Get Contents of URL**:
   - **URL**: `https://<your-api-host>/api/v1/expenses/capture`
   - **Method**: `POST`
   - **Headers**:
     - `Authorization`: `Bearer <YOUR_CAPTURE_TOKEN>`
     - `Content-Type`: `application/json`
   - **Request Body**: `JSON`

### JSON Body (matches `SPEC.md` Section 5.3 & `ShortcutsGuide.tsx`)

```json
{
  "source": "shortcut_manual",
  "amount": "<Provided Amount>",
  "currency": "MYR",
  "merchant": "<Provided Merchant>",
  "category": "<Chosen Category>",
  "idempotency_key": "manual-<Shortcut UUID>"
}
```

---

## 5. Workflow D — Touch 'n Go eWallet (iPhone 1-Tap Screenshot OCR)

Because Apple iOS does not expose third-party app push notifications (such as Touch 'n Go eWallet alerts) as Shortcuts automation triggers, the fastest zero-typing way to capture DuitNow QR and TNG eWallet payments on iPhone is **1-Tap Screenshot OCR**:

### Trigger Setup (Recommended: Back Tap or Action Button)
1. Open **Shortcuts** -> **Shortcuts** tab -> **+** and name it `Log TNG Receipt`.
2. Add these 4 actions in order:
   - **Take Screenshot**
   - **Extract Text from Image** *(pass Screenshot as input)*
   - **UUID** *(for `idempotency_key`)*
   - **Get Contents of URL**:
     - **URL**: `https://<your-api-host>/api/v1/expenses/capture`
     - **Method**: `POST`
     - **Headers**:
       - `Authorization`: `Bearer <YOUR_CAPTURE_TOKEN>`
       - `Content-Type`: `application/json`
     - **Request Body**: `JSON`
3. Bind `Log TNG Receipt` to **Settings -> Accessibility -> Touch -> Back Tap -> Double Tap** (or the **Action Button** on iPhone 15 Pro / 16 series).
4. Optional reminder: add a Shortcuts Automation **App -> Touch 'n Go eWallet -> Is Closed** to remind you or launch quick entry after paying.

### JSON Body (matches `ShortcutsGuide.tsx`)

```json
{
  "source": "tng_ewallet",
  "raw_text": "<Extracted Text from Image>",
  "occurred_at": "<Current Date (ISO 8601 with seconds)>",
  "idempotency_key": "tng-<Shortcut UUID>"
}
```

> **Android alternative:** On Android, MacroDroid or Tasker can listen directly to Touch 'n Go eWallet notifications (`my.com.tngdigital.ewallet`) and `POST` the notification text to the exact same payload (`source: "tng_ewallet"`).

---

## 6. Verification & Troubleshooting

### Quick Command-Line Test

**macOS / Linux (`curl`):**
```bash
curl -i -X POST "https://<your-api-host>/api/v1/expenses/capture" \
  -H "Authorization: Bearer <YOUR_CAPTURE_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "source": "sms",
    "raw_text": "Card ending in 1234 spent $18.50 at Blue Bottle; Avail Bal $942.10",
    "occurred_at": "2026-12-10T10:15:00Z",
    "idempotency_key": "sms-test-001"
  }'
```

**Windows PowerShell (`Invoke-RestMethod`):**
```powershell
$headers = @{
  "Authorization" = "Bearer <YOUR_CAPTURE_TOKEN>"
  "Content-Type"  = "application/json"
}
$body = @{
  source          = "sms"
  raw_text        = "Card ending in 1234 spent `$18.50 at Blue Bottle; Avail Bal `$942.10"
  occurred_at     = "2026-12-10T10:15:00Z"
  idempotency_key = "sms-test-001"
} | ConvertTo-Json

Invoke-RestMethod `
  -Method Post `
  -Uri "https://<your-api-host>/api/v1/expenses/capture" `
  -Headers $headers `
  -Body $body
```

- **First call** returns `201 Created` with `{"expense": {...}, "deduplicated": false}`.
- **Duplicate retry** with the same `idempotency_key` (`"sms-test-001"`) returns `200 OK` with `{"expense": {...}, "deduplicated": true}` and creates no duplicate row.

### Common HTTP Error Responses

All errors return a sanitized JSON envelope (`{"error": {"code", "message", "details"}}`) without echoing your token or `raw_text`:

| Status | Error Code | Likely Cause | Fix |
|---|---|---|---|
| `401` | `UNAUTHORIZED` | Missing, misspelled, or outdated `Authorization: Bearer <YOUR_CAPTURE_TOKEN>` header. | Re-check the token in your Shortcut's **Headers** section (no extra spaces/newlines). |
| `422` | `VALIDATION_ERROR` | Invalid field format (e.g., non-positive amount, malformed `occurred_at` ISO timestamp, invalid 3-letter `currency`). | Ensure `Current Date` uses ISO 8601 with seconds and `currency` is a 3-letter code like `USD`. |
| `422` | `UNPARSEABLE_AMOUNT` | Both `amount`/`amount_cents` were omitted and `raw_text` contained no positive transaction amount. | Verify the SMS automation passes `Shortcut Input: Content` into `raw_text`. |
| `429` | `RATE_LIMITED` | Exceeded 60 captures/min or 20 failed auth attempts/min from the same IP. | Wait for the `Retry-After` interval in the response header and fix any invalid token first. |
| `503` | `SERVICE_UNAVAILABLE` | Backend `CAPTURE_BEARER_TOKEN` is unset or PostgreSQL / Neon DB is unreachable. | Check server env vars and `GET /api/v1/health`. |
