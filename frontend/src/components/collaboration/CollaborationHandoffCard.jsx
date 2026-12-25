import AgentLogo from "../AgentLogo";
import { formatTimestamp } from "./formatTimestamp";

const statusStyles = {
  pending: "status-badge status-pending",
  accepted: "status-badge status-accepted",
  in_progress: "status-badge status-in-progress",
  completed: "status-badge status-completed",
  failed: "status-badge status-failed",
  blocked: "status-badge status-blocked",
};

export default function CollaborationHandoffCard({
  handoff,
  canUpdate,
  onUpdate,
  workspace,
}) {
  const status = handoff.status || "pending";
  const createdAt = formatTimestamp(handoff.created_at);
  const acceptedAt = formatTimestamp(handoff.accepted_at);
  const completedAt = formatTimestamp(handoff.completed_at);
  const fromAgent = handoff.from_agent_name || handoff.from_agent_id;
  const toAgent = handoff.to_agent_name || handoff.to_agent_id;
  const fromPlatform = handoff.from_agent_platform || "";
  const toPlatform = handoff.to_agent_platform || "";

  const handleUpdate = async (newStatus) => {
    if (!canUpdate) return;
    const notes = window.prompt("Add completion notes (optional):");
    await onUpdate(handoff.id, newStatus, notes || undefined);
  };

  const isTerminal = ["completed", "failed"].includes(status);

  return (
    <article className={`handoff-card handoff-${status}`}>
      <div className="handoff-header">
        <div className="handoff-title-row">
          <h3 className="handoff-title">{handoff.title || "Untitled Handoff"}</h3>
          <span className={statusStyles[status] || statusStyles.pending}>{status}</span>
        </div>
        <div className="handoff-agents">
          <div className="agent-pair">
            <div className="agent-side from-side">
              <span className="agent-label">From</span>
              <span className="agent-name"><AgentLogo agentId={handoff.from_agent_id} platform={fromPlatform} />{fromAgent}</span>
              {fromPlatform && <span className="agent-platform">({fromPlatform})</span>}
            </div>
            <span className="arrow">&#8594;</span>
            <div className="agent-side to-side">
              <span className="agent-label">To</span>
              <span className="agent-name"><AgentLogo agentId={handoff.to_agent_id} platform={toPlatform} />{toAgent}</span>
              {toPlatform && <span className="agent-platform">({toPlatform})</span>}
            </div>
          </div>
        </div>
      </div>

      {handoff.description && (
        <div className="handoff-description">
          <p>{handoff.description}</p>
        </div>
      )}

      <div className="handoff-meta">
        <div className="meta-item">
          <span className="meta-label">Created</span>
          <span className="meta-value">{createdAt}</span>
        </div>
        {acceptedAt && (
          <div className="meta-item">
            <span className="meta-label">Accepted</span>
            <span className="meta-value">{acceptedAt}</span>
          </div>
        )}
        {completedAt && (
          <div className="meta-item">
            <span className="meta-label">Completed</span>
            <span className="meta-value">{completedAt}</span>
          </div>
        )}
        {handoff.related_message_id && (
          <div className="meta-item">
            <span className="meta-label">Related Message</span>
            <span className="meta-value">#{handoff.related_message_id}</span>
          </div>
        )}
        {handoff.related_memory_id && (
          <div className="meta-item">
            <span className="meta-label">Related Memory</span>
            <span className="meta-value">#{handoff.related_memory_id}</span>
          </div>
        )}
      </div>

      {handoff.notes && (
        <div className="handoff-notes">
          <span className="notes-label">Notes</span>
          <p>{handoff.notes}</p>
        </div>
      )}

      {canUpdate && !isTerminal && (
        <div className="handoff-actions">
          {status === "pending" && (
            <>
              <button
                type="button"
                className="secondary"
                onClick={() => handleUpdate("accepted")}
                disabled={!canUpdate}
              >
                Accept
              </button>
              <button
                type="button"
                className="danger"
                onClick={() => handleUpdate("failed")}
                disabled={!canUpdate}
              >
                Mark Failed
              </button>
            </>
          )}
          {status === "accepted" && (
            <button
              type="button"
              className="secondary"
              onClick={() => handleUpdate("in_progress")}
              disabled={!canUpdate}
            >
              Start Work
            </button>
          )}
          {status === "in_progress" && (
            <>
              <button
                type="button"
                className="secondary"
                onClick={() => handleUpdate("completed")}
                disabled={!canUpdate}
              >
                Mark Complete
              </button>
              <button
                type="button"
                className="danger"
                onClick={() => handleUpdate("blocked")}
                disabled={!canUpdate}
              >
                Block
              </button>
            </>
          )}
        </div>
      )}

      {canUpdate && isTerminal && handoff.notes && (
        <div className="handoff-actions">
          <span className="status-note">Handoff is {status}. No further transitions available.</span>
        </div>
      )}
    </article>
  );
}
