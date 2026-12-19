import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  CheckCircle,
  Copy,
  ExternalLink,
  Loader2,
  RefreshCw,
  Terminal,
  X,
} from "lucide-react";
import { fetchProjectHandoffContext, launchProjectInAi } from "../services/api";

function integrationBadgeClass(level) {
  switch (level) {
    case "mcp_connected":
      return "integration-mcp";
    case "connected":
      return "integration-connected";
    case "sync_error":
      return "integration-error";
    default:
      return "integration-launch";
  }
}

export default function ProjectAiLauncherModal({
  agent,
  workspaces = [],
  initialWorkspace = null,
  initialTab = "handoff",
  onClose,
  onLaunched,
}) {
  const availableWorkspaces = useMemo(() => {
    if (!agent) return workspaces;
    const attached = workspaces.filter((ws) => (agent.workspace_ids || []).includes(ws.id));
    return attached.length > 0 ? attached : workspaces;
  }, [agent, workspaces]);

  const [selectedWsId, setSelectedWsId] = useState(() => {
    if (initialWorkspace) return initialWorkspace.workspace_id;
    return availableWorkspaces[0]?.workspace_id || "";
  });
  const [activeTab, setActiveTab] = useState(initialTab);
  const [focus, setFocus] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [launchResult, setLaunchResult] = useState(null);
  const [handoff, setHandoff] = useState(null);
  const [copiedKey, setCopiedKey] = useState(null);

  const selectedWorkspace = useMemo(
    () => workspaces.find((ws) => ws.workspace_id === selectedWsId) || null,
    [workspaces, selectedWsId]
  );

  const platformInfo = agent?.platform_info || {};
  const platformLabel = platformInfo.label || agent?.platform || "AI Platform";
  const launchUrl = launchResult?.launch?.launch_url || platformInfo.launch_url || null;
  const integrationLevel = agent?.integration_level || "launch_only";
  const integrationLabel = agent?.integration_label || "Launch only";
  const apiOrigin = (
    import.meta.env.VITE_API_BASE_URL ||
    (typeof window !== "undefined"
      ? `${window.location.protocol}//${window.location.hostname}:8000`
      : "http://127.0.0.1:8000")
  ).replace(/\/+$/, "");

  const copyText = async (text, key) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      setTimeout(() => setCopiedKey((prev) => (prev === key ? null : prev)), 2000);
    } catch {
      setError("Clipboard copy failed. Please select and copy the text manually.");
    }
  };

  const loadContext = async (wsIdStr, focusText = "", recordLaunch = false) => {
    if (!wsIdStr || !agent) return;
    setLoading(true);
    setError(null);
    try {
      if (recordLaunch) {
        const res = await launchProjectInAi(wsIdStr, {
          agent_id: agent.agent_id,
          focus: focusText.trim() || null,
          limit: 8,
        });
        setLaunchResult(res);
        setHandoff(res.handoff);
        if (onLaunched) onLaunched(res);
      } else {
        const res = await fetchProjectHandoffContext(wsIdStr, {
          agent_id: agent.agent_id,
          focus: focusText.trim() || undefined,
          limit: 8,
        });
        setHandoff(res);
      }
    } catch (err) {
      setError(err.message || "Failed to load project context.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!selectedWsId) return;
    loadContext(selectedWsId, "", activeTab === "launch");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedWsId, agent?.agent_id]);

  const mcpStdioConfig = JSON.stringify(
    {
      mcpServers: {
        teambrain: {
          command: "python",
          args: ["-m", "app.mcp_server"],
          env: {
            TEAMBRAIN_API_URL: apiOrigin,
            TEAMBRAIN_API_KEY: "<PASTE_YOUR_AGENT_API_KEY>",
          },
        },
      },
    },
    null,
    2
  );

  const handleOpenExternal = async () => {
    if (selectedWsId && !launchResult) {
      await loadContext(selectedWsId, focus, true);
    }
    if (launchUrl) {
      window.open(launchUrl, "_blank", "noopener,noreferrer");
    }
  };

  if (!agent) return null;

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal ai-launcher-modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div>
            <h2>Open Project in {platformLabel}</h2>
            <p className="muted activity-meta" style={{ marginTop: "4px" }}>
              {agent.name} ({agent.agent_id})
            </p>
          </div>
          <button className="modal-close" onClick={onClose} aria-label="Close launcher modal">
            <X size={20} />
          </button>
        </div>

        <div className="ai-launcher-status-bar">
          <span className={`sync-badge ${integrationBadgeClass(integrationLevel)}`}>
            {integrationLabel}
          </span>
          {agent.sync_error_count > 0 && (
            <span className="sync-badge integration-error">
              {agent.sync_error_count} sync error{agent.sync_error_count === 1 ? "" : "s"}
            </span>
          )}
          <span className="muted activity-meta">
            Contributed: <strong>{agent.memories_contributed ?? 0}</strong> · Retrieved:{" "}
            <strong>{agent.memories_retrieved ?? 0}</strong>
          </span>
        </div>

        <div className="ai-launcher-controls">
          <div className="form-group" style={{ marginBottom: 0, flex: 1 }}>
            <label htmlFor="launcher-workspace">Project</label>
            <select
              id="launcher-workspace"
              value={selectedWsId}
              onChange={(e) => {
                setLaunchResult(null);
                setSelectedWsId(e.target.value);
              }}
              disabled={loading || availableWorkspaces.length === 0}
            >
              {availableWorkspaces.length === 0 ? (
                <option value="">No projects available</option>
              ) : (
                availableWorkspaces.map((ws) => (
                  <option key={ws.workspace_id} value={ws.workspace_id}>
                    {ws.name} (ID: {ws.id})
                  </option>
                ))
              )}
            </select>
          </div>

          <div className="form-group" style={{ marginBottom: 0, flex: 1.3 }}>
            <label htmlFor="launcher-focus">Task focus (optional)</label>
            <div className="ai-launcher-focus-row">
              <input
                id="launcher-focus"
                type="text"
                value={focus}
                onChange={(e) => setFocus(e.target.value)}
                placeholder="e.g., authentication architecture, checkout bug..."
                disabled={loading}
              />
              <button
                type="button"
                className="secondary"
                disabled={loading || !selectedWsId}
                onClick={() => loadContext(selectedWsId, focus, false)}
                title="Refresh context"
              >
                {loading ? <Loader2 size={14} className="spin" /> : <RefreshCw size={14} />}
              </button>
            </div>
          </div>
        </div>

        <div className="ai-launcher-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "handoff"}
            className={`subnav ${activeTab === "handoff" ? "active" : ""}`}
            onClick={() => setActiveTab("handoff")}
          >
            Context Handoff
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "launch"}
            className={`subnav ${activeTab === "launch" ? "active" : ""}`}
            onClick={() => setActiveTab("launch")}
          >
            Open {platformLabel}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "mcp"}
            className={`subnav ${activeTab === "mcp" ? "active" : ""}`}
            onClick={() => setActiveTab("mcp")}
          >
            MCP Setup
          </button>
        </div>

        {error && (
          <div className="error-banner inline" style={{ marginBottom: "12px" }}>
            <AlertCircle size={16} />
            <span>{error}</span>
          </div>
        )}

        {activeTab === "handoff" && (
          <div className="ai-launcher-panel">
            {loading && !handoff ? (
              <div className="loading">
                <Loader2 size={18} className="spin" /> Preparing authorized project context...
              </div>
            ) : handoff ? (
              <>
                <div className="ai-launcher-summary-grid">
                  <div className="ai-summary-chip">
                    <span>Memories</span>
                    <strong>{handoff.memory_count ?? 0}</strong>
                  </div>
                  <div className="ai-summary-chip">
                    <span>Decisions</span>
                    <strong>{(handoff.decisions || []).length}</strong>
                  </div>
                  <div className="ai-summary-chip">
                    <span>Pending Tasks</span>
                    <strong>{(handoff.pending_tasks || []).length}</strong>
                  </div>
                  <div className="ai-summary-chip">
                    <span>Failed Fixes</span>
                    <strong>{(handoff.known_bugs_and_failed_fixes || []).length}</strong>
                  </div>
                  <div className="ai-summary-chip">
                    <span>Conflicts</span>
                    <strong>{(handoff.conflicts || []).length}</strong>
                  </div>
                </div>

                {handoff.conflicts && handoff.conflicts.length > 0 && (
                  <div className="error-banner inline" style={{ marginBottom: "10px" }}>
                    <AlertCircle size={15} />
                    <span>
                      {handoff.conflicts.length} flagged knowledge conflict
                      {handoff.conflicts.length === 1 ? "" : "s"} included in the handoff so your AI
                      does not silently pick one over the other.
                    </span>
                  </div>
                )}

                <div className="context-panel-header" style={{ marginBottom: "6px" }}>
                  <span className="muted">Prepared context prompt (concise & attributed)</span>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => copyText(handoff.handoff_prompt || "", "prompt")}
                  >
                    {copiedKey === "prompt" ? (
                      <>
                        <CheckCircle size={14} /> Copied
                      </>
                    ) : (
                      <>
                        <Copy size={14} /> Copy Context
                      </>
                    )}
                  </button>
                </div>
                <pre className="metadata-json ai-handoff-pre">{handoff.handoff_prompt}</pre>
              </>
            ) : (
              <p className="muted">Select a project to retrieve authorized TeamBrain context.</p>
            )}
          </div>
        )}

        {activeTab === "launch" && (
          <div className="ai-launcher-panel">
            <div className="ai-handoff-notice">
              <p>
                <strong>Honest integration note:</strong> External AI browser chats do not allow
                TeamBrain to inject prompts directly into your private conversation.
              </p>
              <p className="muted" style={{ marginTop: "6px" }}>
                {platformInfo.handoff_note ||
                  "Copy the prepared context below and paste it into your AI conversation, or connect MCP for direct save/search tools."}
              </p>
            </div>

            {selectedWorkspace && (
              <p className="muted activity-meta" style={{ marginBottom: "10px" }}>
                Project: <strong>{selectedWorkspace.name}</strong> (Workspace ID: {selectedWorkspace.id})
                {launchResult && " · Launch activity recorded"}
              </p>
            )}

            <div className="profile-result-actions" style={{ marginBottom: "12px" }}>
              {handoff?.handoff_prompt && (
                <button
                  type="button"
                  className="secondary"
                  onClick={() => copyText(handoff.handoff_prompt, "launch-prompt")}
                >
                  {copiedKey === "launch-prompt" ? (
                    <>
                      <CheckCircle size={14} /> Context Copied
                    </>
                  ) : (
                    <>
                      <Copy size={14} /> 1. Copy Project Context
                    </>
                  )}
                </button>
              )}
              {launchUrl ? (
                <button type="button" className="primary" onClick={handleOpenExternal}>
                  <ExternalLink size={14} /> 2. Open {platformLabel}
                </button>
              ) : (
                <button
                  type="button"
                  className="primary"
                  onClick={() => loadContext(selectedWsId, focus, true)}
                  disabled={loading || !selectedWsId}
                >
                  <Terminal size={14} /> Record Launch &amp; Prepare Handoff
                </button>
              )}
            </div>

            <div className="ai-prompt-examples">
              <p className="muted" style={{ marginBottom: "6px" }}>
                Once inside {platformLabel} (with MCP connected), try saying:
              </p>
              <ul>
                <li>"Get the TeamBrain overview for workspace {selectedWorkspace?.id ?? "<id>"}."</li>
                <li>"Search TeamBrain for previous decisions about authentication."</li>
                <li>"Save this decision to TeamBrain for workspace {selectedWorkspace?.id ?? "<id>"}."</li>
                <li>"Record our completed progress and remaining tasks in TeamBrain."</li>
              </ul>
            </div>
          </div>
        )}

        {activeTab === "mcp" && (
          <div className="ai-launcher-panel">
            <p className="muted" style={{ marginBottom: "8px" }}>
              Connect {platformLabel} directly to TeamBrain&apos;s MCP server so it can call{" "}
              <code>teambrain_save_memory</code>, <code>teambrain_search_memory</code>,{" "}
              <code>teambrain_retrieve_context</code>, <code>teambrain_update_memory</code>,{" "}
              <code>teambrain_record_progress</code>, <code>teambrain_record_failed_fix</code>, and{" "}
              <code>teambrain_get_project_overview</code>.
            </p>

            <div className="form-group">
              <label>HTTP MCP Endpoint (ChatGPT &amp; Claude OAuth 2.1 + PKCE)</label>
              <div className="ai-launcher-focus-row">
                <input type="text" readOnly value={`${apiOrigin}/api/mcp`} />
                <button
                  type="button"
                  className="secondary"
                  onClick={() => copyText(`${apiOrigin}/api/mcp`, "mcp-url")}
                >
                  {copiedKey === "mcp-url" ? <CheckCircle size={14} /> : <Copy size={14} />}
                </button>
              </div>
              <p className="muted activity-meta" style={{ marginTop: "4px" }}>
                When prompted on the OAuth consent screen, paste this agent&apos;s API key (
                <code>tb_agent_...</code>).
              </p>
            </div>

            <div className="form-group" style={{ marginBottom: 0 }}>
              <div className="context-panel-header" style={{ marginBottom: "6px" }}>
                <label style={{ marginBottom: 0 }}>
                  Stdio MCP Config (Antigravity, Claude Desktop, Cursor)
                </label>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => copyText(mcpStdioConfig, "mcp-json")}
                >
                  {copiedKey === "mcp-json" ? (
                    <>
                      <CheckCircle size={14} /> Copied
                    </>
                  ) : (
                    <>
                      <Copy size={14} /> Copy JSON
                    </>
                  )}
                </button>
              </div>
              <pre className="metadata-json">{mcpStdioConfig}</pre>
            </div>
          </div>
        )}

        <div className="modal-actions">
          <button type="button" className="secondary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
