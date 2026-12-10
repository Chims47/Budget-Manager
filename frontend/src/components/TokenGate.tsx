import { FormEvent, useState } from "react";
import {
  ApiError,
  clearStoredToken,
  saveStoredToken,
  verifyAndFetchSummary,
} from "../api/client";
import type { ExpenseSummaryResponse } from "../types/expense";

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
          className="btn btn-sm"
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
    <section className="panel token-gate-card" aria-labelledby="token-gate-heading">
      <h2 id="token-gate-heading" className="panel-title">
        Connect Personal Ledger
      </h2>
      <p className="muted">
        Enter your personal <code>CAPTURE_BEARER_TOKEN</code> to authenticate with
        the Budget Manager API. The token is verified before being saved in this
        browser&apos;s local storage.
      </p>

      {sessionNotice && (
        <div className="alert alert-warning" role="status">
          {sessionNotice}
        </div>
      )}

      <form className="token-gate-form" onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor="bearer-token-input">Capture Bearer Token</label>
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
        </div>

        <div className="ledger-actions">
          <button
            type="submit"
            className="btn btn-primary"
            disabled={isVerifying}
          >
            {isVerifying ? "Verifying..." : "Verify & Connect"}
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => setShowToken((prev) => !prev)}
          >
            {showToken ? "Hide" : "Show"}
          </button>
        </div>

        {errorMsg && (
          <div className="alert alert-error" role="alert">
            {errorMsg}
          </div>
        )}
      </form>
    </section>
  );
}
