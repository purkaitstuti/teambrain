import AgentLogo from "../AgentLogo";
import { Database, Clock } from "lucide-react";

export default function OrchestrationUsage({ run, onRecord, busy }) {
  const usage = run.usage_summary || {};
  const providers = Object.entries(usage);
  const totalTokens = providers.reduce((sum, [, u]) => sum + (u.total_tokens || 0), 0);
  const totalCalls = providers.reduce((sum, [, u]) => sum + (u.calls || 0), 0);

  return (
    <div className="orchestration-card">
      <div className="card-header">
        <h2>Usage Summary</h2>
        <p className="muted">Token usage and call counts by provider.</p>
      </div>
      <div className="usage-grid">
        <div className="usage-card">
          <div className="usage-label">Total Tokens</div>
          <div className="usage-value">{totalTokens}</div>
        </div>
        <div className="usage-card">
          <div className="usage-label">Total Calls</div>
          <div className="usage-value">{totalCalls}</div>
        </div>
        <div className="usage-card">
          <div className="usage-label">Providers</div>
          <div className="usage-value">{providers.length}</div>
        </div>
      </div>

      {providers.length > 0 && (
        <div className="usage-table">
          <table>
            <thead>
              <tr>
                <th>Provider</th>
                <th>Calls</th>
                <th>Prompt Tokens</th>
                <th>Completion Tokens</th>
                <th>Total</th>
              </tr>
            </thead>
            <tbody>
              {providers.map(([provider, u]) => (
                <tr key={provider}>
                  <td><AgentLogo platform={provider} />{provider}</td>
                  <td>{u.calls || 0}</td>
                  <td>{u.prompt_tokens || 0}</td>
                  <td>{u.completion_tokens || 0}</td>
                  <td>{u.total_tokens || 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {providers.length === 0 && (
        <div className="empty-state">
          <Database size={24} />
          <p>No usage recorded yet. Invoke a provider to start tracking tokens.</p>
        </div>
      )}

      <div className="usage-record">
        <h3>Record Usage</h3>
        <p className="hint">Manually record token usage for out-of-band provider calls.</p>
        <form onSubmit={(e) => {
          e.preventDefault();
        }} className="record-form" disabled={busy}>
          <div className="form-row">
            <div className="form-group">
              <label>Provider</label>
              <select disabled={busy}>
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic</option>
              </select>
            </div>
            <div className="form-group">
              <label>Prompt Tokens</label>
              <input type="number" min="0" defaultValue="0" disabled={busy} />
            </div>
            <div className="form-group">
              <label>Completion Tokens</label>
              <input type="number" min="0" defaultValue="0" disabled={busy} />
            </div>
          </div>
          <button type="submit" className="primary" disabled={busy}>
            {busy ? <><Clock size={14} className="spin" /> Recording...</> : <><Database size={14} /> Record</>}
          </button>
        </form>
      </div>
    </div>
  );
}
