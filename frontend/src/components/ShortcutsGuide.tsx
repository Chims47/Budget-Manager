import { useState } from "react";

const CAPTURE_PATH = "/api/v1/expenses/capture";

const HEADERS_TEMPLATE = `Authorization: Bearer <YOUR_CAPTURE_TOKEN>
Content-Type: application/json`;

const WORKFLOW_A_JSON = JSON.stringify(
  {
    source: "apple_pay",
    amount: "<Shortcut Input: Amount>",
    currency: "USD",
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
    currency: "USD",
    merchant: "<Provided Merchant>",
    category: "<Chosen Category>",
    idempotency_key: "manual-<Shortcut UUID>",
  },
  null,
  2
);

export function ShortcutsGuide() {
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const origin =
    typeof window !== "undefined" && window.location?.origin
      ? window.location.origin
      : "https://<your-api-host>";
  const endpointUrl = `${origin}${CAPTURE_PATH}`;

  async function copyText(key: string, text: string) {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(text);
      }
      setCopiedKey(key);
      window.setTimeout(() => {
        setCopiedKey((current) => (current === key ? null : current));
      }, 2000);
    } catch {
      setCopiedKey(null);
    }
  }

  return (
    <div className="shortcuts-grid">
      <section className="panel" aria-labelledby="shortcuts-endpoint-heading">
        <h2 id="shortcuts-endpoint-heading" className="panel-title">
          iPhone Apple Shortcuts Endpoint &amp; Headers
        </h2>
        <p className="muted">
          Use <strong>Get Contents of URL</strong> (<code>POST</code>) in Apple
          Shortcuts. Replace <code>&lt;YOUR_CAPTURE_TOKEN&gt;</code> with your
          personal <code>CAPTURE_BEARER_TOKEN</code> directly inside the
          Shortcuts app.
        </p>

        <div className="copy-row">
          <strong>Endpoint URL</strong>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => copyText("url", endpointUrl)}
          >
            {copiedKey === "url" ? "Copied URL" : "Copy URL"}
          </button>
        </div>
        <div className="code-block-wrap">
          <pre className="code-block">{endpointUrl}</pre>
        </div>

        <div className="copy-row" style={{ marginTop: 14 }}>
          <strong>Headers</strong>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => copyText("headers", HEADERS_TEMPLATE)}
          >
            {copiedKey === "headers" ? "Copied Headers" : "Copy Headers"}
          </button>
        </div>
        <div className="code-block-wrap">
          <pre className="code-block">{HEADERS_TEMPLATE}</pre>
        </div>
      </section>

      <section className="panel" aria-labelledby="workflow-a-heading">
        <div className="copy-row" style={{ marginTop: 0 }}>
          <h3 id="workflow-a-heading" className="panel-title" style={{ margin: 0 }}>
            Workflow A — Apple Pay / Wallet Transaction Automation
          </h3>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => copyText("workflow-a", WORKFLOW_A_JSON)}
          >
            {copiedKey === "workflow-a" ? "Copied JSON" : "Copy Workflow A JSON"}
          </button>
        </div>
        <p className="muted">
          Trigger: Shortcuts &rarr; Automation &rarr; <strong>Transaction</strong>{" "}
          &rarr; Run Immediately. Add a <strong>UUID</strong> action for{" "}
          <code>idempotency_key</code> so back-to-back purchases never collide.
        </p>
        <div className="code-block-wrap">
          <pre className="code-block">{WORKFLOW_A_JSON}</pre>
        </div>
      </section>

      <section className="panel" aria-labelledby="workflow-b-heading">
        <div className="copy-row" style={{ marginTop: 0 }}>
          <h3 id="workflow-b-heading" className="panel-title" style={{ margin: 0 }}>
            Workflow B — SMS / Bank Notification Automation
          </h3>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => copyText("workflow-b", WORKFLOW_B_JSON)}
          >
            {copiedKey === "workflow-b" ? "Copied JSON" : "Copy Workflow B JSON"}
          </button>
        </div>
        <p className="muted">
          Trigger: Shortcuts &rarr; Automation &rarr; <strong>Message</strong>{" "}
          (contains keywords like <code>spent</code>, <code>charged</code>,{" "}
          <code>purchase</code>). The backend parses the amount and merchant and
          always stores <code>raw_text</code> verbatim as proof.
        </p>
        <div className="code-block-wrap">
          <pre className="code-block">{WORKFLOW_B_JSON}</pre>
        </div>
      </section>

      <section className="panel" aria-labelledby="workflow-c-heading">
        <div className="copy-row" style={{ marginTop: 0 }}>
          <h3 id="workflow-c-heading" className="panel-title" style={{ margin: 0 }}>
            Workflow C — Manual Quick-Entry Shortcut
          </h3>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => copyText("workflow-c", WORKFLOW_C_JSON)}
          >
            {copiedKey === "workflow-c" ? "Copied JSON" : "Copy Workflow C JSON"}
          </button>
        </div>
        <p className="muted">
          Trigger: Home Screen / Action Button / Siri. Prompt with{" "}
          <code>Ask for Input</code> (Amount, Merchant),{" "}
          <code>Choose from List</code> (Category), and a <code>UUID</code>{" "}
          action.
        </p>
        <div className="code-block-wrap">
          <pre className="code-block">{WORKFLOW_C_JSON}</pre>
        </div>
      </section>
    </div>
  );
}
