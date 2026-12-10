CREATE TABLE IF NOT EXISTS schema_migrations (
  version TEXT PRIMARY KEY,
  applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS expenses (
  id UUID PRIMARY KEY,
  amount_cents BIGINT NOT NULL CHECK (amount_cents > 0),
  currency CHAR(3) NOT NULL DEFAULT 'USD',
  merchant TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT 'uncategorized',
  source TEXT NOT NULL CHECK (source IN ('apple_pay', 'sms', 'shortcut_manual', 'web_manual')),
  card_name TEXT,
  raw_text TEXT,
  notes TEXT,
  parse_status TEXT NOT NULL DEFAULT 'structured' CHECK (parse_status IN ('structured', 'parsed', 'needs_review')),
  idempotency_key TEXT UNIQUE,
  occurred_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_expenses_occurred_at_desc ON expenses (occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_expenses_category ON expenses (category);
CREATE INDEX IF NOT EXISTS idx_expenses_currency_occurred ON expenses (currency, occurred_at DESC);

CREATE TABLE IF NOT EXISTS monthly_budgets (
  month CHAR(7) NOT NULL CHECK (month ~ '^\d{4}-(0[1-9]|1[0-2])$'),
  currency CHAR(3) NOT NULL DEFAULT 'USD',
  limit_cents BIGINT NOT NULL CHECK (limit_cents >= 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (month, currency)
);
