import { Loader2, AlertCircle, RefreshCw } from "lucide-react";
import CollaborationHandoffCard from "./CollaborationHandoffCard";
import { formatTimestamp } from "./formatTimestamp";

export default function HandoffPanel({
  handoffs = [],
  error,
  busy,
  onUpdate,
  workspace,
  canUpdate = false,
}) {
  if (busy) {
    return (
      <section className="collab-panel collab-empty">
        <Loader2 size={24} className="spin" />
        <p className="muted">Loading handoffs&hellip;</p>
      </section>
    );
  }

  if (error) {
    return (
      <section className="collab-panel collab-empty">
        <AlertCircle size={16} />
        <p className="muted">Unable to load handoffs: {error}</p>
        <button type="button" className="secondary retry-btn" onClick={() => window.location.reload()} aria-label="Retry">
          <RefreshCw size={14} /> Retry
        </button>
      </section>
    );
  }

  const statusCounts = handoffs.reduce(
    (acc, h) => {
      acc[h.status] = (acc[h.status] || 0) + 1;
      return acc;
    },
    {}
  );

  return (
    <section className="collab-panel collab-handoffs">
      <div className="panel-header">
        <h2 className="panel-title">AI Handoffs</h2>
        <p className="panel-sub">
          Task delegation between ChatGPT and Claude. Status transitions are
          managed by the assigned AI agent; humans can view but not modify.
        </p>
      </div>

      <div className="handoff-stats">
        <div className="stat">
          <span className="stat-label">Total</span>
          <span className="stat-value">{handoffs.length}</span>
        </div>
        <div className="stat">
          <span className="stat-label">Pending</span>
          <span className="stat-value">{statusCounts.pending || 0}</span>
        </div>
        <div className="stat">
          <span className="stat-label">In Progress</span>
          <span className="stat-value">{statusCounts.in_progress || 0}</span>
        </div>
        <div className="stat">
          <span className="stat-label">Completed</span>
          <span className="stat-value">{statusCounts.completed || 0}</span>
        </div>
      </div>

      {handoffs.length === 0 && (
        <div className="empty-state">
          <p>No handoffs in this workspace yet.</p>
          <p className="muted">
            AI agents create handoffs to delegate tasks to each other. They will
            appear here once created.
          </p>
        </div>
      )}

      <div className="handoff-list">
        {handoffs.map((handoff) => (
          <CollaborationHandoffCard
            key={handoff.id}
            handoff={handoff}
            canUpdate={canUpdate}
            onUpdate={onUpdate}
            workspace={workspace}
          />
        ))}
      </div>
    </section>
  );
}
