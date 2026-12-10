import { useState } from "react";
import {
  BoltShortcutIcon,
  CheckIcon,
  CopyIcon,
  CreditCardIcon,
  MessageSmsIcon,
  SmartphoneIcon,
} from "./Icons";

const CAPTURE_PATH = "/api/v1/expenses/capture";

const HEADERS_TEMPLATE = `Authorization: Bearer <YOUR_CAPTURE_TOKEN>
Content-Type: application/json`;

const WORKFLOW_A_JSON = JSON.stringify(
  {
    source: "apple_pay",
    amount: "<Shortcut Input: Amount>",
    currency: "MYR",
    merchant: "<Shortcut Input: Merchant>",
    card_name: "<Shortcut Input: Name>",
    occurred_at: "<Current Date (ISO 8601 with seconds)>",
    idempotency_key: "ap-<Shortcut UUID>",
  },
  null,
  2
);

const WORKFLOW_B_JSON = JSON.stringify(
  {
    source: "sms",
    raw_text: "<Shortcut Input: Content>",
    occurred_at: "<Current Date (ISO 8601 with seconds)>",
    idempotency_key: "sms-<Shortcut UUID>",
  },
  null,
  2
);

const WORKFLOW_C_JSON = JSON.stringify(
  {
    source: "shortcut_manual",
    amount: "<Provided Amount>",
    currency: "MYR",
    merchant: "<Provided Merchant>",
    category: "<Chosen Category>",
    idempotency_key: "manual-<Shortcut UUID>",
  },
  null,
  2
);

