-- Migration 003: Add tng_ewallet capture source for Touch 'n Go eWallet OCR / notifications

ALTER TABLE expenses
  DROP CONSTRAINT IF EXISTS expenses_source_check;

ALTER TABLE expenses
  ADD CONSTRAINT expenses_source_check
  CHECK (source IN ('apple_pay', 'sms', 'shortcut_manual', 'web_manual', 'tng_ewallet'));
