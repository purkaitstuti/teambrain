import AgentLogo from "../AgentLogo";
import { User, UserCheck, Lock, Clock, Activity } from "lucide-react";
import { formatTimestamp } from "./formatTimestamp";

export default function AgentParticipants({ members = [], error, busy }) {
  const agentMembers = members.filter((m) => m.identity && m.identity.kind === "agent");
  const humanMembers = members.filter((m) => m.identity && m.identity.kind === "human");

  if (busy) {
    return (
      <section className="collab-panel collab-empty">
        <p className="muted">Loading AI participants&hellip;</p>
      </section>
    );
  }

  if (error) {
    return (
      <section className="collab-panel collab-empty">
        <p className="muted">Unable to load participants: {error}</p>
      </section>
    );
  }

  return (
    <section className="collab-panel">
      <h2 className="panel-title">AI Participants</h2>
      <p className="panel-sub">
        Agents registered in this workspace. Status reflects their database
        registration only&mdash;not a live connection heartbeat.
      </p>

      <div className="participant-grid">
        {agentMembers.length === 0 ? (
          <div className="empty-state">
            <p>No AI agents registered in this workspace yet.</p>
            <p className="muted">
              Connect ChatGPT or Claude from Agent Activity, then assign them
              here to begin collaborating.
            </p>
          </div>
        ) : (
          agentMembers.map((m) => {
            const identity = m.identity || {};
            const isActive = Boolean(identity.active !== false);
            return (
              <article key={m.id || identity.agent_id} className="participant-card">
                <div className="participant-avatar">
                  <AgentLogo platform={identity.platform} agentId={identity.agent_id} size={24} />
                </div>
                <div className="participant-info">
                  <h3 className="participant-name">
                    {identity.name || identity.agent_id || "Unnamed Agent"}
                  </h3>
                  <div className="participant-meta">
                    <span className="meta-item agent-id">{identity.agent_id}</span>
                    {identity.platform && (
                      <span className="meta-item platform-badge">{identity.platform}</span>
                    )}
                    <span className="meta-item type-badge">{identity.type || "agent"}</span>
                    {isActive ? (
                      <span className="meta-item status-badge status-active">
                        <UserCheck size={12} /> Registered
                      </span>
                    ) : (
                      <span className="meta-item status-badge status-inactive">
                        <Lock size={12} /> Inactive
                      </span>
                    )}
                  </div>
                  <div className="participant-meta">
                    <span className="meta-item role-badge">{m.role || "member"}</span>
                    {m.joined_at && (
                      <span className="meta-item">
                        <Clock size={11} /> {formatTimestamp(m.joined_at)}
                      </span>
                    )}
                  </div>
                </div>
                <div className="participant-actions">
                  <button className="secondary icon-btn" aria-label="View agent details">
                    <Activity size={14} />
                  </button>
                </div>
              </article>
            );
          })
        )}
      </div>

      {humanMembers.length > 0 && (
        <div className="participants-divider">
          <span>Human Members ({humanMembers.length})</span>
        </div>
      )}
      <ul className="human-list">
        {humanMembers.map((m) => {
          const identity = m.identity || {};
          return (
            <li key={m.id || identity.user_id} className="human-item">
              <div className="human-info">
                <User size={14} />
                <span className="human-name">{identity.name || identity.user_id}</span>
                {identity.email && <span className="human-email">{identity.email}</span>}
              </div>
              <span className="role-badge">{m.role || "member"}</span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
