import { FormEvent, useState } from "react";
import {
  ApiError,
  clearStoredToken,
  saveStoredToken,
  verifyAndFetchSummary,
} from "../api/client";
import type { ExpenseSummaryResponse } from "../types/expense";
import {
  CreditCardIcon,
  EyeIcon,
  EyeOffIcon,
  MessageSmsIcon,
  ShieldLockIcon,
} from "./Icons";

interface TokenGateProps {
  isAuthenticated: boolean;
  month: string;
  onAuthenticated: (initialSummary: ExpenseSummaryResponse) => void;
  onDisconnected: () => void;
  sessionNotice?: string | null;
}

export function TokenGate({
  isAuthenticated,
  month,
  onAuthenticated,
  onDisconnected,
  sessionNotice,
}: TokenGateProps) {
  const [tokenInput, setTokenInput] = useState("");
  const [showToken, setShowToken] = useState(false);
  const [isVerifying, setIsVerifying] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (isAuthenticated) {
    return (
      <div className="token-status-bar">
        <span className="status-dot" aria-hidden="true" />
        <span>Connected</span>
        <button
          type="button"
          className="btn btn-sm btn-ghost"
          onClick={() => {
            clearStoredToken();
            setTokenInput("");
            setErrorMsg(null);
            onDisconnected();
          }}
        >
          Disconnect / Clear Token
        </button>
      </div>
    );
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = tokenInput.trim();
    if (!trimmed) {
      setErrorMsg("Please enter your bearer token.");
      return;
    }

    setIsVerifying(true);
    setErrorMsg(null);
    try {
      const summary = await verifyAndFetchSummary(trimmed, month);
      saveStoredToken(trimmed);
      setTokenInput("");
      onAuthenticated(summary);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          setErrorMsg("Invalid bearer token. Please check and try again.");
        } else {
          setErrorMsg(err.message);
        }
      } else {
        setErrorMsg("Unable to reach the API server. Please try again.");
      }
    } finally {
      setIsVerifying(false);
    }
  }

  return (
    <section
      className="panel token-gate-card"
      aria-labelledby="token-gate-heading"
    >
      <div className="auth-hero-badge" aria-hidden="true">
        <ShieldLockIcon size={24} />
      </div>

      <h2
        id="token-gate-heading"
        className="panel-title"
        style={{ fontSize: "1.25rem", marginBottom: 6 }}
      >
        Connect Personal Ledger
      </h2>
      <p className="muted" style={{ margin: 0 }}>
        Authenticate with your personal <code>CAPTURE_BEARER_TOKEN</code>. Your
        key is verified against the API before being saved locally in this
        browser.
      </p>

      <div className="auth-highlights">
        <div className="auth-highlight-item">
          <span className="auth-highlight-icon">
            <CreditCardIcon size={15} />
          </span>
          <span>Instant Apple Pay &amp; Wallet Shortcuts capture</span>
        </div>
        <div className="auth-highlight-item">
          <span className="auth-highlight-icon">
            <MessageSmsIcon size={15} />
          </span>
          <span>Deterministic SMS alert parsing with verbatim proof</span>
        </div>
        <div className="auth-highlight-item">
          <span className="auth-highlight-icon">
            <ShieldLockIcon size={15} />
          </span>
          <span>Zero bundled client secrets — private single-owner vault</span>
        </div>
      </div>

      {sessionNotice && (
        <div
          className="alert alert-warning"
          role="status"
          style={{ marginBottom: 14 }}
        >
          {sessionNotice}
        </div>
      )}

      <form className="token-gate-form" onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor="bearer-token-input">Capture Bearer Token</label>
          <div className="token-input-group">
            <input
              id="bearer-token-input"
              className="input"
              type={showToken ? "text" : "password"}
              autoComplete="off"
              spellCheck={false}
              placeholder="Paste your bearer token"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              disabled={isVerifying}
            />
            <button
              type="button"
              className="token-visibility-btn"
              onClick={() => setShowToken((prev) => !prev)}
            >
              {showToken ? <EyeOffIcon size={13} /> : <EyeIcon size={13} />}
              <span>{showToken ? "Hide" : "Show"}</span>
            </button>
          </div>
        </div>

        <button
          type="submit"
          className="btn btn-primary btn-block"
          disabled={isVerifying}
        >
          {isVerifying ? "Verifying..." : "Verify & Connect"}
        </button>

        {errorMsg && (
          <div className="alert alert-error" role="alert">
            {errorMsg}
          </div>
        )}
      </form>
    </section>
  );
}
