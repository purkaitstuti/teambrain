import AgentLogo from "./AgentLogo";
import { Bot, Database, Users } from "lucide-react";

function badgeClass(level) {
  if (level === "mcp_connected") return "integration-mcp";
  if (level === "connected") return "integration-connected";
  if (level === "sync_error") return "integration-error";
  return "integration-launch";
}

export default function PeopleAiNetwork({
  agents = [],
  workspaces = [],
  currentUser = null,
  onOpenAgent = null,
}) {
  // Build owner -> agents groups strictly from real application data.
  const ownerMap = new Map();
  agents.forEach((agent) => {
    const ownerKey =
      agent.owner_human_user_id ||
      agent.owner_email ||
      agent.owner_name ||
      "workspace-shared";
    if (!ownerMap.has(ownerKey)) {
      const isSelf = Boolean(currentUser && agent.owner_human_user_id === currentUser.user_id);
      ownerMap.set(ownerKey, {
        key: ownerKey,
        name: agent.owner_name || (isSelf ? currentUser.name : null) || agent.owner_email || "Workspace Agent",
        email: agent.owner_email || (isSelf ? currentUser.email : null) || null,
        agents: [],
      });
    }
    ownerMap.get(ownerKey).agents.push(agent);
  });

  const groups = Array.from(ownerMap.values());
  const wsNameById = new Map(workspaces.map((ws) => [ws.id, ws.name]));

  if (groups.length === 0) {
    return (
      <section className="tb-network-panel">
        <div className="tb-panel-head">
          <div>
            <h3>People &amp; AI Network</h3>
            <p className="tb-panel-sub">
              Live map of connected collaborators, AI agents, and shared project intelligence.
            </p>
          </div>
          <span className="tb-pill-subtle">0 connected agents</span>
        </div>
        <div className="empty-state tb-empty-compact">
          <Users size={26} />
          <p>No connected AI agents yet. Connect ChatGPT, Claude, or Antigravity to populate your live network.</p>
        </div>
      </section>
    );
  }

  return (
    <section className="tb-network-panel">
      <div className="tb-panel-head">
        <div>
          <h3>People &amp; AI Network</h3>
        </div>
        <div className="tb-network-counters">
          <span className="tb-pill-subtle"><Users size={12} /> {groups.length} collaborator{groups.length === 1 ? "" : "s"}</span>
          <span className="tb-pill-subtle"><Bot size={12} /> {agents.length} agent{agents.length === 1 ? "" : "s"}</span>
          <span className="tb-pill-subtle"><Database size={12} /> {workspaces.length} project{workspaces.length === 1 ? "" : "s"}</span>
        </div>
      </div>

      <div className="tb-network-grid">
        <div className="tb-network-groups">
          {groups.map((group) => (
            <div key={group.key} className="tb-owner-branch">
              <div className="tb-owner-node">
                <span className="tb-avatar-circle">
                  {(group.name || "U").slice(0, 1).toUpperCase()}
                </span>
                <div className="tb-owner-meta">
                  <strong>{group.name}</strong>
                  {group.email && <span className="mono muted-xs">{group.email}</span>}
                </div>
              </div>

              <div className="tb-agent-branch-list">
                {group.agents.map((agent) => {
                  const firstWsId = (agent.workspace_ids || [])[0];
                  const firstWsName = firstWsId ? wsNameById.get(firstWsId) : null;
                  const level = agent.integration_level || "launch_only";
                  return (
                    <div
                      key={agent.agent_id}
                      className={`tb-branch-agent ${onOpenAgent ? "clickable" : ""}`}
                      onClick={() => onOpenAgent && onOpenAgent(agent)}
                      role={onOpenAgent ? "button" : undefined}
                      tabIndex={onOpenAgent ? 0 : undefined}
                      onKeyDown={(e) => {
                        if (onOpenAgent && (e.key === "Enter" || e.key === " ")) {
                          e.preventDefault();
                          onOpenAgent(agent);
                        }
                      }}
                    >
                      <span className="tb-branch-line" aria-hidden="true" />
                      <div className="tb-branch-agent-body">
                        <div className="tb-branch-agent-top">
                          <strong><AgentLogo platform={agent.platform} size={19} />{agent.name}</strong>
                          <span className={`sync-badge ${badgeClass(level)}`}>
                            {agent.integration_label || "Launch only"}
                          </span>
                        </div>
                        <div className="tb-branch-agent-meta">
                          <span>{agent.platform_info?.label || agent.platform}</span>
                          {firstWsName && <span>· {firstWsName}</span>}
                          <span>· ↑{agent.memories_contributed ?? 0} ↓{agent.memories_retrieved ?? 0}</span>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>

        <div className="tb-network-hub" aria-label="TeamBrain shared project intelligence hub">
          <div className="tb-hub-ring">
            <Database size={24} />
          </div>
          <h4>TeamBrain Core</h4>
          <p>Shared Project Intelligence</p>
          <div className="tb-hub-stats">
            <div>
              <strong>{agents.reduce((s, a) => s + Number(a.memories_contributed || 0), 0)}</strong>
              <span>Contributions</span>
            </div>
            <div>
              <strong>{agents.reduce((s, a) => s + Number(a.memories_retrieved || 0), 0)}</strong>
              <span>Retrievals</span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