export function ShortcutsGuide() {
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const apiBase =
    (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "") ||
    (typeof window !== "undefined" ? window.location.origin : "") ||
    "https://<your-api-host>";
  const endpointUrl = `${apiBase}${CAPTURE_PATH}`;

  async function copyText(key: string, text: string) {
    if (!navigator.clipboard?.writeText) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => {
        setCopiedKey((current) => (current === key ? null : current));
      }, 2000);
    } catch {
      setCopiedKey(null);
    }
  }

  return (
    <div className="shortcuts-studio">
      <div className="shortcuts-steps-banner">
        <div className="step-card">
          <span className="step-number">1</span>
          <div>
            <p className="step-card-title">Configure Endpoint &amp; Bearer Key</p>
            <p className="step-card-desc">
              Add a <strong>Get Contents of URL</strong> action set to{" "}
              <code>POST</code> with your personal token header.
            </p>
          </div>
        </div>
        <div className="step-card">
          <span className="step-number">2</span>
          <div>
            <p className="step-card-title">Pick an iPhone Trigger</p>
            <p className="step-card-desc">
              Automate Apple Pay Wallet taps, bank SMS alerts, or an Action
              Button quick-entry prompt.
            </p>
          </div>
        </div>
        <div className="step-card">
          <span className="step-number">3</span>
          <div>
            <p className="step-card-title">Attach UUID Idempotency</p>
            <p className="step-card-desc">
              Insert Apple Shortcuts&apos; built-in <strong>UUID</strong> action
              so retries never duplicate expenses.
            </p>
          </div>
        </div>
      </div>

      <section className="panel" aria-labelledby="shortcuts-endpoint-heading">
        <div className="panel-header" style={{ marginBottom: 10 }}>
          <h2 id="shortcuts-endpoint-heading" className="panel-title">
            <span className="panel-title-icon" aria-hidden="true">
              <SmartphoneIcon size={15} />
            </span>
            <span>iPhone Apple Shortcuts Endpoint &amp; Headers</span>
          </h2>
        </div>

        <p className="muted" style={{ marginTop: 0 }}>
          Use <strong>Get Contents of URL</strong> (<code>POST</code>) in Apple
          Shortcuts. Replace <code>&lt;YOUR_CAPTURE_TOKEN&gt;</code> with your
          personal <code>CAPTURE_BEARER_TOKEN</code> directly inside the
          Shortcuts app.
        </p>

        <div className="field-row-equal" style={{ marginTop: 14 }}>
          <div>
            <div className="copy-row">
              <strong style={{ fontSize: "0.82rem" }}>Endpoint URL</strong>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => copyText("url", endpointUrl)}
              >
                {copiedKey === "url" ? (
                  <CheckIcon size={13} />
                ) : (
                  <CopyIcon size={13} />
                )}
                <span>{copiedKey === "url" ? "Copied URL" : "Copy URL"}</span>
              </button>
            </div>
            <div className="code-block-wrap">
              <div className="code-block-bar">
                <span className="method-badge">POST</span>
                <span>HTTPS Capture Endpoint</span>
              </div>
              <pre className="code-block">{endpointUrl}</pre>
            </div>
          </div>

          <div>
            <div className="copy-row">
              <strong style={{ fontSize: "0.82rem" }}>Headers</strong>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => copyText("headers", HEADERS_TEMPLATE)}
              >
                {copiedKey === "headers" ? (
                  <CheckIcon size={13} />
                ) : (
                  <CopyIcon size={13} />
                )}
                <span>
                  {copiedKey === "headers" ? "Copied Headers" : "Copy Headers"}
                </span>
              </button>
            </div>
            <div className="code-block-wrap">
              <div className="code-block-bar">
                <span>HTTP Request Headers</span>
              </div>
              <pre className="code-block">{HEADERS_TEMPLATE}</pre>
            </div>
          </div>
        </div>
      </section>

      <div className="workflows-grid">
        <section
          className="panel workflow-card"
          aria-labelledby="workflow-a-heading"
        >
          <div>
            <div className="copy-row" style={{ marginBottom: 8 }}>
              <span className="source-avatar apple_pay" aria-hidden="true">
                <CreditCardIcon size={18} />
              </span>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => copyText("workflow-a", WORKFLOW_A_JSON)}
              >
                {copiedKey === "workflow-a" ? (
                  <CheckIcon size={13} />
                ) : (
                  <CopyIcon size={13} />
                )}
                <span>
                  {copiedKey === "workflow-a"
                    ? "Copied JSON"
                    : "Copy Workflow A JSON"}
                </span>
              </button>
            </div>
            <h3
              id="workflow-a-heading"
              className="panel-title"
              style={{ marginBottom: 6 }}
            >
              Workflow A — Apple Pay / Wallet
            </h3>
            <p className="muted" style={{ margin: 0 }}>
              Trigger: Shortcuts &rarr; Automation &rarr;{" "}
              <strong>Transaction</strong> &rarr; Run Immediately. Add a{" "}
              <strong>UUID</strong> action for <code>idempotency_key</code>.
            </p>
          </div>
          <div className="code-block-wrap">
            <div className="code-block-bar">
              <span>source: &quot;apple_pay&quot;</span>
            </div>
            <pre className="code-block">{WORKFLOW_A_JSON}</pre>
          </div>
        </section>

        <section
          className="panel workflow-card"
          aria-labelledby="workflow-b-heading"
        >
          <div>
            <div className="copy-row" style={{ marginBottom: 8 }}>
              <span className="source-avatar sms" aria-hidden="true">
                <MessageSmsIcon size={18} />
              </span>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => copyText("workflow-b", WORKFLOW_B_JSON)}
              >
                {copiedKey === "workflow-b" ? (
                  <CheckIcon size={13} />
                ) : (
                  <CopyIcon size={13} />
                )}
                <span>
                  {copiedKey === "workflow-b"
                    ? "Copied JSON"
                    : "Copy Workflow B JSON"}
                </span>
              </button>
            </div>
            <h3
              id="workflow-b-heading"
              className="panel-title"
              style={{ marginBottom: 6 }}
            >
              Workflow B — SMS / Bank Alert
            </h3>
            <p className="muted" style={{ margin: 0 }}>
              Trigger: Shortcuts &rarr; Automation &rarr;{" "}
              <strong>Message</strong> (keywords like <code>spent</code>,{" "}
              <code>charged</code>). Parses amount &amp; preserves{" "}
              <code>raw_text</code> proof.
            </p>
          </div>
          <div className="code-block-wrap">
            <div className="code-block-bar">
              <span>source: &quot;sms&quot;</span>
            </div>
            <pre className="code-block">{WORKFLOW_B_JSON}</pre>
          </div>
        </section>

        <section
          className="panel workflow-card"
          aria-labelledby="workflow-c-heading"
        >
          <div>
            <div className="copy-row" style={{ marginBottom: 8 }}>
              <span className="source-avatar shortcut_manual" aria-hidden="true">
                <BoltShortcutIcon size={18} />
              </span>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => copyText("workflow-c", WORKFLOW_C_JSON)}
              >
                {copiedKey === "workflow-c" ? (
                  <CheckIcon size={13} />
                ) : (
                  <CopyIcon size={13} />
                )}
                <span>
                  {copiedKey === "workflow-c"
                    ? "Copied JSON"
                    : "Copy Workflow C JSON"}
                </span>
              </button>
            </div>
            <h3
              id="workflow-c-heading"
              className="panel-title"
              style={{ marginBottom: 6 }}
            >
              Workflow C — Manual Quick-Entry
            </h3>
            <p className="muted" style={{ margin: 0 }}>
              Trigger: Home Screen / Action Button / Siri. Prompt with{" "}
              <code>Ask for Input</code> (Amount, Merchant) and{" "}
              <code>Choose from List</code> (Category).
            </p>
          </div>
          <div className="code-block-wrap">
            <div className="code-block-bar">
              <span>source: &quot;shortcut_manual&quot;</span>
            </div>
            <pre className="code-block">{WORKFLOW_C_JSON}</pre>
          </div>
        </section>
      </div>
    </div>
  );
}
