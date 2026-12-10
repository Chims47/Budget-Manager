-- Migration 002: Default currency MYR (RM) + Budget Planner tables and columns

ALTER TABLE expenses
  ALTER COLUMN currency SET DEFAULT 'MYR';

ALTER TABLE monthly_budgets
  ALTER COLUMN currency SET DEFAULT 'MYR';

ALTER TABLE monthly_budgets
  ADD COLUMN IF NOT EXISTS monthly_income_cents BIGINT CHECK (monthly_income_cents >= 0),
  ADD COLUMN IF NOT EXISTS savings_target_cents BIGINT CHECK (savings_target_cents >= 0);

CREATE TABLE IF NOT EXISTS category_budgets (
  month CHAR(7) NOT NULL CHECK (month ~ '^\d{4}-(0[1-9]|1[0-2])$'),
  currency CHAR(3) NOT NULL DEFAULT 'MYR',
  category TEXT NOT NULL,
  limit_cents BIGINT NOT NULL CHECK (limit_cents >= 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (month, currency, category)
);

CREATE INDEX IF NOT EXISTS idx_category_budgets_month_currency
  ON category_budgets (month, currency);
