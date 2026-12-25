import AgentLogo from "../AgentLogo";
import { useState } from "react";
import { Clock, CheckCircle2, Play } from "lucide-react";

export default function OrchestrationStart({ workspace, onStart, onCancel, busy, form, onSetForm }) {
  const [provider, setProvider] = useState("openai");

  const providers = [
    { id: "openai", label: "ChatGPT (OpenAI)", icon: <AgentLogo platform="chatgpt" /> },
    { id: "anthropic", label: "Claude (Anthropic)", icon: <AgentLogo platform="claude" /> },
  ];

  const handleChange = (k, v) => {
    onSetForm(k, v);
  };

  return (
    <div className="orchestration-card">
      <div className="card-header">
        <h2>Start Collaboration Run</h2>
        <p className="muted">Create a new autonomous AI-to-AI orchestration run in this workspace.</p>
      </div>
      <form onSubmit={onStart} className="start-form">
        <div className="form-group">
          <label>Title <span className="required">*</span></label>
          <input
            type="text"
            value={form.title}
            onChange={(e) => handleChange("title", e.target.value)}
            placeholder="e.g. Code review coordination"
            required
            disabled={busy}
          />
        </div>
        <div className="form-group">
          <label>Description</label>
          <textarea
            value={form.description}
            onChange={(e) => handleChange("description", e.target.value)}
            placeholder="What should the agents collaborate on?"
            rows={3}
            disabled={busy}
          />
        </div>
        <div className="form-row">
          <div className="form-group">
            <label>Max Turns</label>
            <input
              type="number"
              value={form.maxTurns}
              onChange={(e) => handleChange("maxTurns", Math.max(1, Math.min(50, Number(e.target.value) || 6)))}
              min="1"
              max="50"
              placeholder="6"
              disabled={busy}
            />
            <p className="hint">Maximum provider invocations per run.</p>
          </div>
          <div className="form-group">
            <label>
              <input
                type="checkbox"
                checked={form.humanApproval}
                onChange={(e) => handleChange("humanApproval", e.target.checked)}
                disabled={busy}
              />
              Require human approval before completion
            </label>
            <p className="hint">Gates run completion behind a human approver.</p>
          </div>
        </div>
        <div className="form-group">
          <label>Default Provider</label>
          <div className="provider-select">
            {providers.map((p) => (
              <button
                key={p.id}
                type="button"
                className={`provider-btn ${provider === p.id ? "active" : ""}`}
                onClick={() => setProvider(p.id)}
                disabled={busy}
              >
                {p.icon} {p.label}
              </button>
            ))}
          </div>
          <p className="hint">Provider API keys are configured server-side; no keys are stored in the browser.</p>
        </div>
        <div className="form-actions">
          <button type="button" className="secondary" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
          <button type="submit" className="primary" disabled={busy || !form.title.trim()}>
            {busy ? <><CheckCircle2 size={16} className="spin" /> Starting...</> : <><Play size={16} /> Start Run</>}
          </button>
        </div>
      </form>
    </div>
  );
}
