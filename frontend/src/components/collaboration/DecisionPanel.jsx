import AgentLogo from "../AgentLogo";
import { useState } from "react";
import { Loader2, AlertCircle, RefreshCw, Save, UserCheck, Clock, Lock, Activity, X } from "lucide-react";
import { formatTimestamp } from "./formatTimestamp";

export default function DecisionPanel({
  decisions = [],
  error,
  busy,
  onRecordDecision,
  workspace,
  onRefresh,
}) {
  const [showForm, setShowForm] = useState(false);
  const [newDecision, setNewDecision] = useState({ title: "", content: "", proposingAgentId: "", relatedMemoryIds: "" });

  if (busy) {
    return (
      <section className="collab-panel collab-empty">
        <Loader2 size={24} className="spin" />
        <p className="muted">Loading decisions&hellip;</p>
      </section>
    );
  }

  if (error) {
    return (
      <section className="collab-panel collab-empty">
        <AlertCircle size={16} />
        <p className="muted">Unable to load decisions: {error}</p>
        <button type="button" className="secondary retry-btn" onClick={onRefresh} aria-label="Retry">
          <RefreshCw size={14} /> Retry
        </button>
      </section>
    );
  }

  const handleRecord = async (e) => {
    e.preventDefault();
    if (!newDecision.title.trim() || !newDecision.content.trim()) return;
    const memIds = newDecision.relatedMemoryIds.trim()
      ? newDecision.relatedMemoryIds.split(",").map((s) => parseInt(s.trim(), 10)).filter((n) => !isNaN(n))
      : undefined;
    await onRecordDecision(
      newDecision.title.trim(),
      newDecision.content.trim(),
      memIds,
      newDecision.proposingAgentId.trim() || undefined
    );
    setNewDecision({ title: "", content: "", proposingAgentId: "", relatedMemoryIds: "" });
    setShowForm(false);
  };

  return (
    <section className="collab-panel collab-decisions">
      <div className="panel-header">
        <h2 className="panel-title">Decision History</h2>
        <p className="panel-sub">
          Project decisions proposed by AI agents and approved by humans.
          Only authorized humans can record decisions; AI agents cannot self-approve.
        </p>
      </div>

      {decisions.length === 0 && (
        <div className="empty-state">
          <p>No decisions recorded yet.</p>
          <p className="muted">
            Record a decision to document a human-approved project decision.
            Related memory IDs can be referenced as comma-separated numbers.
          </p>
        </div>
      )}

      <div className="decision-list">
        {decisions.map((d) => {
          const metadata = d.metadata || {};
          const createdAt = formatTimestamp(d.created_at || d.createdAt || d.timestamp);
          const approvedBy = metadata.approved_by || d.human_user_id;
          const proposingAgentId = metadata.proposing_agent_id || d.proposing_agent_id || d.agent_id;
          const relatedIds = metadata.related_memory_ids || [];
          const memoryId = d.db_id || d.id;

          return (
            <article key={memoryId} className="decision-item">
              <div className="decision-header">
                <h4 className="decision-title">{d.title || d.name || "Untitled Decision"}</h4>
                <span className="status-badge status-approved">Approved</span>
              </div>
              <p className="decision-content">{d.text || d.content || d.description || ""}</p>
              <div className="decision-meta">
                <div className="meta-item">
                  <span className="meta-label">Approved By</span>
                  <span className="meta-value">
                    <UserCheck size={11} /> {approvedBy || "Unknown"}
                  </span>
                </div>
                {proposingAgentId && (
                  <div className="meta-item agent-badge">
                    <AgentLogo agentId={proposingAgentId} />
                    <span className="meta-label">Proposing Agent</span>
                    <span className="meta-value">{proposingAgentId}</span>
                  </div>
                )}
                {createdAt && (
                  <div className="meta-item">
                    <span className="meta-label">Recorded</span>
                    <span className="meta-value"><Clock size={11} /> {createdAt}</span>
                  </div>
                )}
                {relatedIds.length > 0 && (
                  <div className="meta-item">
                    <span className="meta-label">Related Memories</span>
                    <span className="meta-value">{relatedIds.join(", ")}</span>
                  </div>
                )}
              </div>
              {d.description && (
                <div className="decision-notes">
                  <span className="notes-label">Description</span>
                  <p>{d.description}</p>
                </div>
              )}
            </article>
          );
        })}
      </div>

      <div className="decision-divider">
        <span>Record New Decision</span>
      </div>
      <button
        type="button"
        className="secondary toggle-form-btn"
        onClick={() => setShowForm(!showForm)}
        aria-label={showForm ? "Hide decision form" : "Record decision"}
      >
        {showForm ? <X size={14} /> : <Save size={14} />}
        {showForm ? " Hide Form" : " Record Decision"}
      </button>

      {showForm && (
        <form className="record-decision-form" onSubmit={handleRecord}>
          <div className="form-group">
            <label>Decision Title <span className="required">*</span></label>
            <input
              type="text"
              value={newDecision.title}
              onChange={(e) => setNewDecision({ ...newDecision, title: e.target.value })}
              placeholder="e.g., Adopt Redis for caching layer"
              required
            />
          </div>
          <div className="form-group">
            <label>Decision Content <span className="required">*</span></label>
            <textarea
              value={newDecision.content}
              onChange={(e) => setNewDecision({ ...newDecision, content: e.target.value })}
              rows={4}
              placeholder="What was decided and why?"
              required
            />
          </div>
          <div className="form-row">
            <div className="form-group">
              <label>Proposing Agent ID (optional)</label>
              <input
                type="text"
                value={newDecision.proposingAgentId}
                onChange={(e) => setNewDecision({ ...newDecision, proposingAgentId: e.target.value })}
                placeholder="e.g., claude-phase2"
              />
            </div>
            <div className="form-group">
              <label>Related Memory IDs (optional)</label>
              <input
                type="text"
                value={newDecision.relatedMemoryIds}
                onChange={(e) => setNewDecision({ ...newDecision, relatedMemoryIds: e.target.value })}
                placeholder="e.g., 101, 102, 103"
              />
              <p className="form-hint">Comma-separated memory IDs related to this decision.</p>
            </div>
          </div>
          <div className="form-actions">
            <button type="button" className="secondary" onClick={() => setShowForm(false)}>
              Cancel
            </button>
            <button type="submit" className="primary" disabled={!newDecision.title.trim() || !newDecision.content.trim()}>
              <Save size={16} /> Record Decision
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
