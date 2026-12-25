import AgentLogo, { AgentDirectory } from "./components/AgentLogo";

import { useState, useEffect, useRef } from "react";
import {
  Brain, Database, GitBranch, History,
  Search, Plus, Activity, Bot, Loader2,
  AlertCircle, CheckCircle, X,
  Send, RefreshCw, Wifi, WifiOff,
  ChevronRight, Clock, FileText, Tag,
  Copy, ExternalLink, Edit, Trash2, Save, Eye,
  Users, User, UserPlus, UserCheck, UserX, Shield,
  BadgeCheck, BadgeX, Settings, ArrowRightLeft,
  KeyRound, LogOut, Lock, MessageSquare, Bell, LayoutDashboard, Check
} from "lucide-react";
import {
  checkHealth,
  createMemory,
  searchMemories,
  getContext,
  listMemories,
  retryMemorySync,
  getMemory,
  correctMemory,
  deleteMemory,
  listTasks,
  getTask,
  listConnectedAgents,
  connectMyAgent,
  rotateMyAgentKey,
  revokeMyAgentKey,
  attachMyAgentWorkspace,
  detachMyAgentWorkspace,
  removeMyAgent,
  getMemoryRelationships,
  listConsolidations,
  createConsolidation,
  getHumanToken,
  // human auth
  humanLogout,
  humanMe,
  searchUserProfiles,
  // workspace
  createWorkspace,
  listWorkspaces,
  getWorkspace,
  updateWorkspace,
  listWorkspaceMembers,
  addWorkspaceMember,
  updateWorkspaceMember,
  removeWorkspaceMember,
  listWorkspaceInvites,
  sendWorkspaceInvite,
  inviteToProjectByEmail,
  revokeWorkspaceInvite,
  listMyWorkspaceInvites,
  respondToWorkspaceInvite,
  // workspace tasks
  createWorkspaceTask,
  listWorkspaceTasks,
  getWorkspaceTask,
  updateWorkspaceTask,
  assignWorkspaceTask,
  unassignWorkspaceTask,
  addTaskProgress,
  listTaskProgress,
  addTaskKnowledgeRef,
  listTaskKnowledgeRefs,
  removeTaskKnowledgeRef,
  // discussions
  postDiscussion,
  listDiscussions,
  getDiscussion,
  updateDiscussion,
  deleteDiscussion,
  // notifications
  listNotifications,
  markNotificationsRead,
  listActivity,
  // human token
  setHumanToken,
  // collaboration
  fetchCollaborationProjects,
  fetchCollaborationContext,
  fetchCollaborationMessages,
  sendCollaborationMessage,
  markCollaborationMessageRead,
  fetchCollaborationHandoffs,
  createCollaborationHandoff,
  updateCollaborationHandoff,
  fetchSharedProjectMemories,
  saveCollaborationMemory,
  fetchProjectDecisions,
  recordProjectDecision,
} from "./services/api";
import GoogleLogin from "./components/GoogleLogin";
import { signOutSupabase } from "./services/supabaseAuth";
import ProjectAiLauncherModal from "./components/ProjectAiLauncherModal";
import ConnectWizard, { connection as mcpConnection } from "./components/McpSetup";
import LandingPage from "./components/LandingPage";
import AppSidebar from "./components/AppSidebar";
import PeopleAiNetwork from "./components/PeopleAiNetwork";
import ProjectConnectionGraph, { getPlatformAccent } from "./components/ProjectConnectionGraph";
import MemoryKnowledgeGraph from "./components/MemoryKnowledgeGraph";
import OverviewBannerScene from "./components/OverviewBannerScene";

function truncate(text, maxLength = 200) {
  if (!text) return "";
  if (text.length <= maxLength) return text;
  return text.slice(0, maxLength).trim() + "…";
}

function formatTimestamp(ts) {
  if (!ts) return null;
  try {
    const date = new Date(ts * 1000);
    if (isNaN(date.getTime())) return null;
    return date.toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit"
    });
  } catch {
    return null;
  }
}

function GoogleLoginGate({ onLoggedIn }) {
  return <LandingPage onLoggedIn={onLoggedIn} />;
}

function MemoryCard({ memory, onClick, onRetry, projectName }) {
  const title = memory.title || memory.name || memory.about || "Untitled Memory";
  const content = memory.text || memory.content || memory.description || "";
  const sourceId = memory.db_id ?? memory.source_id ?? memory.id ?? memory.sourceId;
  const status = memory.status || memory.state;
  const createdTs = memory.created_at || memory.createdAt || memory.timestamp;
  const updatedTs = memory.updated_at || memory.updatedAt;
  const createdAt = formatTimestamp(createdTs);
  const updatedAt = formatTimestamp(updatedTs);
  const isUpdated = Boolean(
    updatedTs && createdTs && typeof updatedTs === "number" && typeof createdTs === "number" && updatedTs > createdTs + 1
  );
  const metadata = memory.metadata;
  const agentId = memory.labels?.agent_id || memory.agent_id || metadata?.agent_id;
  const agentName = memory.labels?.agent_name || memory.agent_name || metadata?.agent_name;
  const agentPlatform = memory.agent_platform || metadata?.platform;
  const humanName = memory.human_name || metadata?.human_name;
  const visibility = memory.visibility || metadata?.visibility || "shared";
  const syncStatus = memory.sync_status;
  const dbId = memory.db_id ?? memory.id;

  return (
    <article
      className="memory-card"
      onClick={() => onClick(memory)}
      tabIndex={0}
      onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onClick(memory); } }}
      role="button"
      aria-label={`View memory: ${title}`}
    >
      <div className="memory-icon"><Brain /></div>
      <div className="memory-content">
        <div className="memory-header">
          <h3 className="memory-title">{title}</h3>
          {sourceId && <span className="memory-source-id">#{sourceId}</span>}
        </div>
        <p className="memory-preview">{truncate(content, 180)}</p>
        <div className="memory-meta">
          {createdAt && (
            <span className="meta-item" title="Created">
              <Clock size={12} /> {createdAt}
            </span>
          )}
          {isUpdated && updatedAt && (
            <span className="meta-item sync-badge sync-updated" title={`Last updated: ${updatedAt}`}>
              Updated · {updatedAt}
            </span>
          )}
          {visibility === "private" && (
            <span className="meta-item status-badge visibility-private">
              <Lock size={11} /> Private
            </span>
          )}
          {projectName && (
            <span className="meta-item status-badge">
              Project: {projectName}
            </span>
          )}
          {status && syncStatus !== status && (
            <span className="meta-item status-badge">
              {status}
            </span>
          )}
          {(memory.kind || metadata?.category) && (
            <span className="meta-item status-badge">
              {memory.kind || metadata.category}
            </span>
          )}
          {metadata?.possibly_transient && (
            <span className="meta-item status-badge">
              possibly transient
            </span>
          )}
          {memory.lifecycle_status && memory.lifecycle_status !== "current" && (
            <span className={`meta-item status-badge lifecycle-${memory.lifecycle_status}`}>
              {memory.lifecycle_status.replace(/_/g, " ")}
              {memory.superseded_by_id ? ` · by #${memory.superseded_by_id}` : ""}
            </span>
          )}
          {memory.conflict_warning && (
            <span className="meta-item status-badge lifecycle-conflicted">
              possible contradiction
            </span>
          )}
          {syncStatus && (
            <span className={`meta-item sync-badge sync-${syncStatus}`}>
              {syncStatus === "synced" ? "Synced" : syncStatus === "failed" ? "Failed" : "Pending"}
            </span>
          )}
          {syncStatus === "failed" && dbId && onRetry && (
            <button
              className="secondary retry-sync-btn"
              onClick={(e) => { e.stopPropagation(); onRetry(memory); }}
            >
              <RefreshCw size={12} /> Retry sync
            </button>
          )}
          {(agentId || agentName) && (
            <span className="meta-item agent-badge">
              <AgentLogo agentId={agentId} platform={memory.agent_platform} />
              {agentName || agentId}
              {agentPlatform && agentPlatform !== "custom" ? ` (${agentPlatform})` : ""}
            </span>
          )}
          {humanName && (
            <span className="meta-item sync-badge human-badge">
              <UserCheck size={11} /> {humanName}
            </span>
          )}
          {metadata && typeof metadata === "object" && Object.keys(metadata).length > 0 && (
            <span className="meta-item">
              <Tag size={12} /> {Object.keys(metadata).length} metadata field(s)
            </span>
          )}
        </div>
      </div>
      <ChevronRight size={18} className="card-chevron" aria-hidden="true" />
    </article>
  );
}

function MemoryDetailModal({ memory, onClose, onChanged }) {
  if (!memory) return null;

  const [detailMemory, setDetailMemory] = useState(memory);
  const [isEditing, setIsEditing] = useState(false);
  const [editText, setEditText] = useState("");
  const [editTitle, setEditTitle] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState(false);
  const [error, setError] = useState(null);
  const [success, setSuccess] = useState(false);
  const [relationships, setRelationships] = useState([]);

  useEffect(() => {
    setDetailMemory(memory);
    const mid = memory.db_id ?? memory.id;
    if (!mid) return;
    let cancelled = false;
    getMemory(mid)
      .then((full) => { if (!cancelled && full) setDetailMemory(full); })
      .catch(() => { });
    getMemoryRelationships(mid)
      .then((rels) => { if (!cancelled) setRelationships(rels); })
      .catch(() => { if (!cancelled) setRelationships([]); });
    return () => { cancelled = true; };
  }, [memory.id, memory.db_id]);

  const activeMem = detailMemory || memory;
  const title = activeMem.title || activeMem.name || "Untitled Memory";
  const content = activeMem.text || activeMem.content || activeMem.description || "";
  const sourceId = activeMem.source_id || activeMem.id || activeMem.sourceId;
  const status = activeMem.status || activeMem.state;
  const createdAt = formatTimestamp(activeMem.created_at || activeMem.createdAt || activeMem.timestamp);
  const updatedAt = formatTimestamp(activeMem.updated_at || activeMem.updatedAt);
  const metadata = activeMem.metadata;
  const memoryId = activeMem.db_id ?? activeMem.id;
  const agentId = activeMem.labels?.agent_id || activeMem.agent_id || metadata?.agent_id;
  const agentName = activeMem.labels?.agent_name || activeMem.agent_name || metadata?.agent_name;
  const agentType = activeMem.labels?.agent_type || activeMem.agent_type || metadata?.agent_type;
  const agentPlatform = activeMem.agent_platform || metadata?.platform;
  const humanName = activeMem.human_name;
  const visibility = activeMem.visibility || metadata?.visibility || "shared";

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(content);
    } catch {
      // Clipboard API may not be available in all contexts
    }
  };

  const handleEditClick = () => {
    setEditText(content);
    setEditTitle(title === "Untitled Memory" ? "" : title);
    setIsEditing(true);
    setError(null);
    setSuccess(false);
  };

  const handleSaveEdit = async () => {
    if (!editText.trim()) return;
    if (!memoryId) {
      setError("Cannot update: memory ID not available.");
      return;
    }
    setIsSaving(true);
    setError(null);
    try {
      const updated = await correctMemory(memoryId, editText.trim());
      setIsEditing(false);
      if (updated.sync_status === "failed") {
        setError("Saved locally; Geniffy sync failed. It can be retried from the memory list.");
        setSuccess(false);
      } else {
        setSuccess(true);
      }
      const fresh = await getMemory(memoryId);
      setDetailMemory(fresh);
      Object.assign(memory, fresh);
      if (onChanged) onChanged();
    } catch (err) {
      setError(err.message);
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteClick = () => {
    if (deleteConfirm) {
      handleConfirmDelete();
    } else {
      setDeleteConfirm(true);
      setTimeout(() => setDeleteConfirm(false), 5000);
    }
  };

  const handleConfirmDelete = async () => {
    if (!memoryId) {
      setError("Cannot delete: memory ID not available.");
      return;
    }
    setIsDeleting(true);
    setError(null);
    try {
      await deleteMemory(memoryId);
      if (onChanged) onChanged();
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setIsDeleting(false);
    }
  };

  const handleCancelEdit = () => {
    setIsEditing(false);
    setEditText(content);
    setEditTitle(title === "Untitled Memory" ? "" : title);
    setError(null);
    setSuccess(false);
  };

  const handleKeyDown = (e) => {
    if (e.key === "Escape") {
      if (isEditing) {
        handleCancelEdit();
      } else if (deleteConfirm) {
        setDeleteConfirm(false);
      } else {
        onClose();
      }
    }
  };

  return (
    <div
      className="modal-overlay"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby="detail-title"
      onKeyDown={handleKeyDown}
    >
      <div className="modal detail-modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          {isEditing ? (
            <div className="edit-header">
              <input
                type="text"
                value={editTitle}
                onChange={(e) => setEditTitle(e.target.value)}
                placeholder="Title (optional)"
                className="edit-title-input"
                maxLength={200}
                autoFocus
              />
            </div>
          ) : (
            <>
              <h2 id="detail-title" className="detail-title">{title}</h2>
              <div className="modal-actions-inline">
                <button
                  className="secondary"
                  onClick={handleEditClick}
                  aria-label="Edit memory"
                  disabled={isSaving || isDeleting}
                >
                  <Edit size={16} /> Edit
                </button>
                <button
                  className={`secondary ${deleteConfirm ? "danger" : ""}`}
                  onClick={handleDeleteClick}
                  aria-label={deleteConfirm ? "Confirm delete" : "Delete memory"}
                  disabled={isSaving || isDeleting}
                >
                  <Trash2 size={16} /> {deleteConfirm ? "Confirm Delete" : "Delete"}
                </button>
                <button className="modal-close" onClick={onClose} aria-label="Close detail view" disabled={isSaving || isDeleting}>
                  <X size={20} />
                </button>
              </div>
            </>
          )}
        </div>

        {error && (
          <div className="error-banner inline">
            <AlertCircle size={16} />
            <span>{error}</span>
          </div>
        )}

        {success && !isEditing && (
          <div className="success-banner inline">
            <CheckCircle size={16} />
            <span>Changes saved.</span>
          </div>
        )}

        <div className="detail-content">
          {isEditing ? (
            <div className="edit-form">
              <div className="form-group">
                <label htmlFor="edit-memory-text">Memory Content <span className="required">*</span></label>
                <textarea
                  id="edit-memory-text"
                  value={editText}
                  onChange={(e) => setEditText(e.target.value)}
                  rows={10}
                  required
                  disabled={isSaving}
                />
              </div>
              <div className="modal-actions">
                <button
                  type="button"
                  className="secondary"
                  onClick={handleCancelEdit}
                  disabled={isSaving}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="primary"
                  onClick={handleSaveEdit}
                  disabled={isSaving || !editText.trim()}
                >
                  {isSaving ? (
                    <>
                      <Loader2 size={18} className="spin" />
                      Saving...
                    </>
                  ) : (
                    <>
                      <Save size={18} />
                      Save Changes
                    </>
                  )}
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="detail-section">
                <div className="detail-section-header">
                  <h3>Content</h3>
                  <div className="detail-actions">
                    <button className="secondary" onClick={handleCopy} title="Copy content">
                      <Copy size={14} /> Copy
                    </button>
                  </div>
                </div>
                <pre className="detail-text">{content || "(empty)"}</pre>
              </div>

              <div className="detail-section">
                <h3>Metadata</h3>
                <dl className="metadata-list">
                  {sourceId && (
                    <div className="metadata-item">
                      <dt>Source ID</dt>
                      <dd><code>{sourceId}</code></dd>
                    </div>
                  )}
                  {memoryId && (
                    <div className="metadata-item">
                      <dt>Memory ID</dt>
                      <dd><code>{memoryId}</code></dd>
                    </div>
                  )}
                  {createdAt && (
                    <div className="metadata-item">
                      <dt>Created</dt>
                      <dd>{createdAt}</dd>
                    </div>
                  )}
                  {updatedAt && (
                    <div className="metadata-item">
                      <dt>Last Updated</dt>
                      <dd>{updatedAt}</dd>
                    </div>
                  )}
                  <div className="metadata-item">
                    <dt>Visibility</dt>
                    <dd><span className={`status-badge ${visibility === "private" ? "visibility-private" : ""}`}>{visibility}</span></dd>
                  </div>
                  {humanName && (
                    <div className="metadata-item">
                      <dt>Contributing User</dt>
                      <dd>{humanName}</dd>
                    </div>
                  )}
                  {status && (
                    <div className="metadata-item">
                      <dt>Status</dt>
                      <dd><span className="status-badge">{status}</span></dd>
                    </div>
                  )}
                  {activeMem.sync_status && (
                    <div className="metadata-item">
                      <dt>Sync Status</dt>
                      <dd>
                        <span className={`meta-tag sync-badge sync-${activeMem.sync_status}`}>
                          {activeMem.sync_status}
                        </span>
                        {activeMem.sync_error && <span className="sync-error-text">{activeMem.sync_error}</span>}
                      </dd>
                    </div>
                  )}
                  {activeMem.kind && (
                    <div className="metadata-item">
                      <dt>Kind</dt>
                      <dd><span className="status-badge">{activeMem.kind}</span></dd>
                    </div>
                  )}
                  {activeMem.about && (
                    <div className="metadata-item">
                      <dt>About</dt>
                      <dd>{activeMem.about}</dd>
                    </div>
                  )}
                  {activeMem.said_at && (
                    <div className="metadata-item">
                      <dt>Said At</dt>
                      <dd>{formatTimestamp(activeMem.said_at)}</dd>
                    </div>
                  )}
                  {activeMem.date && (
                    <div className="metadata-item">
                      <dt>Date</dt>
                      <dd>{activeMem.date}</dd>
                    </div>
                  )}
                  {activeMem.learned_at && (
                    <div className="metadata-item">
                      <dt>Learned At</dt>
                      <dd>{formatTimestamp(activeMem.learned_at)}</dd>
                    </div>
                  )}
                  {activeMem.source && (
                    <div className="metadata-item">
                      <dt>Source</dt>
                      <dd>
                        {activeMem.source.title && <span>{activeMem.source.title}</span>}
                        {activeMem.source.kind && <span className="meta-tag">{activeMem.source.kind}</span>}
                      </dd>
                    </div>
                  )}
                  {(agentId || agentName || agentType) && (
                    <div className="metadata-item">
                      <dt>Contributing Agent</dt>
                      <dd>
                        <AgentLogo agentId={agentId} platform={activeMem.agent_platform} />
                        {agentName && <span className="agent-name">{agentName}</span>}
                        {agentId && <span className="agent-id">({agentId})</span>}
                        {agentPlatform && <span className="meta-tag">{agentPlatform}</span>}
                        {agentType && <span className="meta-tag">{agentType}</span>}
                      </dd>
                    </div>
                  )}
                  {metadata && typeof metadata === "object" && Object.keys(metadata).length > 0 && (
                    <div className="metadata-item">
                      <dt>Custom Metadata</dt>
                      <dd>
                        <pre className="metadata-json">{JSON.stringify(metadata, null, 2)}</pre>
                      </dd>
                    </div>
                  )}
                  {Object.keys(activeMem).length > 0 && (
                    <div className="metadata-item">
                      <dt>All Fields</dt>
                      <dd>
                        <details>
                          <summary>Show raw memory object</summary>
                          <pre className="metadata-json">{JSON.stringify(activeMem, null, 2)}</pre>
                        </details>
                      </dd>
                    </div>
                  )}
                </dl>
              </div>

              {relationships.length > 0 && (
                <div className="detail-section">
                  <h3>Relationships ({relationships.length})</h3>
                  {activeMem.lifecycle_status && activeMem.lifecycle_status !== "current" && (
                    <p className="muted">
                      Knowledge status: <strong>{activeMem.lifecycle_status.replace(/_/g, " ")}</strong>
                      {activeMem.superseded_by_id ? ` — superseded by memory #${activeMem.superseded_by_id}` : ""}
                    </p>
                  )}
                  <ul className="relationships-list">
                    {relationships.map((rel) => {
                      const other = rel.source_memory_id === (activeMem.db_id ?? activeMem.id)
                        ? rel.target_memory
                        : rel.source_memory;
                      return (
                        <li key={rel.id}>
                          <strong>{rel.relationship_type.replace(/_/g, " ")}</strong> memory #{other?.id ?? "?"}
                          {other?.title ? ` (${other.title})` : ""}
                          {" · "}{rel.status}
                          {rel.needs_review ? " · needs review" : ""}
                          {rel.explanation ? <span> — {rel.explanation}</span> : null}
                          {rel.actor_label ? <span className="muted"> · recorded by {rel.actor_agent_id && <AgentLogo agentId={rel.actor_agent_id} />}{rel.actor_label}</span> : null}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}

              {activeMem.history && activeMem.history.length > 0 && (
                <div className="detail-section">
                  <h3>History ({activeMem.history.length})</h3>
                  <dl className="metadata-list">
                    {activeMem.history.map((h, i) => (
                      <div key={i} className="metadata-item history-item">
                        <dt>Version {activeMem.history.length - i}</dt>
                        <dd>
                          <pre className="metadata-json">{h.text}</pre>
                          {h.status && <span className="status-badge">{h.status}</span>}
                          {h.agent_id && <span className="meta-tag"><AgentLogo agentId={h.agent_id} />{h.agent_id}</span>}
                          {h.learned_at && <span className="meta-tag">{formatTimestamp(h.learned_at)}</span>}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function App() {
  const [memories, setMemories] = useState([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [isSearching, setIsSearching] = useState(false);
  const [searchError, setSearchError] = useState(null);
  const [syncNotice, setSyncNotice] = useState(null);

  const [isCreating, setIsCreating] = useState(false);
  const [createError, setCreateError] = useState(null);
  const [createSuccess, setCreateSuccess] = useState(false);
  const [showModal, setShowModal] = useState(false);
  const [formTitle, setFormTitle] = useState("");
  const [formText, setFormText] = useState("");
  const [formWorkspaceId, setFormWorkspaceId] = useState("");
  const [formCategory, setFormCategory] = useState("");
  const [formVisibility, setFormVisibility] = useState("shared");

  // Multi-agent activity & connected platforms state
  const [connectedAgents, setConnectedAgents] = useState([]);
  const [showConnectAgent, setShowConnectAgent] = useState(false);
  const [agentConnectBusy, setAgentConnectBusy] = useState(false);
  const [newAgentKeyResult, setNewAgentKeyResult] = useState(null);
  const [agentKeyCopied, setAgentKeyCopied] = useState(false);
  const [agentKeyCopyError, setAgentKeyCopyError] = useState("");
  const [agentToRemove, setAgentToRemove] = useState(null);
  const [removeAgentBusy, setRemoveAgentBusy] = useState(false);
  const [removeAgentError, setRemoveAgentError] = useState("");
  const [newAgentForm, setNewAgentForm] = useState({
    name: "",
    platform: "chatgpt",
    agentId: "",
    description: "",
    workspaceId: "",
  });
  const [activityAgentFilter, setActivityAgentFilter] = useState("");
  const [activityUserFilter, setActivityUserFilter] = useState("");
  const [launcherState, setLauncherState] = useState(null);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [settingsBusy, setSettingsBusy] = useState(false);
  const [settingsMsg, setSettingsMsg] = useState(null);
  const [settingsDraft, setSettingsDraft] = useState({ name: "", description: "", status: "active" });

  const integrationBadgeClass = (level) => {
    if (level === "mcp_connected") return "integration-mcp";
    if (level === "connected") return "integration-connected";
    if (level === "sync_error") return "integration-error";
    return "integration-launch";
  };

  const openAgentLauncher = (agent, workspace = null, tab = "handoff") => {
    setLauncherState({ agent, workspace, tab });
  };

  // Failed approaches capture state
  const [showRecordFailedFix, setShowRecordFailedFix] = useState(false);
  const [failedFixBusy, setFailedFixBusy] = useState(false);
  const [failedFixForm, setFailedFixForm] = useState({
    problem: "",
    failedApproach: "",
    whyFailed: "",
    successfulAlternative: "",
    taskRef: "",
    workspaceId: "",
  });

  // Quick workspace task creation on Tasks view
  const [quickTaskBusy, setQuickTaskBusy] = useState(false);
  const [quickTaskForm, setQuickTaskForm] = useState({
    workspaceId: "",
    title: "",
    description: "",
    priority: "medium",
  });

  const [connectionStatus, setConnectionStatus] = useState("checking");
  const [healthChecked, setHealthChecked] = useState(false);

  const [contextQuestion, setContextQuestion] = useState("");
  const [contextResult, setContextResult] = useState(null);
  const [isGettingContext, setIsGettingContext] = useState(false);
  const [contextError, setContextError] = useState(null);

  const [selectedMemory, setSelectedMemory] = useState(null);

  const [activeNav, setActiveNav] = useState("overview");
  const [failedMemories, setFailedMemories] = useState([]);

  const [authChecked, setAuthChecked] = useState(false);
  const [humanUser, setHumanUser] = useState(null);
  const [tasks, setTasks] = useState([]);
  const [selectedTask, setSelectedTask] = useState(null);

  // Workspace state
  const [workspaces, setWorkspaces] = useState([]);
  const [selectedWorkspace, setSelectedWorkspace] = useState(null);

  useEffect(() => {
    const active = selectedWorkspace || workspaces[0] || null;
    if (active) {
      setSettingsDraft({
        name: active.name || "",
        description: active.description || "",
        status: active.status || "active",
      });
    }
  }, [selectedWorkspace, workspaces]);
  const [workspaceMembers, setWorkspaceMembers] = useState([]);
  const [workspaceTasks, setWorkspaceTasks] = useState([]);
  const [workspaceDiscussions, setWorkspaceDiscussions] = useState([]);
  const [workspaceKnowledge, setWorkspaceKnowledge] = useState([]);
  const [workspaceNotifications, setWorkspaceNotifications] = useState([]);
  const [workspaceActivity, setWorkspaceActivity] = useState([]);
  const [workspaceInvite, setWorkspaceInvite] = useState({ humanUserId: "", agentId: "", role: "member" });

  // AI Collaboration state
  const [collabProjects, setCollabProjects] = useState([]);
  const [collabProjectsLoading, setCollabProjectsLoading] = useState(false);
  const [collabMembers, setCollabMembers] = useState([]);
  const [collabBusy, setCollabBusy] = useState(false);
  const [collabError, setCollabError] = useState(null);
  const [collabMessages, setCollabMessages] = useState([]);
  const [collabMessagesTotal, setCollabMessagesTotal] = useState(0);
  const [collabMessagesOffset, setCollabMessagesOffset] = useState(0);
  const [collabHandoffs, setCollabHandoffs] = useState([]);
  const [collabNewMessage, setCollabNewMessage] = useState("");
  const [collabRecipient, setCollabRecipient] = useState("");
  const [collabMessageType, setCollabMessageType] = useState("message");
  const [collabSending, setCollabSending] = useState(false);
  const [collabNewHandoff, setCollabNewHandoff] = useState({ to_agent_id: "", title: "", description: "" });
  const [collabCreatingHandoff, setCollabCreatingHandoff] = useState(false);
  const [collabMemories, setCollabMemories] = useState([]);
  const [collabDecisions, setCollabDecisions] = useState([]);
  const [newTask, setNewTask] = useState({ title: "", description: "", priority: "medium" });
  const [newDiscussion, setNewDiscussion] = useState({ content: "", threadId: null, referencedMemoryId: null, referencedTaskId: null });
  const [workspaceBusy, setWorkspaceBusy] = useState(false);
  const [showWorkspaceCreate, setShowWorkspaceCreate] = useState(false);
  const [newWorkspace, setNewWorkspace] = useState({ name: "", description: "" });
  const [projectCreatedBanner, setProjectCreatedBanner] = useState(null);

  // Shared memory project & profile invite state
  const [sharedProjectId, setSharedProjectId] = useState("");
  const [inviteWorkspaceId, setInviteWorkspaceId] = useState("");
  const [myInvites, setMyInvites] = useState([]);
  const [projectMembers, setProjectMembers] = useState([]);
  const [projectPendingInvites, setProjectPendingInvites] = useState([]);
  const [profileSearchQuery, setProfileSearchQuery] = useState("");
  const [profileSearchResults, setProfileSearchResults] = useState([]);
  const [isSearchingProfiles, setIsSearchingProfiles] = useState(false);
  const [profileSearchError, setProfileSearchError] = useState(null);
  const [hasSearchedProfiles, setHasSearchedProfiles] = useState(false);
  const [inviteRole, setInviteRole] = useState("member");
  const [inviteNotice, setInviteNotice] = useState(null);
  const [inviteBusyId, setInviteBusyId] = useState(null);
  const [isInvitingByEmail, setIsInvitingByEmail] = useState(false);

  const searchTimeoutRef = useRef(null);
  const abortControllerRef = useRef(null);

  const connectionStatusRef = useRef("checking");

  const isAuthenticated = Boolean(humanUser);

  // Restore existing human session at startup. If none exists, GoogleLoginGate
  // handles Supabase OAuth sign-in and callback exchange.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        if (getHumanToken()) {
          console.log("[App] Restoring existing human session from storage...");
          try {
            const me = await humanMe();
            if (!cancelled) {
              console.log("[App] Session restored. User:", me.user?.email);
              setHumanUser(me.user);
            }
          } catch {
            console.log("[App] Stored session invalid, clearing token.");
            setHumanToken(null);
            if (!cancelled) setHumanUser(null);
          }
        } else {
          console.log("[App] No stored human session found.");
        }
      } finally {
        if (!cancelled) setAuthChecked(true);
      }
    })();
    return () => { cancelled = true; };
  }, []);

  const handleHumanLoggedIn = (user) => {
    console.log("[App] handleHumanLoggedIn - user logged in:", user?.email, user?.name);
    setHumanUser(user);
    loadFailedFixes();
    refreshMemories();
    loadWorkspaces();
    loadMyInvites();
    loadConnectedAgents();
    console.log("[App] Redirecting to dashboard. isAuthenticated now true.");
  };

  const handleLogout = async () => {
    try {
      await humanLogout();
    } catch {
      setHumanToken(null);
    }
    await signOutSupabase();
    setHumanUser(null);
    setWorkspaces([]);
    setSelectedWorkspace(null);
    setCollabProjects([]);
    setCollabMembers([]);
    setCollabMessages([]);
    setCollabMessagesTotal(0);
    setCollabMessagesOffset(0);
    setCollabHandoffs([]);
    setCollabMemories([]);
    setCollabDecisions([]);
    setCollabError(null);
    setMyInvites([]);
    setSharedProjectId("");
    setProjectMembers([]);
    setProjectPendingInvites([]);
    setProfileSearchQuery("");
    setProfileSearchResults([]);
    setHasSearchedProfiles(false);
    setInviteNotice(null);
    setMemories([]);
    setFailedMemories([]);
    setTasks([]);
    setActiveNav("overview");
  };

  useEffect(() => {
    let cancelled = false;

    const pollConnection = async () => {
      try {
        await checkHealth();
        if (cancelled) return;
        connectionStatusRef.current = "connected";
        setConnectionStatus("connected");
      } catch (err) {
        if (cancelled) return;
        const nextStatus = err?.kind === "http" ? "error" : "disconnected";
        connectionStatusRef.current = nextStatus;
        setConnectionStatus(nextStatus);
      } finally {
        if (!cancelled) {
          setHealthChecked(true);
        }
      }
    };

    pollConnection();
    const intervalId = setInterval(pollConnection, 5000);
    return () => {
      cancelled = true;
      clearInterval(intervalId);
    };
  }, []);

  const loadConnectedAgents = async () => {
    try {
      const data = await listConnectedAgents();
      setConnectedAgents(data.agents || []);
    } catch {
      setConnectedAgents([]);
    }
  };

  const loadTasks = async () => {
    try {
      const data = await listTasks(null, null, 50);
      setTasks(data.tasks || []);
    } catch (err) {
      console.warn("Failed to load tasks:", err.message);
    }
  };

  const handleNav = (view) => {
    setActiveNav(view);
    if (view === "failed-fixes") loadFailedFixes();
    if (view === "agent-activity") loadConnectedAgents();
    if (view === "tasks") loadTasks();
    if (view === "workspaces") loadWorkspaces();
    if (view === "workspace-overview" && selectedWorkspace) {
      loadWorkspaceMembers(selectedWorkspace.workspace_id);
      loadWorkspaceTasks(selectedWorkspace.workspace_id);
      loadWorkspaceDiscussions(selectedWorkspace.workspace_id);
      loadWorkspaceKnowledge(selectedWorkspace.workspace_id);
      loadWorkspaceNotifications(selectedWorkspace.workspace_id);
      loadWorkspaceActivity(selectedWorkspace.workspace_id);
    }
    document.querySelector(".main")?.scrollTo({ top: 0 });
  };

  const renderWorkspaceContent = () => {
    if (!selectedWorkspace) {
      return <div><p className="muted">Select a workspace or create a new one to start collaborating.</p></div>;
    }
    switch (activeNav) {
      case "workspace-overview":
        return (
          <div>
            <div className="overview-grid">
              <div className="overview-card">
                <h3>Members ({workspaceMembers.length})</h3>
                <ul className="member-list">
                  {workspaceMembers.map((m) => (
                    <li key={m.id} className="member-item">
                      <span className="member-role">{m.identity?.kind === "human" ? "👤" : <AgentLogo platform={m.identity?.platform} agentId={m.identity?.agent_id} />} {m.identity?.name || m.identity?.user_id || m.identity?.agent_id}</span>
                      <span className="role-badge">{m.role}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="overview-card">
                <h3>Tasks ({workspaceTasks.length})</h3>
                <ul className="task-list">
                  {workspaceTasks.slice(0, 5).map((t) => (
                    <li key={t.id} className="task-item">
                      <span className="task-status">{t.status}</span>
                      <span className="task-title">{t.title}</span>
                      <span className="task-priority">{t.priority}</span>
                    </li>
                  ))}
                </ul>
                {workspaceTasks.length > 5 && <p className="muted">+{workspaceTasks.length - 5} more tasks</p>}
              </div>
              <div className="overview-card">
                <h3>Recent Activity ({workspaceActivity.length})</h3>
                <ul className="activity-list">
                  {workspaceActivity.slice(0, 5).map((a) => (
                    <li key={a.id} className="activity-item-mini">
                      <span className="activity-type">{a.type}</span>
                      <span className="activity-title">{a.title}</span>
                      <span className="activity-time">{new Date(a.created_at * 1000).toLocaleString()}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="overview-card">
                <h3>Unread Notifications ({workspaceNotifications.filter(n => !n.read).length})</h3>
                <ul className="notification-list">
                  {workspaceNotifications.filter(n => !n.read).slice(0, 5).map((n) => (
                    <li key={n.id} className="notification-item unread">
                      <span className="notification-type">{n.type}</span>
                      <span className="notification-title">{n.title}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            <div className="continue-ai-section">
              <div className="context-panel-header">
                <div>
                  <h3>Continue Working With AI</h3>
                  <p className="muted" style={{ marginTop: "4px" }}>
                    Open "{selectedWorkspace.name}" in a connected AI platform with its authorized TeamBrain context.
                  </p>
                </div>
              </div>
              {(() => {
                const projectAgents = connectedAgents.filter((a) =>
                  (a.workspace_ids || []).includes(selectedWorkspace.id)
                );
                if (projectAgents.length === 0) {
                  return (
                    <p className="muted" style={{ marginTop: "10px" }}>
                      No AI agents are attached to this project yet. Connect ChatGPT, Claude, or Antigravity to share context across platforms.
                    </p>
                  );
                }
                return (
                  <div className="continue-ai-grid">
                    {projectAgents.map((agent) => (
                      <article key={`cw-${agent.agent_id}`} className="continue-ai-card">
                        <div className="agent-connection-header">
                          <div>
                            <strong><AgentLogo platform={agent.platform} size={21} />{agent.name}</strong>
                            <p className="muted activity-meta">
                              {agent.platform_info?.label || agent.platform}
                            </p>
                          </div>
                          <span className={`sync-badge ${integrationBadgeClass(agent.integration_level)}`}>
                            {agent.integration_label || "Launch only"}
                          </span>
                        </div>
                        <div className="agent-stats-row">
                          <span>Saved: <strong>{agent.memories_contributed ?? 0}</strong></span>
                          <span>Retrieved: <strong>{agent.memories_retrieved ?? 0}</strong></span>
                        </div>
                        <p className="muted activity-meta">
                          Last sync: {formatTimestamp(agent.last_sync_at || agent.last_active_at) || "—"}
                        </p>
                        <button
                          type="button"
                          className="primary"
                          style={{ marginTop: "auto", justifyContent: "center" }}
                          onClick={() => openAgentLauncher(agent, selectedWorkspace, "launch")}
                        >
                          <ExternalLink size={14} /> Open This Project
                        </button>
                      </article>
                    ))}
                  </div>
                );
              })()}
            </div>

            <div className="context-panel" style={{ marginTop: "20px" }}>
              <div className="context-panel-header">
                <h3>Project Memories ({workspaceKnowledge.length})</h3>
                <button
                  type="button"
                  className="primary"
                  onClick={() => {
                    setFormWorkspaceId(String(selectedWorkspace.id));
                    setCreateError(null);
                    setCreateSuccess(false);
                    setShowModal(true);
                  }}
                >
                  <Plus size={16} /> Add Memory
                </button>
              </div>
              {workspaceKnowledge.length === 0 ? (
                <p className="muted">No memories in "{selectedWorkspace.name}" yet. Click Add Memory or connect an agent to add knowledge.</p>
              ) : (
                <div className="memory-list">
                  {workspaceKnowledge.map((memory, idx) => (
                    <MemoryCard
                      key={memory.db_id ?? memory.id ?? idx}
                      memory={memory}
                      projectName={selectedWorkspace.name}
                      onClick={handleMemoryClick}
                      onRetry={handleRetrySync}
                    />
                  ))}
                </div>
              )}
            </div>
          </div>
        );
      case "workspace-members":
        return (
          <div>
            {["owner", "admin"].includes(selectedWorkspace.user_role) ? (
              <form
                className="invite-form"
                onSubmit={async (e) => {
                  e.preventDefault();
                  const targetEmail = workspaceInvite.humanUserId.trim();
                  if (!targetEmail) return;
                  setWorkspaceBusy(true);
                  try {
                    await inviteToProjectByEmail(targetEmail, workspaceInvite.role, selectedWorkspace.workspace_id);
                    setWorkspaceInvite({ humanUserId: "", agentId: "", role: "member" });
                    await loadWorkspaceMembers(selectedWorkspace.workspace_id);
                  } catch (err) {
                    alert("Failed to invite member: " + err.message);
                  } finally {
                    setWorkspaceBusy(false);
                  }
                }}
              >
                <input
                  type="email"
                  placeholder="Teammate email (e.g., teammate@gmail.com)"
                  value={workspaceInvite.humanUserId}
                  onChange={(e) => setWorkspaceInvite({ ...workspaceInvite, humanUserId: e.target.value })}
                  disabled={workspaceBusy}
                  required
                />
                <select
                  value={workspaceInvite.role}
                  onChange={(e) => setWorkspaceInvite({ ...workspaceInvite, role: e.target.value })}
                  disabled={workspaceBusy}
                >
                  <option value="member">Member (Read & Add)</option>
                  <option value="admin">Admin (Manage Project)</option>
                  <option value="viewer">Viewer (Read Only)</option>
                </select>
                <button type="submit" className="primary" disabled={workspaceBusy || !workspaceInvite.humanUserId.trim()}>
                  <UserPlus size={16} /> {workspaceBusy ? "Inviting..." : "Invite to Project"}
                </button>
              </form>
            ) : (
              <p className="muted" style={{ marginBottom: "14px" }}>
                You are a {selectedWorkspace.user_role} on this project. Only project owners or admins can invite or remove members.
              </p>
            )}
            <div className="members-table">
              {workspaceMembers.map((m) => (
                <div key={m.id} className="member-row">
                  <div className="member-info">
                    <span className="member-kind">{m.identity?.kind === "human" ? "👤" : <AgentLogo platform={m.identity?.platform} agentId={m.identity?.agent_id} />}</span>
                    <span className="member-name">{m.identity?.name || m.identity?.email || m.identity?.agent_id || m.identity?.user_id}</span>
                    <span className="member-email">{m.identity?.email || (m.identity?.agent_id ? `Agent ID: ${m.identity.agent_id}` : "")}</span>
                  </div>
                  <span className="role-badge">{m.role}</span>
                  <div className="member-actions">
                    {["owner", "admin"].includes(selectedWorkspace.user_role) && m.role !== "owner" && (
                      <>
                        <select
                          className="edit-type-select"
                          value={m.role}
                          onChange={(e) => {
                            const newRole = e.target.value;
                            updateWorkspaceMember(selectedWorkspace.workspace_id, m.id, newRole)
                              .then(() => loadWorkspaceMembers(selectedWorkspace.workspace_id));
                          }}
                        >
                          <option value="admin">Admin</option>
                          <option value="member">Member</option>
                          <option value="viewer">Viewer</option>
                        </select>
                        <button className="danger" onClick={() => {
                          if (confirm("Remove this member?")) {
                            removeWorkspaceMember(selectedWorkspace.workspace_id, m.id)
                              .then(() => loadWorkspaceMembers(selectedWorkspace.workspace_id));
                          }
                        }}>
                          Remove
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        );
      case "workspace-tasks":
        return (
          <div>
            <form onSubmit={async (e) => {
              e.preventDefault();
              setWorkspaceBusy(true);
              try {
                await createWorkspaceTask(selectedWorkspace.workspace_id, newTask);
                setNewTask({ title: "", description: "", priority: "medium" });
                await loadWorkspaceTasks(selectedWorkspace.workspace_id);
              } catch (err) {
                alert("Failed to create task: " + err.message);
              } finally {
                setWorkspaceBusy(false);
              }
            }}>
              <div className="create-form">
                <input
                  type="text"
                  placeholder="Task title"
                  value={newTask.title}
                  onChange={(e) => setNewTask({ ...newTask, title: e.target.value })}
                  required
                />
                <textarea
                  placeholder="Description"
                  value={newTask.description}
                  onChange={(e) => setNewTask({ ...newTask, description: e.target.value })}
                  rows={2}
                />
                <select value={newTask.priority} onChange={(e) => setNewTask({ ...newTask, priority: e.target.value })}>
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                  <option value="urgent">Urgent</option>
                </select>
                <button type="submit" className="primary" disabled={workspaceBusy || !newTask.title.trim()}>
                  {workspaceBusy ? "Creating..." : "Create Task"}
                </button>
              </div>
            </form>
            <div className="task-filters">
              <select value="" onChange={(e) => loadWorkspaceTasks(selectedWorkspace.workspace_id, { status: e.target.value || undefined })}>
                <option value="">All Statuses</option>
                <option value="open">Open</option>
                <option value="in_progress">In Progress</option>
                <option value="blocked">Blocked</option>
                <option value="completed">Completed</option>
                <option value="cancelled">Cancelled</option>
              </select>
            </div>
            <div className="task-table">
              {workspaceTasks.map((t) => (
                <div key={t.id} className="task-row">
                  <div className="task-main">
                    <h4>{t.title}</h4>
                    <p className="task-desc">{t.description}</p>
                  </div>
                  <span className="task-status-badge">{t.status}</span>
                  <span className="task-priority-badge">{t.priority}</span>
                  <div className="task-actions">
                    <button className="secondary" onClick={() => { }}>View</button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        );
      case "workspace-discussions":
        return (
          <div>
            <form onSubmit={async (e) => {
              e.preventDefault();
              setWorkspaceBusy(true);
              try {
                await postDiscussion(selectedWorkspace.workspace_id, {
                  content: newDiscussion.content,
                  thread_id: newDiscussion.threadId || undefined,
                  referenced_memory_id: newDiscussion.referencedMemoryId || undefined,
                  referenced_task_id: newDiscussion.referencedTaskId || undefined,
                });
                setNewDiscussion({ content: "", threadId: null, referencedMemoryId: null, referencedTaskId: null });
                await loadWorkspaceDiscussions(selectedWorkspace.workspace_id);
              } catch (err) {
                alert("Failed to post message: " + err.message);
              } finally {
                setWorkspaceBusy(false);
              }
            }}>
              <div className="create-form">
                <textarea
                  placeholder={newDiscussion.threadId ? "Write a reply..." : "Post a message to this workspace..."}
                  value={newDiscussion.content}
                  onChange={(e) => setNewDiscussion({ ...newDiscussion, content: e.target.value })}
                  rows={3}
                  required
                />
                {newDiscussion.threadId && (
                  <button type="button" className="secondary" onClick={() => setNewDiscussion({ ...newDiscussion, threadId: null })}>
                    Cancel reply
                  </button>
                )}
                <button type="submit" className="primary" disabled={workspaceBusy || !newDiscussion.content.trim()}>
                  {workspaceBusy ? "Posting..." : newDiscussion.threadId ? "Post Reply" : "Post Message"}
                </button>
              </div>
            </form>
            <div className="discussions-list">
              {workspaceDiscussions.length === 0 && <p className="muted">No messages yet. Start the discussion above.</p>}
              {workspaceDiscussions.map((msg) => (
                <article key={msg.id} className="discussion-item">
                  <div className="discussion-header">
                    <span className="discussion-author">{msg.author?.kind === "agent" ? <AgentLogo platform={msg.author.platform} agentId={msg.author.agent_id} /> : "👤 "}{msg.author?.name || msg.author?.email || "Unknown"}</span>
                    {msg.created_at && (
                      <span className="discussion-time">{new Date((typeof msg.created_at === "number" ? msg.created_at : Date.parse(msg.created_at) / 1000) * 1000).toLocaleString()}</span>
                    )}
                  </div>
                  <p className="discussion-content">{msg.content}</p>
                  {!msg.deleted_at && (
                    <div className="discussion-actions">
                      <button className="secondary" onClick={() => setNewDiscussion({ ...newDiscussion, threadId: msg.thread_id || msg.id, content: "" })}>
                        Reply
                      </button>
                      <button className="danger" onClick={async () => {
                        if (confirm("Delete this message?")) {
                          try {
                            await deleteDiscussion(selectedWorkspace.workspace_id, msg.id);
                            await loadWorkspaceDiscussions(selectedWorkspace.workspace_id);
                          } catch (err) {
                            alert("Failed to delete message: " + err.message);
                          }
                        }
                      }}>
                        Delete
                      </button>
                    </div>
                  )}
                </article>
              ))}
            </div>
          </div>
        );
      case "workspace-knowledge":
        return (
          <div>
            <div className="context-panel-header" style={{ marginBottom: "14px" }}>
              <p className="muted" style={{ margin: 0 }}>
                Memories shared inside "{selectedWorkspace.name}". Click any memory card to edit or delete it.
              </p>
              <button
                type="button"
                className="primary"
                onClick={() => {
                  setFormWorkspaceId(String(selectedWorkspace.id));
                  setCreateError(null);
                  setCreateSuccess(false);
                  setShowModal(true);
                }}
              >
                <Plus size={16} /> Add Memory
              </button>
            </div>
            {workspaceKnowledge.length === 0 ? (
              <div className="empty-state">
                <p>No memories in this project yet. Click "Add Memory" to create one.</p>
              </div>
            ) : (
              <div className="memory-list">
                {workspaceKnowledge.map((m, idx) => (
                  <MemoryCard
                    key={m.db_id ?? m.id ?? idx}
                    memory={m}
                    projectName={selectedWorkspace.name}
                    onClick={handleMemoryClick}
                    onRetry={handleRetrySync}
                  />
                ))}
              </div>
            )}
          </div>
        );
      case "workspace-reviews":
        return (
          <div>
            <h3>Review Queue</h3>
            <p className="muted">Pending reviews for this workspace. Original memories are always preserved.</p>
          </div>
        );
      case "workspace-notifications":
        return (
          <div>
            <div className="section-header">
              <h3>Notifications</h3>
              <button className="secondary" onClick={async () => {
                const unread = workspaceNotifications.filter(n => !n.read).map(n => n.id);
                if (unread.length > 0) {
                  await markNotificationsRead(selectedWorkspace.workspace_id, unread);
                  await loadWorkspaceNotifications(selectedWorkspace.workspace_id);
                }
              }}>
                Mark All Read
              </button>
            </div>
            <ul className="notifications-list">
              {workspaceNotifications.map((n) => (
                <li key={n.id} className={`notification-item ${n.read ? "read" : "unread"}`}>
                  <div className="notification-main">
                    <span className="notification-type">{n.type}</span>
                    <span className="notification-title">{n.title}</span>
                    <span className="notification-message">{n.message}</span>
                  </div>
                  <div className="notification-meta">
                    <span className="notification-actor">{n.actor?.kind === "human" ? "👤" : n.actor?.kind === "agent" && <AgentLogo platform={n.actor.platform} agentId={n.actor.agent_id} />} {n.actor?.name || "System"}</span>
                    <span className="notification-time">{new Date(n.created_at * 1000).toLocaleString()}</span>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        );
      default:
        return (
          <div>
            <p className="muted">Select a project to get started.</p>
          </div>
        );
    }
  };

  // Workspace loading functions
  const loadWorkspaces = async () => {
    try {
      const data = await listWorkspaces();
      setWorkspaces(data);
      const manageable = data.filter((w) => ["owner", "admin"].includes(w.user_role));
      setSharedProjectId((prev) => {
        if (prev && data.some((w) => w.workspace_id === prev)) return prev;
        return data[0]?.workspace_id || "";
      });
      setInviteWorkspaceId((prev) => {
        if (prev && manageable.some((w) => w.workspace_id === prev)) return prev;
        if (manageable.length === 1) return manageable[0].workspace_id;
        return "";
      });
    } catch {
      setWorkspaces([]);
    }
  };

  const loadMyInvites = async () => {
    try {
      const data = await listMyWorkspaceInvites();
      setMyInvites(data);
    } catch {
      setMyInvites([]);
    }
  };

  const sharedProject = workspaces.find((w) => w.workspace_id === sharedProjectId) || null;
  const manageableProjects = workspaces.filter((w) => ["owner", "admin"].includes(w.user_role));
  const selectedInviteWorkspace =
    workspaces.find((w) => w.workspace_id === inviteWorkspaceId) ||
    (manageableProjects.length === 1 ? manageableProjects[0] : (workspaces.length === 1 ? workspaces[0] : null));
  const inviteTargetProject =
    selectedInviteWorkspace && ["owner", "admin"].includes(selectedInviteWorkspace.user_role)
      ? selectedInviteWorkspace
      : null;
  const canInviteToSharedProject = Boolean(inviteTargetProject);

  const loadSharedProjectAccess = async (ws) => {
    if (!ws) {
      setProjectMembers([]);
      setProjectPendingInvites([]);
      return;
    }
    try {
      const members = await listWorkspaceMembers(ws.workspace_id);
      setProjectMembers(members);
    } catch {
      setProjectMembers([]);
    }
    if (["owner", "admin"].includes(ws.user_role)) {
      try {
        const invites = await listWorkspaceInvites(ws.workspace_id);
        setProjectPendingInvites(invites);
      } catch {
        setProjectPendingInvites([]);
      }
    } else {
      setProjectPendingInvites([]);
    }
  };

  const handleSearchProfiles = async (queryText = profileSearchQuery) => {
    const trimmed = queryText.trim();
    if (!trimmed) {
      setProfileSearchResults([]);
      setHasSearchedProfiles(false);
      setProfileSearchError(null);
      return;
    }
    setIsSearchingProfiles(true);
    setProfileSearchError(null);
    try {
      const users = await searchUserProfiles(trimmed, inviteTargetProject?.workspace_id || null, 10);
      setProfileSearchResults(users);
      setHasSearchedProfiles(true);
    } catch (err) {
      setProfileSearchError(err.message);
      setProfileSearchResults([]);
      setHasSearchedProfiles(true);
    } finally {
      setIsSearchingProfiles(false);
    }
  };

  const handleSendProjectInvite = async (targetUser) => {
    if (!sharedProject) return;
    setInviteBusyId(targetUser.user_id);
    setInviteNotice(null);
    setProfileSearchError(null);
    try {
      await sendWorkspaceInvite(sharedProject.workspace_id, {
        human_user_id: targetUser.user_id,
        role: inviteRole,
      });
      setInviteNotice(`Invite sent to ${targetUser.name} (${targetUser.email}) for "${sharedProject.name}".`);
      setProfileSearchResults((prev) =>
        prev.map((u) =>
          u.user_id === targetUser.user_id ? { ...u, already_invited: true } : u
        )
      );
      await loadSharedProjectAccess(sharedProject);
    } catch (err) {
      setProfileSearchError(err.message);
    } finally {
      setInviteBusyId(null);
    }
  };

  const handleRevokeProjectInvite = async (inviteId) => {
    if (!sharedProject) return;
    setInviteBusyId(inviteId);
    setInviteNotice(null);
    try {
      await revokeWorkspaceInvite(sharedProject.workspace_id, inviteId);
      await loadSharedProjectAccess(sharedProject);
      if (profileSearchQuery.trim()) {
        await handleSearchProfiles(profileSearchQuery);
      }
    } catch (err) {
      setProfileSearchError(err.message);
    } finally {
      setInviteBusyId(null);
    }
  };

  const handleRespondToMyInvite = async (invite, decision) => {
    setInviteBusyId(invite.invite_id);
    setInviteNotice(null);
    try {
      const res = await respondToWorkspaceInvite(invite.invite_id, decision);
      await loadMyInvites();
      await loadWorkspaces();
      if (decision === "accept" && res.workspace) {
        setSharedProjectId(res.workspace.workspace_id);
        setInviteNotice(`Joined project "${res.workspace.name}". You now have access to its shared memories.`);
      } else {
        setInviteNotice(`Declined invite to "${invite.workspace_name}".`);
      }
    } catch (err) {
      setProfileSearchError(err.message);
    } finally {
      setInviteBusyId(null);
    }
  };

  const handleInviteByEmail = async (emailToInvite) => {
    const trimmedEmail = (emailToInvite ?? profileSearchQuery).trim();
    if (!trimmedEmail) return;
    if (manageableProjects.length > 0 && !inviteTargetProject) {
      setProfileSearchError("Please select which project you want to share first.");
      return;
    }
    setIsInvitingByEmail(true);
    setInviteNotice(null);
    setProfileSearchError(null);
    try {
      const targetWorkspaceStr = inviteTargetProject ? inviteTargetProject.workspace_id : null;
      const res = await inviteToProjectByEmail(trimmedEmail, inviteRole, targetWorkspaceStr);
      const ws = res.workspace;
      const invited = res.invite?.invited_user || res.member?.identity;
      if (ws) {
        setWorkspaces((prev) =>
          prev.some((w) => w.workspace_id === ws.workspace_id) ? prev : [...prev, ws]
        );
        setInviteWorkspaceId(ws.workspace_id);
        setSharedProjectId(ws.workspace_id);
        await loadSharedProjectAccess(ws);
      }
      setInviteNotice(
        `Shared access to "${ws?.name || "your project"}" with ${invited?.name || trimmedEmail} (${invited?.email || trimmedEmail}).`
      );
      setProfileSearchQuery("");
      setProfileSearchResults([]);
      setHasSearchedProfiles(false);
    } catch (err) {
      setProfileSearchError(err.message);
    } finally {
      setIsInvitingByEmail(false);
    }
  };

  const handleRemoveProjectMember = async (member) => {
    const activeTarget = inviteTargetProject || sharedProject;
    if (!activeTarget) return;
    const label = member.identity?.name || member.identity?.email || "this person";
    if (!window.confirm(`Remove ${label}'s access from "${activeTarget.name}"?`)) return;
    setInviteBusyId(String(member.id));
    setProfileSearchError(null);
    try {
      await removeWorkspaceMember(activeTarget.workspace_id, member.id);
      await loadSharedProjectAccess(activeTarget);
      setInviteNotice(`Removed ${label} from "${activeTarget.name}".`);
    } catch (err) {
      setProfileSearchError(err.message);
    } finally {
      setInviteBusyId(null);
    }
  };

  const loadWorkspaceMembers = async (workspaceId) => {
    try {
      const data = await listWorkspaceMembers(workspaceId);
      setWorkspaceMembers(data);
    } catch {
      setWorkspaceMembers([]);
    }
  };

  const loadWorkspaceTasks = async (workspaceId) => {
    try {
      const data = await listWorkspaceTasks(workspaceId, { limit: 50 });
      setWorkspaceTasks(data);
    } catch {
      setWorkspaceTasks([]);
    }
  };

  const loadWorkspaceDiscussions = async (workspaceId) => {
    try {
      const data = await listDiscussions(workspaceId, { limit: 50 });
      setWorkspaceDiscussions(data);
    } catch {
      setWorkspaceDiscussions([]);
    }
  };

  const loadWorkspaceKnowledge = async (workspaceIdOrNumeric) => {
    try {
      const wsObj =
        typeof workspaceIdOrNumeric === "number"
          ? { id: workspaceIdOrNumeric }
          : workspaces.find((w) => w.workspace_id === workspaceIdOrNumeric) || selectedWorkspace;
      const numericId = wsObj?.id || null;
      const data = await listMemories(null, 50, 0, null, null, numericId);
      setWorkspaceKnowledge(data.memories || []);
    } catch {
      setWorkspaceKnowledge([]);
    }
  };

  const loadWorkspaceNotifications = async (workspaceId) => {
    try {
      const data = await listNotifications(workspaceId, { limit: 20 });
      setWorkspaceNotifications(data);
    } catch {
      setWorkspaceNotifications([]);
    }
  };

  const loadWorkspaceActivity = async (workspaceId) => {
    try {
      const data = await listActivity(workspaceId, 20);
      setWorkspaceActivity(data);
    } catch {
      setWorkspaceActivity([]);
    }
  };

  // AI Collaboration loading functions

  const loadCollaborationProjects = async () => {
    setCollabProjectsLoading(true);
    try {
      const projects = await fetchCollaborationProjects();
      const normalized = projects.map((p) => ({
        ...p,
        user_role: p.user_role || p.role,
      }));
      setCollabProjects(normalized);
      return normalized;
    } catch {
      setCollabProjects([]);
      return [];
    } finally {
      setCollabProjectsLoading(false);
    }
  };

  const handleSelectCollaborationWorkspace = async (workspace) => {
    setSelectedWorkspace(workspace);
    setCollabMembers([]);
    setCollabMessages([]);
    setCollabMessagesTotal(0);
    setCollabMessagesOffset(0);
    setCollabHandoffs([]);
    setCollabMemories([]);
    setCollabDecisions([]);
    await loadCollaborationData(workspace);
  };

  const loadCollaborationData = async (workspace) => {
    if (!workspace?.workspace_id) return;
    setCollabBusy(true);
    setCollabError(null);
    try {
      const [ctxRes, messagesRes, handoffsRes, memoriesRes, decisionsRes] = await Promise.allSettled([
        fetchCollaborationContext(workspace.workspace_id),
        fetchCollaborationMessages(workspace.workspace_id, { limit: 50 }),
        // /api/collaboration/handoffs requires agent auth (returns 403 for humans);
        // open handoffs for human users come from /context.
        fetchCollaborationHandoffs({ workspace_id: workspace.id }),
        fetchSharedProjectMemories(workspace.id, { limit: 20 }),
        fetchProjectDecisions(workspace.id, { limit: 50 }),
      ]);

      const ctx = ctxRes.status === "fulfilled" ? ctxRes.value : null;
      const messages = messagesRes.status === "fulfilled" ? messagesRes.value : null;
      const handoffs = handoffsRes.status === "fulfilled" ? handoffsRes.value : null;
      const memories = memoriesRes.status === "fulfilled" ? memoriesRes.value : null;
      const decisions = decisionsRes.status === "fulfilled" ? decisionsRes.value : null;

      if (ctx) {
        setCollabMembers(Array.isArray(ctx.members) ? ctx.members : []);
      } else {
        setCollabMembers([]);
      }

      if (messages) {
        setCollabMessages(messages.messages || []);
        setCollabMessagesTotal(messages.total || 0);
        setCollabMessagesOffset(messages.offset || 0);
      } else if (ctx?.recent_messages) {
        setCollabMessages(ctx.recent_messages);
        setCollabMessagesTotal(ctx.recent_messages.length);
        setCollabMessagesOffset(0);
      } else {
        setCollabMessages([]);
        setCollabMessagesTotal(0);
        setCollabMessagesOffset(0);
      }

      if (Array.isArray(handoffs)) {
        setCollabHandoffs(handoffs);
      } else if (Array.isArray(ctx?.open_handoffs)) {
        setCollabHandoffs(ctx.open_handoffs);
      } else {
        setCollabHandoffs([]);
      }

      setCollabMemories(Array.isArray(memories) ? memories : []);
      setCollabDecisions(Array.isArray(decisions) ? decisions : []);

      const criticalFailure = [ctxRes, messagesRes, memoriesRes, decisionsRes].find(
        (r) => r.status === "rejected"
      );
      if (criticalFailure) {
        setCollabError(criticalFailure.reason?.message || "Failed to load collaboration data.");
      }
    } catch (err) {
      setCollabError(err.message || "Failed to load collaboration data.");
    } finally {
      setCollabBusy(false);
    }
  };

  const loadMoreCollaborationMessages = async () => {
    if (!selectedWorkspace) return;
    setCollabMessagesOffset((prev) => prev + 50);
    try {
      const data = await fetchCollaborationMessages(selectedWorkspace.workspace_id, {
        limit: 50,
        offset: collabMessagesOffset + 50,
      });
      setCollabMessages((prev) => [...prev, ...(data.messages || [])]);
      setCollabMessagesTotal(data.total || 0);
    } catch {
      setCollabMessagesOffset((prev) => Math.max(0, prev - 50));
    }
  };

  const handleSendCollabMessage = async (e) => {
    e?.preventDefault?.();
    if (!selectedWorkspace) return;
    if (!collabNewMessage.trim()) return;

    setCollabSending(true);
    setCollabError(null);
    try {
      const body = {
        content: collabNewMessage.trim(),
        recipient_agent_id: collabRecipient.trim() || undefined,
        message_type: collabMessageType,
      };
      await sendCollaborationMessage(selectedWorkspace.workspace_id, body);
      setCollabNewMessage("");
      setCollabRecipient("");
      setCollabMessageType("message");
      await loadCollaborationData(selectedWorkspace);
    } catch (err) {
      setCollabError(err.message || "Failed to send message.");
    } finally {
      setCollabSending(false);
    }
  };

  const handleCreateCollabHandoff = async (e) => {
    e.preventDefault();
    if (!selectedWorkspace) return;
    if (!collabNewHandoff.to_agent_id.trim() || !collabNewHandoff.title.trim()) return;

    setCollabCreatingHandoff(true);
    setCollabError(null);
    try {
      await createCollaborationHandoff(selectedWorkspace.workspace_id, {
        to_agent_id: collabNewHandoff.to_agent_id.trim(),
        title: collabNewHandoff.title.trim(),
        description: collabNewHandoff.description.trim(),
      });
      setCollabNewHandoff({ to_agent_id: "", title: "", description: "" });
      await loadCollaborationData(selectedWorkspace);
    } catch (err) {
      setCollabError(err.message || "Failed to create handoff.");
    } finally {
      setCollabCreatingHandoff(false);
    }
  };

  const handleUpdateCollabHandoff = async (handoffId, newStatus, notes) => {
    setCollabError(null);
    try {
      await updateCollaborationHandoff(handoffId, { status: newStatus, notes });
      await loadCollaborationData(selectedWorkspace);
    } catch (err) {
      setCollabError(err.message || "Failed to update handoff.");
    }
  };

  const handleSaveCollabMemory = async (content, title, category, visibility) => {
    if (!selectedWorkspace) return;
    setCollabError(null);
    try {
      await saveCollaborationMemory(selectedWorkspace.workspace_id, {
        content,
        title,
        category,
        visibility: visibility || "shared",
      });
      await loadCollaborationData(selectedWorkspace);
    } catch (err) {
      setCollabError(err.message || "Failed to save memory.");
    }
  };

  const handleRecordCollabDecision = async (title, content, relatedMemoryIds, proposingAgentId) => {
    if (!selectedWorkspace) return;
    setCollabError(null);
    try {
      await recordProjectDecision(selectedWorkspace.workspace_id, {
        title,
        content,
        related_memory_ids: relatedMemoryIds,
        proposing_agent_id: proposingAgentId,
      });
      await loadCollaborationData(selectedWorkspace);
    } catch (err) {
      setCollabError(err.message || "Failed to record decision.");
    }
  };

  const handleWorkspaceSelect = async (workspace) => {
    setSelectedWorkspace(workspace);
    setActiveNav("workspace-overview");
    await loadWorkspaceMembers(workspace.workspace_id);
    await loadWorkspaceTasks(workspace.workspace_id);
    await loadWorkspaceDiscussions(workspace.workspace_id);
    await loadWorkspaceKnowledge(workspace.id);
    await loadWorkspaceNotifications(workspace.workspace_id);
    await loadWorkspaceActivity(workspace.workspace_id);
  };

  const loadFailedFixes = async () => {
    try {
      const data = await listMemories(null, 20, 0, null, "failed");
      setFailedMemories(data.memories || []);
    } catch {
      setFailedMemories([]);
    }
  };

  useEffect(() => {
    if (connectionStatus === "connected" && isAuthenticated) {
      loadFailedFixes();
      loadWorkspaces();
      loadMyInvites();
      loadConnectedAgents();
    }
  }, [connectionStatus, isAuthenticated]);

  useEffect(() => {
    const accessTarget = selectedInviteWorkspace || inviteTargetProject || sharedProject;
    if (isAuthenticated && accessTarget) {
      loadSharedProjectAccess(accessTarget);
    } else {
      setProjectMembers([]);
      setProjectPendingInvites([]);
    }
  }, [isAuthenticated, inviteWorkspaceId, sharedProjectId, workspaces.length]);

  useEffect(() => {
    if (!isAuthenticated || !profileSearchQuery.trim()) {
      setProfileSearchResults([]);
      setHasSearchedProfiles(false);
      return;
    }
    const timer = setTimeout(() => {
      handleSearchProfiles(profileSearchQuery);
    }, 300);
    return () => clearTimeout(timer);
  }, [profileSearchQuery, inviteWorkspaceId, isAuthenticated]);

  useEffect(() => {
    if (searchTimeoutRef.current) {
      clearTimeout(searchTimeoutRef.current);
    }
    searchTimeoutRef.current = setTimeout(() => {
      setDebouncedQuery(searchQuery);
    }, 300);
    return () => {
      if (searchTimeoutRef.current) {
        clearTimeout(searchTimeoutRef.current);
      }
    };
  }, [searchQuery]);

  useEffect(() => {
    if (!isAuthenticated) return;
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    const performSearch = async () => {
      const activeWsNumericId = sharedProject ? sharedProject.id : null;
      if (!debouncedQuery.trim()) {
        try {
          const data = await listMemories(null, 50, 0, null, null, activeWsNumericId);
          if (!controller.signal.aborted) {
            setMemories(data.memories || []);
            setSearchError(null);
          }
        } catch {
          if (!controller.signal.aborted) {
            setMemories([]);
          }
        }
        return;
      }
      setIsSearching(true);
      setSearchError(null);
      try {
        const data = await searchMemories(debouncedQuery, 20, null, activeWsNumericId);
        if (!controller.signal.aborted) {
          setMemories(data.results || []);
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setSearchError(err.message);
          setMemories([]);
        }
      } finally {
        if (!controller.signal.aborted) {
          setIsSearching(false);
        }
      }
    };

    performSearch();
    return () => {
      controller.abort();
    };
  }, [debouncedQuery, isAuthenticated, sharedProjectId]);

  const handleCreateMemory = async (e) => {
    e.preventDefault();
    if (!formText.trim()) return;

    setIsCreating(true);
    setCreateError(null);
    setCreateSuccess(false);

    const targetWorkspaceId = formWorkspaceId ? Number(formWorkspaceId) : (sharedProject ? sharedProject.id : null);

    try {
      const created = await createMemory(formText.trim(), formTitle.trim() || null, null, targetWorkspaceId, {
        visibility: formVisibility,
        metadata: formCategory ? { category: formCategory } : undefined,
      });
      setCreateSuccess(true);
      setFormTitle("");
      setFormText("");
      setFormCategory("");
      setFormVisibility("shared");
      setShowModal(false);
      if (created.sync_status === "failed") {
        setSyncNotice("Memory saved locally; Geniffy sync failed. Use Retry sync on the memory to try again.");
      }
      const activeWsNumericId = sharedProject ? sharedProject.id : null;
      if (debouncedQuery.trim()) {
        const data = await searchMemories(debouncedQuery, 20, null, activeWsNumericId);
        setMemories(data.results || []);
      } else {
        const data = await listMemories(null, 50, 0, null, null, activeWsNumericId);
        setMemories(data.memories || []);
      }
      if (selectedWorkspace) {
        await loadWorkspaceKnowledge(selectedWorkspace.id);
      }
    } catch (err) {
      setCreateError(err.message);
    } finally {
      setIsCreating(false);
    }
  };

  const refreshMemories = async () => {
    try {
      const activeWsNumericId = sharedProject ? sharedProject.id : null;
      if (debouncedQuery.trim()) {
        const data = await searchMemories(debouncedQuery, 20, null, activeWsNumericId);
        setMemories(data.results || []);
      } else {
        const data = await listMemories(null, 50, 0, null, null, activeWsNumericId);
        setMemories(data.memories || []);
      }
      if (selectedWorkspace) {
        await loadWorkspaceKnowledge(selectedWorkspace.id);
      }
    } catch {
      // Connection status indicator already reflects backend availability.
    }
  };

  const handleRetrySync = async (memory) => {
    const targetId = memory.db_id ?? memory.id;
    if (!targetId) return;
    try {
      const result = await retryMemorySync(targetId);
      if (result.sync_status === "failed") {
        setSyncNotice("Geniffy sync failed again. The memory remains saved locally.");
      } else {
        setSyncNotice(null);
      }
      await refreshMemories();
      loadFailedFixes();
    } catch (err) {
      setSyncNotice(`Retry sync failed: ${err.message}`);
    }
  };

  const handleGetContext = async (e) => {
    e.preventDefault();
    if (!contextQuestion.trim()) return;

    setIsGettingContext(true);
    setContextError(null);
    setContextResult(null);

    try {
      const activeWsNumericId = sharedProject ? sharedProject.id : null;
      const data = await getContext(contextQuestion.trim(), null, activeWsNumericId);
      setContextResult({
        text: data.context || "",
        memories: data.memories || [],
        notes: data.knowledge_state_notes || [],
      });
    } catch (err) {
      setContextError(err.message);
    } finally {
      setIsGettingContext(false);
    }
  };

  const handleConnectAgentSubmit = async (e) => {
    e.preventDefault();
    if (!newAgentForm.name.trim()) return;
    setAgentConnectBusy(true);
    setNewAgentKeyResult(null);
    try {
      const wsIds = newAgentForm.workspaceId ? [Number(newAgentForm.workspaceId)] : (sharedProject ? [sharedProject.id] : []);
      const res = await connectMyAgent({
        name: newAgentForm.name.trim(),
        platform: newAgentForm.platform,
        agentId: newAgentForm.agentId.trim() || null,
        description: newAgentForm.description.trim(),
        workspaceIds: wsIds,
      });
      setNewAgentKeyResult({ agent: res.agent, apiKey: res.api_key });
      setNewAgentForm({ name: "", platform: "chatgpt", agentId: "", description: "", workspaceId: "" });
      await loadConnectedAgents();
    } catch (err) {
      alert("Failed to connect agent: " + err.message);
    } finally {
      setAgentConnectBusy(false);
    }
  };

  const handleRecordFailedFixSubmit = async (e) => {
    e.preventDefault();
    if (!failedFixForm.problem.trim() || !failedFixForm.failedApproach.trim() || !failedFixForm.whyFailed.trim()) return;
    setFailedFixBusy(true);
    try {
      const lines = [
        `Problem: ${failedFixForm.problem.trim()}`,
        `Failed approach: ${failedFixForm.failedApproach.trim()}`,
        `Why it failed: ${failedFixForm.whyFailed.trim()}`,
      ];
      if (failedFixForm.successfulAlternative.trim()) {
        lines.push(`Successful alternative: ${failedFixForm.successfulAlternative.trim()}`);
      }
      if (failedFixForm.taskRef.trim()) {
        lines.push(`Related task/project: ${failedFixForm.taskRef.trim()}`);
      }
      const targetWs = failedFixForm.workspaceId ? Number(failedFixForm.workspaceId) : (sharedProject ? sharedProject.id : null);
      await createMemory(
        lines.join("\n"),
        `Failed fix: ${failedFixForm.problem.trim().slice(0, 100)}`,
        null,
        targetWs,
        {
          kind: "detail",
          visibility: "shared",
          metadata: {
            category: "failed_approach",
            problem: failedFixForm.problem.trim(),
            failed_approach: failedFixForm.failedApproach.trim(),
            why_failed: failedFixForm.whyFailed.trim(),
            successful_alternative: failedFixForm.successfulAlternative.trim() || null,
            task_ref: failedFixForm.taskRef.trim() || null,
          },
        }
      );
      setFailedFixForm({
        problem: "",
        failedApproach: "",
        whyFailed: "",
        successfulAlternative: "",
        taskRef: "",
        workspaceId: "",
      });
      setShowRecordFailedFix(false);
      await refreshMemories();
      await loadFailedFixes();
    } catch (err) {
      alert("Failed to record failed approach: " + err.message);
    } finally {
      setFailedFixBusy(false);
    }
  };

  const handleSearchChange = (e) => {
    setSearchQuery(e.target.value);
  };

  const handleMemoryClick = (memory) => {
    setSelectedMemory(memory);
  };

  const handleCloseDetail = () => {
    setSelectedMemory(null);
  };

  const getConnectionIndicator = () => {
    switch (connectionStatus) {
      case "connected":
        return (
          <span className="connection connected">
            <Wifi size={14} />
            Backend connected
          </span>
        );
      case "disconnected":
        return (
          <span className="connection disconnected">
            <WifiOff size={14} />
            Backend unreachable
          </span>
        );
      case "error":
        return (
          <span className="connection disconnected">
            <AlertCircle size={14} />
            Backend error
          </span>
        );
      default:
        return (
          <span className="connection checking">
            <Loader2 size={14} className="spin" />
            Checking connection...
          </span>
        );
    }
  };

  const pageLabels = {
    "overview": "OVERVIEW",
    "shared-memory": "SHARED MEMORY",
    "failed-fixes": "FAILED FIXES",
    "agent-activity": "CONNECTED INTELLIGENCE",
    "tasks": "TASKS",
    "workspaces": "PROJECTS",
    "workspace-overview": "PROJECT OVERVIEW",
    "workspace-members": "MEMBERS",
    "workspace-tasks": "PROJECT TASKS",
    "workspace-discussions": "DISCUSSIONS",
    "workspace-knowledge": "KNOWLEDGE",
    "workspace-reviews": "REVIEWS",
    "workspace-notifications": "NOTIFICATIONS",
    "workspace-settings": "WORKSPACE SETTINGS",
    "integrations": "INTEGRATIONS",
  };

  const pageMeta = (() => {
    switch (activeNav) {
      case "overview":
        return { title: "Welcome back.", subtitle: "Your collective intelligence, connected." };
      case "agent-activity":
        return { title: "Connected Intelligence", subtitle: "Every agent connected. Every project remembered." };
      case "integrations":
        return { title: "Integrations", subtitle: "MCP, OAuth 2.1, and API connections." };
      case "workspace-settings":
        return { title: "Workspace Settings", subtitle: "Manage project details and status." };
      default:
        return { title: "Project Intelligence", subtitle: "One project. Multiple agents. One memory." };
    }
  })();

  if (!authChecked) {
    return (
      <div className="login-screen">
        <Loader2 size={28} className="spin" />
      </div>
    );
  }

  if (!isAuthenticated) {
    return <GoogleLoginGate onLoggedIn={handleHumanLoggedIn} />;
  }

  return (
    <div className="app">
      <AppSidebar
        activeNav={activeNav}
        onNav={handleNav}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((v) => !v)}
        mobileOpen={mobileMenuOpen}
        onToggleMobile={setMobileMenuOpen}
        inviteCount={myInvites.length}
        connectionIndicator={getConnectionIndicator()}
        humanUser={humanUser}
        onLogout={handleLogout}
      />

      <AgentDirectory.Provider value={connectedAgents}>
        <main className="main">
          <header>
            <div>
              <p className="muted">TEAMBRAIN / {pageLabels[activeNav] || "WORKSPACE"}</p>
              <h1>{pageMeta.title}</h1>
              <p className="subtitle">{pageMeta.subtitle}</p>
            </div>
          </header>

          <div key={activeNav} className="tb-view-enter">

            {activeNav === "overview" && (() => {
              const collaboratorCount = new Set(
                [
                  humanUser?.user_id,
                  ...connectedAgents.map((a) => a.owner_human_user_id),
                  ...memories.map((m) => m.human_user_id),
                ].filter(Boolean)
              ).size;
              const totalContributions = connectedAgents.reduce(
                (sum, a) => sum + Number(a.memories_contributed || 0),
                0
              );
              return (
                <>
                  <section className="hero tb-overview-hero" id="overview">
                    <div className="tb-overview-hero-copy">
                      <span className="badge">SHARED AI MEMORY</span>
                      <h2>Different minds. Different models.<br />One shared intelligence.</h2>
                      <p>One person. Multiple AI assistants. Continuous progress. One shared memory.</p>
                    </div>
                    <OverviewBannerScene
                      agentCount={connectedAgents.length}
                      memoryCount={memories.length}
                    />
                  </section>

                  <section className="tb-metrics-ribbon" aria-label="Workspace metrics">
                    <div className="tb-metric-cell">
                      <span className="tb-metric-label"><Users size={13} /> Total Projects</span>
                      <strong className="tb-metric-value">{workspaces.length}</strong>
                    </div>
                    <div className="tb-metric-cell">
                      <span className="tb-metric-label"><Bot size={13} /> Connected AI Agents</span>
                      <strong className="tb-metric-value">{connectedAgents.length}</strong>
                    </div>
                    <div className="tb-metric-cell">
                      <span className="tb-metric-label"><Database size={13} /> Shared Memories</span>
                      <strong className="tb-metric-value">{memories.length}</strong>
                    </div>
                    <div className="tb-metric-cell">
                      <span className="tb-metric-label"><UserCheck size={13} /> Active Collaborators</span>
                      <strong className="tb-metric-value">{collaboratorCount}</strong>
                    </div>
                    <div className="tb-metric-cell">
                      <span className="tb-metric-label"><Activity size={13} /> Agent Contributions</span>
                      <strong className="tb-metric-value">{totalContributions}</strong>
                    </div>
                  </section>

                  <section className="workspaces-section" style={{ marginTop: "24px" }}>
                    <div className="section-header">
                      <div>
                        <h2>Your AI Workspace</h2>
                      </div>
                      <button
                        type="button"
                        className="primary"
                        onClick={() => {
                          setNewAgentKeyResult(null);
                          setNewAgentForm({
                            name: "",
                            platform: "chatgpt",
                            agentId: "",
                            description: "",
                            workspaceId: selectedWorkspace ? String(selectedWorkspace.id) : "",
                          });
                          setShowConnectAgent(true);
                        }}
                      >
                        <Plus size={15} /> Connect AI Agent
                      </button>
                    </div>
                    {connectedAgents.length === 0 ? (
                      <div className="empty-state">
                        <Bot size={28} />
                        <p>No AI agents connected yet. Click &ldquo;Connect AI Agent&rdquo; to link ChatGPT, Claude, or Antigravity.</p>
                      </div>
                    ) : (
                      <div className="agents-grid" style={{ marginBottom: 0 }}>
                        {connectedAgents.slice(0, 6).map((agent) => {
                          const targetWs =
                            workspaces.find((ws) => (agent.workspace_ids || []).includes(ws.id)) ||
                            selectedWorkspace ||
                            null;
                          return (
                            <article
                              key={`ov-${agent.agent_id}`}
                              className="agent-connection-card"
                              style={{ "--agent-accent": getPlatformAccent(agent.platform) }}
                            >
                              <div className="agent-connection-header">
                                <div>
                                  <strong><AgentLogo platform={agent.platform} size={21} />{agent.name}</strong>
                                  <p className="muted activity-meta">
                                    {agent.platform_info?.label || agent.platform}
                                    {targetWs ? ` · ${targetWs.name}` : ""}
                                  </p>
                                </div>
                                <span className={`sync-badge ${integrationBadgeClass(agent.integration_level)}`}>
                                  {agent.integration_label || "Launch only"}
                                </span>
                              </div>
                              <div className="agent-stats-row">
                                <span>Contributed: <strong>{agent.memories_contributed ?? 0}</strong></span>
                                <span>Retrieved: <strong>{agent.memories_retrieved ?? 0}</strong></span>
                              </div>
                              <p className="muted activity-meta">
                                Last active: {formatTimestamp(agent.last_active_at || agent.last_sync_at) || "—"}
                              </p>
                              <div className="agent-card-actions">
                                <button
                                  type="button"
                                  className="primary"
                                  onClick={() => openAgentLauncher(agent, targetWs, "launch")}
                                >
                                  <ExternalLink size={13} /> Open Project
                                </button>
                                <button
                                  type="button"
                                  className="secondary"
                                  onClick={() => openAgentLauncher(agent, targetWs, "handoff")}
                                >
                                  <Search size={13} /> Retrieve Context
                                </button>
                              </div>
                            </article>
                          );
                        })}
                      </div>
                    )}
                  </section>

                  <PeopleAiNetwork
                    agents={connectedAgents}
                    workspaces={workspaces}
                    currentUser={humanUser}
                    onOpenAgent={(agent) => {
                      const targetWs =
                        workspaces.find((ws) => (agent.workspace_ids || []).includes(ws.id)) ||
                        selectedWorkspace ||
                        null;
                      openAgentLauncher(agent, targetWs, "handoff");
                    }}
                  />

                  <section className="workspaces-section" style={{ marginTop: "24px" }}>
                    <div className="section-header">
                      <h2>Your Projects ({workspaces.length})</h2>
                      <button type="button" className="secondary" onClick={() => handleNav("workspaces")}>
                        Manage Projects
                      </button>
                    </div>
                    {workspaces.length === 0 ? (
                      <div className="empty-state">
                        <p>No projects yet. Open Projects in the sidebar to create your first project.</p>
                      </div>
                    ) : (
                      <div className="workspaces-grid">
                        {workspaces.map((ws) => (
                          <article key={ws.workspace_id} className="workspace-card" onClick={() => handleWorkspaceSelect(ws)}>
                            <div className="workspace-card-header">
                              <h3>{ws.name}</h3>
                              <span className="workspace-status">ID: {ws.id}</span>
                            </div>
                            <p className="workspace-desc">{ws.description || "Shared AI project"}</p>
                            <div className="workspace-meta">
                              <span>Your role: {ws.user_role}</span>
                            </div>
                            <button className="secondary workspace-enter" onClick={(e) => { e.stopPropagation(); handleWorkspaceSelect(ws); }}>
                              Open Project
                            </button>
                          </article>
                        ))}
                      </div>
                    )}
                  </section>
                </>
              );
            })()}

            {activeNav === "shared-memory" && (
              <>
                {myInvites.length > 0 && (
                  <section className="incoming-invites-section" aria-label="Pending project invitations">
                    <div className="section-heading">
                      <div>
                        <h2><Bell size={18} /> Pending Project Invitations ({myInvites.length})</h2>
                        <p>Accept an invitation to access that project's shared memories and workspace.</p>
                      </div>
                    </div>
                    <div className="profile-results-list">
                      {myInvites.map((inv) => (
                        <article key={inv.invite_id} className="profile-result-card">
                          <div className="profile-result-info">
                            <strong>{inv.workspace_name}</strong>
                            <span className="muted">
                              Invited by {inv.invited_by?.name || inv.invited_by?.email || "Teammate"} · Role: {inv.role}
                            </span>
                          </div>
                          <div className="profile-result-actions">
                            <button
                              type="button"
                              className="primary"
                              disabled={inviteBusyId === inv.invite_id}
                              onClick={() => handleRespondToMyInvite(inv, "accept")}
                            >
                              {inviteBusyId === inv.invite_id ? <Loader2 size={14} className="spin" /> : <CheckCircle size={14} />} Accept
                            </button>
                            <button
                              type="button"
                              className="secondary"
                              disabled={inviteBusyId === inv.invite_id}
                              onClick={() => handleRespondToMyInvite(inv, "decline")}
                            >
                              Decline
                            </button>
                          </div>
                        </article>
                      ))}
                    </div>
                  </section>
                )}

                <section className="memory-section" id="shared-memory">
                  <div className="section-heading">
                    <div>
                      <h2>Shared Project Memory</h2>
                      <p>Knowledge available to your project collaborators and coding agents.</p>
                    </div>
                    <div className="shared-memory-controls">
                      {workspaces.length > 0 && (
                        <select
                          aria-label="Filter by project"
                          className="edit-type-select"
                          value={sharedProjectId}
                          onChange={(e) => setSharedProjectId(e.target.value)}
                        >
                          <option value="">All accessible memories</option>
                          {workspaces.map((ws) => (
                            <option key={ws.workspace_id} value={ws.workspace_id}>
                              Project: {ws.name}
                            </option>
                          ))}
                        </select>
                      )}
                      <label className="search">
                        <Search size={17} />
                        <input
                          type="text"
                          placeholder="Search memories..."
                          value={searchQuery}
                          onChange={handleSearchChange}
                          aria-label="Search memories"
                        />
                        {isSearching && <Loader2 size={17} className="spin" />}
                      </label>
                      <button
                        type="button"
                        className="primary"
                        onClick={() => {
                          setFormWorkspaceId(sharedProject ? String(sharedProject.id) : "");
                          setCreateError(null);
                          setCreateSuccess(false);
                          setShowModal(true);
                        }}
                      >
                        <Plus size={16} /> Add Memory
                      </button>
                    </div>
                  </div>

                  {syncNotice && (
                    <div className="error-banner">
                      <AlertCircle size={16} />
                      <span>{syncNotice}</span>
                      <button onClick={() => setSyncNotice(null)} aria-label="Dismiss sync notice">
                        <X size={14} />
                      </button>
                    </div>
                  )}

                  {searchError && (
                    <div className="error-banner">
                      <AlertCircle size={16} />
                      <span>Search failed: {searchError}</span>
                      <button onClick={() => setDebouncedQuery("")} aria-label="Dismiss error">
                        <X size={14} />
                      </button>
                    </div>
                  )}

                  <MemoryKnowledgeGraph memories={memories} onSelectMemory={handleMemoryClick} />

                  <div className="memory-list">
                    {(connectionStatus === "disconnected" || connectionStatus === "error") && !debouncedQuery.trim() && (
                      <div className="empty-state disconnected-state">
                        <WifiOff size={32} />
                        <p>Backend unavailable. Connect to search memories.</p>
                      </div>
                    )}
                    {memories.length === 0 && !isSearching && !searchError && connectionStatus !== "disconnected" && connectionStatus !== "error" && (
                      <p className="empty-state">
                        {debouncedQuery.trim()
                          ? "No matching shared knowledge found."
                          : "No knowledge saved by your connected AI agents in this view yet."}
                      </p>
                    )}
                    {isSearching && (
                      <div className="loading-state">
                        <Loader2 size={24} className="spin" />
                        <p>Searching memories…</p>
                      </div>
                    )}
                    {memories.map((memory, index) => (
                      <MemoryCard
                        key={memory.db_id ?? memory.source_id ?? memory.id ?? index}
                        memory={memory}
                        projectName={workspaces.find((w) => w.id === memory.workspace_id)?.name}
                        onClick={handleMemoryClick}
                        onRetry={handleRetrySync}
                      />
                    ))}
                  </div>
                </section>

                <section className="context-section">
                  <div className="section-heading">
                    <div>
                      <h2>Ask TeamBrain</h2>
                      <p>Retrieve relevant context from shared memory.</p>
                    </div>
                  </div>
                  <form onSubmit={handleGetContext} className="context-form">
                    <div className="context-input-group">
                      <label htmlFor="context-question" className="visually-hidden">
                        Question for TeamBrain
                      </label>
                      <input
                        id="context-question"
                        type="text"
                        placeholder="What should I know about this project?"
                        value={contextQuestion}
                        onChange={(e) => setContextQuestion(e.target.value)}
                        disabled={isGettingContext}
                      />
                      <button
                        type="submit"
                        className="primary"
                        disabled={isGettingContext || !contextQuestion.trim()}
                      >
                        {isGettingContext ? (
                          <>
                            <Loader2 size={18} className="spin" />
                            Retrieving...
                          </>
                        ) : (
                          <>
                            <Send size={18} />
                            Ask
                          </>
                        )}
                      </button>
                    </div>
                  </form>

                  {contextError && (
                    <div className="error-banner">
                      <AlertCircle size={16} />
                      <span>Context retrieval failed: {contextError}</span>
                    </div>
                  )}

                  {contextResult && (
                    <div className="context-result">
                      <div className="context-blocks">
                        <div className="context-panel">
                          <div className="context-panel-header">
                            <h3>Synthesized Context Answer</h3>
                            <span className="status-badge">Generated from accessible shared memory</span>
                          </div>
                          <pre>{contextResult.text || "No synthesized summary returned for this query."}</pre>
                        </div>

                        {contextResult.notes && contextResult.notes.length > 0 && (
                          <div className="context-panel">
                            <h3>Knowledge State Notes</h3>
                            <ul>
                              {contextResult.notes.map((note, idx) => (
                                <li key={idx} className="muted">{note}</li>
                              ))}
                            </ul>
                          </div>
                        )}

                        <div className="context-panel">
                          <div className="context-panel-header">
                            <h3>Stored Knowledge Used ({(contextResult.memories || []).length})</h3>
                            <span className="muted">Click any source memory to inspect full details & history</span>
                          </div>
                          {(!contextResult.memories || contextResult.memories.length === 0) ? (
                            <p className="muted">No specific attributed memory cards matched this question.</p>
                          ) : (
                            <div className="context-sources-list">
                              {contextResult.memories.map((src, idx) => (
                                <button
                                  type="button"
                                  key={src.db_id ?? src.id ?? idx}
                                  className="context-source-card"
                                  onClick={() => handleMemoryClick(src)}
                                >
                                  <div>
                                    <strong>{src.title || `Memory #${src.db_id ?? src.id ?? idx + 1}`}</strong>
                                    <p className="muted">{truncate(src.text || src.content, 160)}</p>
                                    <p className="muted activity-meta">
                                      {src.agent_name || src.agent_id ? <>Agent: <AgentLogo agentId={src.agent_id} platform={src.agent_platform} />{src.agent_name || src.agent_id}</> : ""}
                                      {src.human_name ? ` · User: ${src.human_name}` : ""}
                                      {src.relevance_note ? ` · ${src.relevance_note}` : ""}
                                    </p>
                                  </div>
                                  <ChevronRight size={16} />
                                </button>
                              ))}
                            </div>
                          )}
                        </div>
                      </div>
                      <button
                        className="secondary"
                        onClick={() => { setContextResult(null); setContextQuestion(""); }}
                      >
                        <RefreshCw size={16} /> New Question
                      </button>
                    </div>
                  )}
                </section>

                <section className="invite-profiles-section" id="invite-profiles">
                  <div className="section-heading">
                    <div>
                      <h2><UserPlus size={20} /> Invite People to a Specific Project</h2>
                      <p>Select the exact project you want to share, then enter a teammate's email. Access is only granted to the selected project.</p>
                    </div>
                    {workspaces.length > 0 && (
                      <select
                        aria-label="Select project to share"
                        className="edit-type-select"
                        value={selectedInviteWorkspace ? selectedInviteWorkspace.workspace_id : ""}
                        onChange={(e) => {
                          setInviteWorkspaceId(e.target.value);
                          setProfileSearchError(null);
                          setInviteNotice(null);
                        }}
                      >
                        {workspaces.length > 1 && (
                          <option value="">-- Select which project to share --</option>
                        )}
                        {workspaces.map((ws) => (
                          <option key={ws.workspace_id} value={ws.workspace_id}>
                            Project: {ws.name} ({ws.user_role}{["owner", "admin"].includes(ws.user_role) ? "" : " - read only"})
                          </option>
                        ))}
                      </select>
                    )}
                  </div>

                  {selectedInviteWorkspace && !inviteTargetProject && (
                    <div className="error-banner inline">
                      <AlertCircle size={16} />
                      <span>
                        You are a "{selectedInviteWorkspace.user_role}" on "{selectedInviteWorkspace.name}". Switch to a project you own (or create a project in Projects) to invite teammates.
                      </span>
                    </div>
                  )}

                  {inviteNotice && (
                    <div className="success-banner inline">
                      <CheckCircle size={16} />
                      <span>{inviteNotice}</span>
                    </div>
                  )}

                  {profileSearchError && (
                    <div className="error-banner inline">
                      <AlertCircle size={16} />
                      <span>{profileSearchError}</span>
                    </div>
                  )}

                  <form
                    className="profile-search-form"
                    onSubmit={(e) => {
                      e.preventDefault();
                      handleInviteByEmail(profileSearchQuery);
                    }}
                  >
                    <label className="search profile-search-input">
                      <Search size={17} />
                      <input
                        type="text"
                        inputMode="email"
                        autoComplete="off"
                        placeholder="Type teammate's email (e.g., teammate@gmail.com)..."
                        value={profileSearchQuery}
                        onChange={(e) => {
                          setProfileSearchQuery(e.target.value);
                          setProfileSearchError(null);
                        }}
                        aria-label="Teammate email"
                        disabled={isInvitingByEmail}
                      />
                      {isSearchingProfiles && <Loader2 size={16} className="spin" />}
                    </label>
                    <select
                      aria-label="Access role"
                      className="edit-type-select"
                      value={inviteRole}
                      onChange={(e) => setInviteRole(e.target.value)}
                      disabled={isInvitingByEmail}
                    >
                      <option value="member">Member (Read & Add Memory)</option>
                      <option value="admin">Admin (Manage Access)</option>
                      <option value="viewer">Viewer (Read Only)</option>
                    </select>
                    <button
                      type="submit"
                      className="primary"
                      disabled={isInvitingByEmail || !profileSearchQuery.trim() || (manageableProjects.length > 0 && !inviteTargetProject) || (workspaces.length > 0 && manageableProjects.length === 0)}
                    >
                      {isInvitingByEmail ? (
                        <>
                          <Loader2 size={16} className="spin" /> Inviting...
                        </>
                      ) : (
                        <>
                          <UserPlus size={16} /> Invite
                        </>
                      )}
                    </button>
                  </form>

                  {hasSearchedProfiles && !isSearchingProfiles && (
                    <div className="profile-results-list">
                      {profileSearchResults.length === 0 ? (
                        <p className="empty-state">
                          No profile matching "{profileSearchQuery.trim()}" found on TeamBrain yet. They must sign in with Google at least once to exist on the site.
                        </p>
                      ) : (
                        profileSearchResults.map((profile) => (
                          <article key={profile.user_id} className="profile-result-card">
                            <div className="profile-result-info">
                              <strong>{profile.name}</strong>
                              <span className="muted">{profile.email}</span>
                            </div>
                            <div className="profile-result-actions">
                              {profile.already_member ? (
                                <span className="status-badge"><UserCheck size={13} /> Already has access</span>
                              ) : (
                                <button
                                  type="button"
                                  className="primary"
                                  disabled={isInvitingByEmail || (manageableProjects.length > 0 && !inviteTargetProject) || (workspaces.length > 0 && manageableProjects.length === 0)}
                                  onClick={() => handleInviteByEmail(profile.email)}
                                >
                                  <UserPlus size={14} /> Invite
                                </button>
                              )}
                            </div>
                          </article>
                        ))
                      )}
                    </div>
                  )}

                  {projectMembers.length > 0 && (() => {
                    const humanMembers = projectMembers.filter((m) => m.identity?.kind !== "agent");
                    const agentMembers = projectMembers.filter((m) => m.identity?.kind === "agent");
                    return (
                      <div className="project-access-grid">
                        <div className="project-access-panel">
                          <h3>People with Access{(inviteTargetProject || sharedProject) ? ` (${(inviteTargetProject || sharedProject).name})` : ""} ({humanMembers.length})</h3>
                          <ul className="access-list">
                            {humanMembers.map((m) => (
                              <li key={m.id} className="access-item">
                                <div>
                                  <strong>{m.identity?.name || m.identity?.email || m.identity?.user_id}</strong>
                                  {m.identity?.email && <span className="muted"> · {m.identity.email}</span>}
                                </div>
                                <div className="profile-result-actions">
                                  <span className="role-badge">{m.role}</span>
                                  {canInviteToSharedProject && m.role !== "owner" && (
                                    <button
                                      type="button"
                                      className="secondary"
                                      disabled={inviteBusyId === String(m.id)}
                                      onClick={() => handleRemoveProjectMember(m)}
                                    >
                                      Remove
                                    </button>
                                  )}
                                </div>
                              </li>
                            ))}
                          </ul>
                        </div>

                        <div className="project-access-panel">
                          <div className="context-panel-header">
                            <h3>AI Agents in Project ({agentMembers.length})</h3>
                            {sharedProject && (
                              <button
                                type="button"
                                className="secondary"
                                onClick={() => {
                                  setNewAgentKeyResult(null);
                                  setNewAgentForm({
                                    name: "",
                                    platform: "chatgpt",
                                    agentId: "",
                                    description: "",
                                    workspaceId: String(sharedProject.id),
                                  });
                                  setShowConnectAgent(true);
                                }}
                              >
                                <Plus size={13} /> Connect AI Agent
                              </button>
                            )}
                          </div>
                          {agentMembers.length === 0 ? (
                            <p className="muted">No AI agents linked to this project yet. Connect one or assign an existing agent in Agent Activity.</p>
                          ) : (
                            <ul className="access-list">
                              {agentMembers.map((m) => (
                                <li key={m.id} className="access-item">
                                  <div>
                                    <strong><AgentLogo platform={m.identity?.platform} agentId={m.identity?.agent_id} />{m.identity?.name || m.identity?.agent_id}</strong>
                                    {m.identity?.agent_id && <span className="muted"> · {m.identity.agent_id}</span>}
                                  </div>
                                  <div className="profile-result-actions">
                                    <span className="role-badge">{m.role}</span>
                                    {canInviteToSharedProject && (
                                      <button
                                        type="button"
                                        className="secondary"
                                        disabled={inviteBusyId === String(m.id)}
                                        onClick={() => handleRemoveProjectMember(m)}
                                      >
                                        Remove
                                      </button>
                                    )}
                                  </div>
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      </div>
                    );
                  })()}
                </section>
              </>
            )}

            {activeNav === "failed-fixes" && (
              <>
                <section className="failed-fixes-section" id="failed-fixes">
                  <div className="section-heading">
                    <div>
                      <h2>Failed Fixes</h2>
                      <p>Recorded failed debugging approaches (so agents do not repeat mistakes) plus failed Geniffy syncs awaiting retry.</p>
                    </div>
                    <div className="header-actions">
                      <button
                        type="button"
                        className="primary"
                        onClick={() => setShowRecordFailedFix((v) => !v)}
                        disabled={connectionStatus !== "connected"}
                      >
                        <Plus size={16} /> Record Failed Approach
                      </button>
                      <button className="secondary" onClick={() => { loadFailedFixes(); refreshMemories(); }} disabled={connectionStatus !== "connected"}>
                        <RefreshCw size={16} /> Refresh
                      </button>
                    </div>
                  </div>

                  {showRecordFailedFix && (
                    <form className="context-panel" onSubmit={handleRecordFailedFixSubmit} style={{ marginBottom: "18px" }}>
                      <h3>Record a Failed Approach</h3>
                      <div className="form-group">
                        <label>Problem Encountered <span className="required">*</span></label>
                        <input
                          type="text"
                          value={failedFixForm.problem}
                          onChange={(e) => setFailedFixForm({ ...failedFixForm, problem: e.target.value })}
                          placeholder="e.g., PostgreSQL connection failed on IPv6 localhost"
                          required
                          disabled={failedFixBusy}
                        />
                      </div>
                      <div className="form-group">
                        <label>Failed Approach <span className="required">*</span></label>
                        <input
                          type="text"
                          value={failedFixForm.failedApproach}
                          onChange={(e) => setFailedFixForm({ ...failedFixForm, failedApproach: e.target.value })}
                          placeholder="e.g., Switched psycopg pool timeout to 0"
                          required
                          disabled={failedFixBusy}
                        />
                      </div>
                      <div className="form-group">
                        <label>Why It Failed <span className="required">*</span></label>
                        <textarea
                          rows={2}
                          value={failedFixForm.whyFailed}
                          onChange={(e) => setFailedFixForm({ ...failedFixForm, whyFailed: e.target.value })}
                          placeholder="Root cause analysis..."
                          required
                          disabled={failedFixBusy}
                        />
                      </div>
                      <div className="form-group">
                        <label>Successful Alternative (optional)</label>
                        <input
                          type="text"
                          value={failedFixForm.successfulAlternative}
                          onChange={(e) => setFailedFixForm({ ...failedFixForm, successfulAlternative: e.target.value })}
                          placeholder="What actually solved the problem"
                          disabled={failedFixBusy}
                        />
                      </div>
                      <div className="form-group">
                        <label>Related Task / Project (optional)</label>
                        <input
                          type="text"
                          value={failedFixForm.taskRef}
                          onChange={(e) => setFailedFixForm({ ...failedFixForm, taskRef: e.target.value })}
                          placeholder="e.g., TASK-42 or auth-migration"
                          disabled={failedFixBusy}
                        />
                      </div>
                      {workspaces.length > 0 && (
                        <div className="form-group">
                          <label>Workspace (optional)</label>
                          <select
                            value={failedFixForm.workspaceId}
                            onChange={(e) => setFailedFixForm({ ...failedFixForm, workspaceId: e.target.value })}
                            disabled={failedFixBusy}
                          >
                            <option value="">General shared memory</option>
                            {workspaces.map((ws) => (
                              <option key={ws.workspace_id} value={String(ws.id)}>{ws.name}</option>
                            ))}
                          </select>
                        </div>
                      )}
                      <div className="modal-actions">
                        <button type="button" className="secondary" onClick={() => setShowRecordFailedFix(false)}>Cancel</button>
                        <button type="submit" className="primary" disabled={failedFixBusy}>
                          {failedFixBusy ? "Saving..." : "Save Failed Approach"}
                        </button>
                      </div>
                    </form>
                  )}

                  {(connectionStatus === "disconnected" || connectionStatus === "error") && (
                    <div className="empty-state disconnected-state">
                      <WifiOff size={32} />
                      <p>Backend unavailable. Failed fixes cannot be loaded.</p>
                    </div>
                  )}

                  {(() => {
                    const failedApproachMemories = memories.filter((m) =>
                      ["failed_approach", "bug_report", "unresolved_problem"].includes(
                        (m.metadata?.category || "").toLowerCase()
                      )
                    );
                    return (
                      <>
                        {failedApproachMemories.length > 0 && (
                          <div style={{ marginBottom: "22px" }}>
                            <h3>Recorded Failed Approaches ({failedApproachMemories.length})</h3>
                            <div className="memory-list">
                              {failedApproachMemories.map((memory, index) => (
                                <MemoryCard
                                  key={`fa-${memory.db_id ?? memory.id ?? index}`}
                                  memory={memory}
                                  onClick={handleMemoryClick}
                                  onRetry={handleRetrySync}
                                />
                              ))}
                            </div>
                          </div>
                        )}

                        <h3>Pending / Failed Provider Syncs ({failedMemories.length})</h3>
                        {connectionStatus === "connected" && failedMemories.length === 0 && failedApproachMemories.length === 0 && (
                          <div className="empty-state">
                            <CheckCircle size={32} />
                            <p>No failed fixes or sync failures recorded yet.</p>
                          </div>
                        )}

                        <div className="memory-list">
                          {failedMemories.map((memory, index) => (
                            <MemoryCard
                              key={memory.db_id ?? memory.source_id ?? memory.id ?? index}
                              memory={memory}
                              onClick={handleMemoryClick}
                              onRetry={handleRetrySync}
                            />
                          ))}
                        </div>
                      </>
                    );
                  })()}
                </section>
              </>
            )}

            {activeNav === "agent-activity" && (
              <>
                <section className="agent-activity-section" id="agent-activity">
                  <div className="section-heading">
                    <div>
                      <span className="tb-micro-label">CONTROL CENTRE</span>
                      <h2>Connected Agents &amp; Activity</h2>
                    </div>
                    <div className="header-actions">
                      <button
                        type="button"
                        className="primary"
                        onClick={() => {
                          setNewAgentKeyResult(null);
                          setNewAgentForm({
                            name: "",
                            platform: "chatgpt",
                            agentId: "",
                            description: "",
                            workspaceId: sharedProject ? String(sharedProject.id) : (workspaces[0] ? String(workspaces[0].id) : ""),
                          });
                          setShowConnectAgent(true);
                        }}
                        disabled={connectionStatus !== "connected"}
                      >
                        <Plus size={16} /> Connect AI Agent
                      </button>
                      <button className="secondary" onClick={() => { loadConnectedAgents(); refreshMemories(); }} disabled={connectionStatus !== "connected"}>
                        <RefreshCw size={16} /> Refresh
                      </button>
                    </div>
                  </div>

                  {(() => {
                    const renderAgentCard = (agent, keyPrefix = "ag", projectWorkspace = null) => {
                      const isOwner = Boolean(humanUser && agent.owner_human_user_id === humanUser.user_id);
                      const unattachedWorkspaces = workspaces.filter(
                        (ws) => !(agent.workspace_ids || []).includes(ws.id)
                      );
                      const levelLabel = mcpConnection(agent, projectWorkspace);
                      const level = levelLabel === "Connected and verified" ? "mcp_connected" : "launch_only";
                      const targetWs =
                        projectWorkspace ||
                        workspaces.find((ws) => (agent.workspace_ids || []).includes(ws.id)) ||
                        selectedWorkspace ||
                        null;
                      return (
                        <article
                          key={`${keyPrefix}-${agent.agent_id}`}
                          className="agent-connection-card"
                          style={{ "--agent-accent": getPlatformAccent(agent.platform) }}
                        >
                          <div className="agent-connection-header">
                            <div>
                              <strong><AgentLogo platform={agent.platform} size={21} />{agent.name}</strong>
                              <p className="muted activity-meta">
                                {agent.platform_info?.label || agent.platform} · {agent.agent_id}
                              </p>
                            </div>
                            <div className="agent-badge-stack">
                              <span className={`sync-badge ${integrationBadgeClass(level)}`}>
                                {levelLabel}
                              </span>
                              {agent.sync_error_count > 0 && (
                                <span className="muted activity-meta" style={{ color: "#fca5a5" }}>
                                  {agent.sync_error_count} sync failed
                                </span>
                              )}
                            </div>
                          </div>
                          {(agent.owner_name || agent.owner_email) && (
                            <p className="muted activity-meta">
                              Owner: {agent.owner_name || ""}{agent.owner_email ? ` (${agent.owner_email})` : ""}
                            </p>
                          )}
                          <div className="agent-stats-row">
                            <span>Contributed: <strong>{agent.memories_contributed ?? 0}</strong></span>
                            <span>Retrieved: <strong>{agent.memories_retrieved ?? 0}</strong></span>
                          </div>
                          <p className="muted activity-meta">
                            Last active: {formatTimestamp(agent.last_active_at) || "—"}
                            {agent.last_sync_at ? ` · Last sync: ${formatTimestamp(agent.last_sync_at)}` : ""}
                          </p>
                          <div className="agent-card-actions">
                            <button
                              type="button"
                              className="primary"
                              onClick={() => openAgentLauncher(agent, targetWs, "launch")}
                            >
                              <ExternalLink size={13} /> Open Project
                            </button>
                            <button
                              type="button"
                              className="secondary"
                              onClick={() => openAgentLauncher(agent, targetWs, "handoff")}
                            >
                              <Search size={13} /> Retrieve Context
                            </button>
                            <button
                              type="button"
                              className="secondary"
                              onClick={() => openAgentLauncher(agent, targetWs, "mcp")}
                            >
                              <Settings size={13} /> Manage Integration
                            </button>
                          </div>
                          {isOwner ? (
                            <>
                              <p className="muted activity-meta">
                                Key hashed after creation. Rotate to copy a new key.
                              </p>
                              <div className="profile-result-actions">
                                <button
                                  type="button"
                                  className="secondary"
                                  onClick={async () => {
                                    try {
                                      const res = await rotateMyAgentKey(agent.agent_id);
                                      setNewAgentKeyResult({ agent: res.agent, apiKey: res.api_key });
                                      setShowConnectAgent(true);
                                      loadConnectedAgents();
                                    } catch (err) {
                                      alert(err.message);
                                    }
                                  }}
                                >
                                  <KeyRound size={13} /> Rotate Key
                                </button>
                                {agent.has_api_key && (
                                  <button
                                    type="button"
                                    className="secondary"
                                    onClick={async () => {
                                      try {
                                        await revokeMyAgentKey(agent.agent_id);
                                        loadConnectedAgents();
                                      } catch (err) {
                                        alert(err.message);
                                      }
                                    }}
                                  >
                                    Revoke
                                  </button>
                                )}
                                {(() => {
                                  const attachedIds = agent.workspace_ids || [];
                                  const detachWsId = targetWs?.id && attachedIds.includes(targetWs.id)
                                    ? targetWs.id
                                    : attachedIds[0];
                                  return detachWsId ? (
                                    <button
                                      type="button"
                                      className="secondary"
                                      onClick={async () => {
                                        try {
                                          await detachMyAgentWorkspace(agent.agent_id, detachWsId);
                                          await loadConnectedAgents();
                                        } catch (err) {
                                          alert(err.message);
                                        }
                                      }}
                                    >
                                      Remove from Project
                                    </button>
                                  ) : null;
                                })()}
                                <button
                                  type="button"
                                  className="secondary"
                                  style={{ color: "#ef4444", borderColor: "rgba(239, 68, 68, 0.4)" }}
                                  onClick={() => {
                                    setRemoveAgentError("");
                                    setAgentToRemove(agent);
                                  }}
                                >
                                  <Trash2 size={13} /> Remove Agent
                                </button>
                              </div>
                              {unattachedWorkspaces.length > 0 && (
                                <div className="agent-attach-row">
                                  <select
                                    aria-label={`Assign ${agent.name} to project`}
                                    className="edit-type-select"
                                    defaultValue=""
                                    onChange={async (e) => {
                                      const wsId = e.target.value;
                                      if (!wsId) return;
                                      try {
                                        await attachMyAgentWorkspace(agent.agent_id, wsId);
                                        await loadConnectedAgents();
                                        if (sharedProject && Number(wsId) === sharedProject.id) {
                                          loadSharedProjectAccess(sharedProject);
                                        }
                                      } catch (err) {
                                        alert("Failed to attach agent to project: " + err.message);
                                      } finally {
                                        e.target.value = "";
                                      }
                                    }}
                                  >
                                    <option value="">+ Add to project...</option>
                                    {unattachedWorkspaces.map((ws) => (
                                      <option key={ws.workspace_id} value={String(ws.id)}>
                                        {ws.name}
                                      </option>
                                    ))}
                                  </select>
                                </div>
                              )}
                            </>
                          ) : (
                            <p className="muted activity-meta">
                              Key managed by {agent.owner_email || agent.owner_name || "agent owner"} — sign in with that account to rotate or assign key.
                            </p>
                          )}
                        </article>
                      );
                    };

                    const unassignedAgents = connectedAgents.filter(
                      (a) => !(a.workspace_ids && a.workspace_ids.length > 0)
                    );

                    return (
                      <>
                        {workspaces.map((ws) => {
                          const wsAgents = connectedAgents.filter((a) =>
                            (a.workspace_ids || []).includes(ws.id)
                          );
                          return (
                            <div key={ws.workspace_id} className="project-agents-group">
                              <div className="project-agents-group-header">
                                <div>
                                  <h3>Project: {ws.name} ({wsAgents.length} AI agent{wsAgents.length === 1 ? "" : "s"})</h3>
                                  <p className="muted activity-meta">Role: {ws.user_role} · Workspace ID: {ws.id}</p>
                                </div>
                                <button
                                  type="button"
                                  className="secondary"
                                  onClick={() => {
                                    setNewAgentKeyResult(null);
                                    setNewAgentForm({
                                      name: "",
                                      platform: "chatgpt",
                                      agentId: "",
                                      description: "",
                                      workspaceId: String(ws.id),
                                    });
                                    setShowConnectAgent(true);
                                  }}
                                >
                                  <Plus size={14} /> Add Agent to Project
                                </button>
                              </div>
                              {wsAgents.length === 0 ? (
                                <p className="muted">No AI agents attached to this project yet. Use "+ Add to project..." on an unassigned agent below or click "Add Agent to Project".</p>
                              ) : (
                                <>
                                  <ProjectConnectionGraph
                                    workspace={ws}
                                    agents={wsAgents}
                                    onSelectAgent={(agent) => openAgentLauncher(agent, ws, "launch")}
                                  />
                                  <div className="agents-grid" style={{ marginBottom: 0 }}>
                                    {wsAgents.map((a) => renderAgentCard(a, `ws-${ws.id}`, ws))}
                                  </div>
                                </>
                              )}
                            </div>
                          );
                        })}

                        {unassignedAgents.length > 0 && (
                          <div className="project-agents-group">
                            <div className="project-agents-group-header">
                              <div>
                                <h3>Unassigned Agents ({unassignedAgents.length})</h3>
                                <p className="muted activity-meta">Not linked to a specific project yet — select a project in the dropdown on your agent card to move it under a project.</p>
                              </div>
                            </div>
                            <div className="agents-grid" style={{ marginBottom: 0 }}>
                              {unassignedAgents.map((a) => renderAgentCard(a, "unassigned"))}
                            </div>
                          </div>
                        )}
                      </>
                    );
                  })()}

                  {(() => {
                    const uniqueAgentOpts = Array.from(
                      new Set(memories.map((m) => m.agent_id).filter(Boolean))
                    );
                    const uniqueUserOpts = Array.from(
                      new Set(memories.map((m) => m.human_name || m.human_user_id).filter(Boolean))
                    );
                    const filteredMemories = memories.filter((m) => {
                      if (activityAgentFilter && m.agent_id !== activityAgentFilter) return false;
                      if (activityUserFilter && (m.human_name || m.human_user_id) !== activityUserFilter) return false;
                      return true;
                    });
                    return (
                      <>
                        <div className="activity-filters">
                          {activityAgentFilter && <AgentLogo agentId={activityAgentFilter} />}
                          <select
                            aria-label="Filter by agent"
                            className="edit-type-select"
                            value={activityAgentFilter}
                            onChange={(e) => setActivityAgentFilter(e.target.value)}
                          >
                            <option value="">All agents</option>
                            {uniqueAgentOpts.map((aid) => (
                              <option key={aid} value={aid}>{aid}</option>
                            ))}
                          </select>
                          <select
                            aria-label="Filter by user"
                            className="edit-type-select"
                            value={activityUserFilter}
                            onChange={(e) => setActivityUserFilter(e.target.value)}
                          >
                            <option value="">All users</option>
                            {uniqueUserOpts.map((u) => (
                              <option key={u} value={u}>{u}</option>
                            ))}
                          </select>
                        </div>

                        {filteredMemories.length === 0 && connectionStatus === "connected" && (
                          <div className="empty-state">
                            <Activity size={32} />
                            <p>No matching activity found.</p>
                          </div>
                        )}

                        {(connectionStatus === "disconnected" || connectionStatus === "error") && (
                          <div className="empty-state disconnected-state">
                            <WifiOff size={32} />
                            <p>Backend unavailable. Agent activity cannot be loaded.</p>
                          </div>
                        )}

                        <div className="activity-list">
                          {filteredMemories.slice(0, 20).map((memory, index) => {
                            const title = memory.title || memory.name || "Untitled Memory";
                            const agentId = memory.labels?.agent_id || memory.agent_id || memory.metadata?.agent_id;
                            const agentName = memory.labels?.agent_name || memory.agent_name || memory.metadata?.agent_name;
                            const createdAt = formatTimestamp(memory.created_at || memory.createdAt || memory.timestamp);
                            return (
                              <article
                                key={memory.db_id ?? memory.source_id ?? memory.id ?? index}
                                className="activity-item"
                                onClick={() => handleMemoryClick(memory)}
                                tabIndex={0}
                                role="button"
                                aria-label={`View memory: ${title}`}
                                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); handleMemoryClick(memory); } }}
                              >
                                <div className="activity-icon">{agentName || agentId ? <AgentLogo platform={memory.agent_platform} agentId={agentId} size={20} /> : <User size={16} />}</div>
                                <div className="activity-main">
                                  <p className="activity-title">{truncate(title, 80)}</p>
                                  <p className="muted activity-meta">
                                    {(agentName || agentId) ? `${agentName || agentId}` : "Human / Unattributed"}
                                    {memory.agent_platform ? ` (${memory.agent_platform})` : ""}
                                    {memory.human_name ? ` · by ${memory.human_name}` : ""}
                                    {createdAt ? ` · ${createdAt}` : ""}
                                    {memory.sync_status === "failed" ? " · Sync failed" : memory.sync_status === "pending" ? " · Pending sync" : " · Synced"}
                                  </p>
                                </div>
                                <ChevronRight size={16} className="card-chevron" aria-hidden="true" />
                              </article>
                            );
                          })}
                        </div>
                      </>
                    );
                  })()}
                </section>
              </>
            )}

            {activeNav === "tasks" && (
              <section className="agent-activity-section" id="tasks">
                <div className="section-heading">
                  <div>
                    <h2>Tasks & Project Context</h2>
                    <p>Track development tasks, update progress, associate memories, and review automated agent capture outcomes.</p>
                  </div>
                  <button className="secondary" onClick={loadTasks} disabled={connectionStatus !== "connected"}>
                    <RefreshCw size={16} /> Refresh
                  </button>
                </div>

                {workspaces.length > 0 && (
                  <form
                    className="context-panel"
                    style={{ marginBottom: "18px" }}
                    onSubmit={async (e) => {
                      e.preventDefault();
                      const wsStr = quickTaskForm.workspaceId || workspaces[0]?.workspace_id;
                      if (!wsStr || !quickTaskForm.title.trim()) return;
                      setQuickTaskBusy(true);
                      try {
                        await createWorkspaceTask(wsStr, quickTaskForm.title.trim(), quickTaskForm.description.trim(), quickTaskForm.priority);
                        const ws = workspaces.find((w) => w.workspace_id === wsStr);
                        setQuickTaskForm({ workspaceId: wsStr, title: "", description: "", priority: "medium" });
                        if (ws) {
                          setSelectedWorkspace(ws);
                          setActiveNav("workspace-tasks");
                          await loadWorkspaceTasks(ws.workspace_id);
                        }
                      } catch (err) {
                        alert("Failed to create task: " + err.message);
                      } finally {
                        setQuickTaskBusy(false);
                      }
                    }}
                  >
                    <h3>Create Collaborative Workspace Task</h3>
                    <div className="activity-filters">
                      <select
                        aria-label="Target workspace"
                        className="edit-type-select"
                        value={quickTaskForm.workspaceId || workspaces[0]?.workspace_id || ""}
                        onChange={(e) => setQuickTaskForm({ ...quickTaskForm, workspaceId: e.target.value })}
                        disabled={quickTaskBusy}
                      >
                        {workspaces.map((ws) => (
                          <option key={ws.workspace_id} value={ws.workspace_id}>{ws.name}</option>
                        ))}
                      </select>
                      <select
                        aria-label="Priority"
                        className="edit-type-select"
                        value={quickTaskForm.priority}
                        onChange={(e) => setQuickTaskForm({ ...quickTaskForm, priority: e.target.value })}
                        disabled={quickTaskBusy}
                      >
                        <option value="low">Low priority</option>
                        <option value="medium">Medium priority</option>
                        <option value="high">High priority</option>
                        <option value="urgent">Urgent</option>
                      </select>
                    </div>
                    <div className="form-group">
                      <input
                        type="text"
                        placeholder="Task title (e.g., Implement token rotation)..."
                        value={quickTaskForm.title}
                        onChange={(e) => setQuickTaskForm({ ...quickTaskForm, title: e.target.value })}
                        required
                        disabled={quickTaskBusy}
                      />
                    </div>
                    <div className="form-group">
                      <input
                        type="text"
                        placeholder="Short description / acceptance notes (optional)..."
                        value={quickTaskForm.description}
                        onChange={(e) => setQuickTaskForm({ ...quickTaskForm, description: e.target.value })}
                        disabled={quickTaskBusy}
                      />
                    </div>
                    <button type="submit" className="primary" disabled={quickTaskBusy || !quickTaskForm.title.trim()}>
                      <Plus size={16} /> {quickTaskBusy ? "Creating..." : "Create Task & Open Workspace"}
                    </button>
                  </form>
                )}

                {tasks.length === 0 && connectionStatus === "connected" && (
                  <div className="empty-state">
                    <FileText size={32} />
                    <p>No agent lifecycle tasks recorded yet. Tasks started by connected agents via MCP/SDK appear here.</p>
                  </div>
                )}
                {(connectionStatus === "disconnected" || connectionStatus === "error") && (
                  <div className="empty-state disconnected-state">
                    <WifiOff size={32} />
                    <p>Backend unavailable. Tasks cannot be loaded.</p>
                  </div>
                )}
                <div className="activity-list">
                  {tasks.map((task) => (
                    <article
                      key={task.task_ref}
                      className="activity-item"
                      onClick={async () => { try { setSelectedTask(await getTask(task.task_ref)); } catch { setSelectedTask(task); } }}
                      tabIndex={0}
                      role="button"
                      aria-label={`View task: ${task.title}`}
                    >
                      <div className="activity-icon"><FileText size={16} /></div>
                      <div className="activity-main">
                        <p className="activity-title">{truncate(task.title, 80)}</p>
                        <p className="muted activity-meta">
                          <AgentLogo agentId={task.agent_id} platform={task.agent_platform} />{task.agent_id} · {task.status}
                          {task.project ? ` · ${task.project}` : ""}
                          {formatTimestamp(task.started_at) ? ` · started ${formatTimestamp(task.started_at)}` : ""}
                          {task.completed_at ? ` · finished ${formatTimestamp(task.completed_at)}` : ""}
                        </p>
                        <p className="muted activity-meta">
                          Captured {task.captured_count} · Duplicates {task.duplicate_count} · Failed {task.failed_count} · Skipped {task.skipped_count} · Checkpoints {task.checkpoint_count}
                          {!task.capture_enabled ? " · Capture disabled" : ""}
                        </p>
                      </div>
                      <ChevronRight size={16} className="card-chevron" aria-hidden="true" />
                    </article>
                  ))}
                </div>
              </section>
            )}

            {selectedTask && (
              <div className="modal-overlay" onClick={() => setSelectedTask(null)}>
                <div className="modal" onClick={(e) => e.stopPropagation()}>
                  <div className="modal-header">
                    <h2>{selectedTask.title}</h2>
                    <button className="modal-close" onClick={() => setSelectedTask(null)} aria-label="Close task detail">
                      <X size={20} />
                    </button>
                  </div>
                  <p className="muted"><AgentLogo agentId={selectedTask.agent_id} platform={selectedTask.agent_platform} />{selectedTask.agent_id} · {selectedTask.status} · {selectedTask.task_ref}</p>
                  {selectedTask.description && <p>{selectedTask.description}</p>}
                  <p className="muted">
                    Started {formatTimestamp(selectedTask.started_at) || "—"}
                    {selectedTask.completed_at ? ` · Finished ${formatTimestamp(selectedTask.completed_at)}` : ""}
                    {" · "}Captured {selectedTask.captured_count} · Duplicates {selectedTask.duplicate_count} · Failed {selectedTask.failed_count} · Skipped {selectedTask.skipped_count}
                  </p>
                  <h3>Capture outcomes</h3>
                  {(selectedTask.capture_results || []).length === 0 ? (
                    <p className="muted">No findings captured for this task.</p>
                  ) : (
                    <ul>
                      {(selectedTask.capture_results || []).map((r, i) => (
                        <li key={i}>
                          <strong>{r.status}</strong>
                          {r.category ? ` · ${r.category}` : ""}
                          {r.reason && r.reason !== r.status ? ` · ${r.reason}` : ""}
                          {r.existing_agent_id ? <> · existing memory by <AgentLogo agentId={r.existing_agent_id} />{r.existing_agent_name || r.existing_agent_id}</> : ""}
                          {r.sync_status ? ` · sync: ${r.sync_status}` : ""}
                        </li>
                      ))}
                    </ul>
                  )}
                  <p className="muted">Raw reports are never stored on the task record; only these sanitized outcomes are retained.</p>
                </div>
              </div>
            )}

            {/* Workspace views */}
            {selectedWorkspace && activeNav.startsWith("workspace-") && (
              <section className="workspace-section" id="workspace">
                <div className="workspace-header">
                  <div>
                    <h2>{selectedWorkspace.name}</h2>
                    <p className="muted">{selectedWorkspace.description || "No description"}</p>
                  </div>
                  <div className="workspace-actions">
                    <button className="secondary" onClick={() => setActiveNav("workspaces")}>
                      <Users size={16} /> All Projects
                    </button>
                    <button className="secondary" onClick={() => handleWorkspaceSelect(selectedWorkspace)}>
                      <RefreshCw size={16} /> Refresh
                    </button>
                  </div>
                </div>

                <div className="workspace-subnav">
                  <button className={`subnav ${activeNav === "workspace-overview" ? "active" : ""}`} onClick={() => handleNav("workspace-overview")}>Overview</button>
                  <button className={`subnav ${activeNav === "workspace-members" ? "active" : ""}`} onClick={() => handleNav("workspace-members")}>Members</button>
                  <button className={`subnav ${activeNav === "workspace-tasks" ? "active" : ""}`} onClick={() => handleNav("workspace-tasks")}>Tasks</button>
                  <button className={`subnav ${activeNav === "workspace-discussions" ? "active" : ""}`} onClick={() => handleNav("workspace-discussions")}>Discussions</button>
                  <button className={`subnav ${activeNav === "workspace-knowledge" ? "active" : ""}`} onClick={() => handleNav("workspace-knowledge")}>Knowledge</button>
                  <button className={`subnav ${activeNav === "workspace-reviews" ? "active" : ""}`} onClick={() => handleNav("workspace-reviews")}>Reviews</button>
                  <button className={`subnav ${activeNav === "workspace-notifications" ? "active" : ""}`} onClick={() => handleNav("workspace-notifications")}>Notifications</button>
                </div>

                <div className="workspace-content">
                  {renderWorkspaceContent()}
                </div>
              </section>
            )}

            {/* Integrations capability matrix */}
            {activeNav === "integrations" && (
              <section className="workspaces-section" id="integrations">
                <div className="section-header">
                  <div>
                    <h2>MCP &amp; Platform Integrations</h2>
                    <p className="muted">
                      Connect compatible clients to TeamBrain&apos;s MCP server using OAuth 2.1 + PKCE or scoped Agent API Keys.
                    </p>
                  </div>
                  <button
                    type="button"
                    className="primary"
                    onClick={() => {
                      setNewAgentKeyResult(null);
                      setShowConnectAgent(true);
                    }}
                  >
                    <Plus size={15} /> Connect AI Agent
                  </button>
                </div>
                <div className="tb-table-wrap">
                  <table className="tb-table">
                    <thead>
                      <tr>
                        <th>Platform</th>
                        <th>Status</th>
                        <th>Connection Method</th>
                        <th>Auto-inject chat?</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td><strong><AgentLogo platform="ChatGPT" size={19} />ChatGPT</strong></td>
                        <td><span className="sync-badge integration-mcp">MCP Supported</span></td>
                        <td className="mono">OAuth 2.1 + PKCE · /api/mcp</td>
                        <td>No — MCP tools or context handoff</td>
                      </tr>
                      <tr>
                        <td><strong><AgentLogo platform="Claude" size={19} />Claude</strong></td>
                        <td><span className="sync-badge integration-mcp">MCP Supported</span></td>
                        <td className="mono">OAuth 2.1 + PKCE or Stdio</td>
                        <td>No — MCP tools or context handoff</td>
                      </tr>
                      <tr>
                        <td><strong><AgentLogo platform="Antigravity" size={19} />Antigravity</strong></td>
                        <td><span className="sync-badge integration-mcp">MCP Supported</span></td>
                        <td className="mono">python -m app.mcp_server</td>
                        <td>No — MCP tools or context handoff</td>
                      </tr>
                      <tr>
                        <td><strong><AgentLogo platform="Cursor" size={19} />Cursor</strong></td>
                        <td><span className="sync-badge integration-mcp">MCP Supported</span></td>
                        <td className="mono">python -m app.mcp_server</td>
                        <td>No — MCP tools or context handoff</td>
                      </tr>
                      <tr>
                        <td><strong><AgentLogo platform="Custom Agents" size={19} />Custom Agents</strong></td>
                        <td><span className="sync-badge integration-connected">Supported</span></td>
                        <td className="mono">/api/agent/* · sdk/teambrain_client.py</td>
                        <td>API / SDK driven</td>
                      </tr>
                      <tr>
                        <td><strong><AgentLogo platform="Gemini" size={19} />Gemini</strong></td>
                        <td><span className="sync-badge integration-launch">Planned / Custom API</span></td>
                        <td className="mono">HTTP REST / Python SDK</td>
                        <td>No</td>
                      </tr>
                      <tr>
                        <td><strong><AgentLogo platform="DeepSeek" size={19} />DeepSeek</strong></td>
                        <td><span className="sync-badge integration-launch">Planned / Custom API</span></td>
                        <td className="mono">HTTP REST / Python SDK</td>
                        <td>No</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </section>
            )}

            {/* Workspace Settings */}
            {activeNav === "workspace-settings" && (() => {
              const targetWs = selectedWorkspace || workspaces[0] || null;
              const canEdit = targetWs && ["owner", "admin"].includes(targetWs.user_role);
              return (
                <section className="workspaces-section" id="workspace-settings">
                  <div className="section-header">
                    <div>
                      <h2>Workspace Settings</h2>
                      <p className="muted">
                        {targetWs
                          ? `Managing "${targetWs.name}" (Workspace ID: ${targetWs.id})`
                          : "Select or create a project to manage its settings."}
                      </p>
                    </div>
                  </div>
                  {!targetWs ? (
                    <div className="empty-state">
                      <p>No projects available yet. Create one in Projects first.</p>
                    </div>
                  ) : (
                    <form
                      className="context-panel"
                      style={{ maxWidth: "620px" }}
                      onSubmit={async (e) => {
                        e.preventDefault();
                        setSettingsBusy(true);
                        setSettingsMsg(null);
                        try {
                          const updated = await updateWorkspace(targetWs.workspace_id, {
                            name: settingsDraft.name.trim(),
                            description: settingsDraft.description.trim(),
                            status: settingsDraft.status,
                          });
                          setWorkspaces((prev) =>
                            prev.map((ws) => (ws.workspace_id === targetWs.workspace_id ? { ...ws, ...updated } : ws))
                          );
                          if (selectedWorkspace?.workspace_id === targetWs.workspace_id) {
                            setSelectedWorkspace((prev) => ({ ...prev, ...updated }));
                          }
                          setSettingsMsg("Workspace settings saved.");
                        } catch (err) {
                          setSettingsMsg(`Error: ${err.message}`);
                        } finally {
                          setSettingsBusy(false);
                        }
                      }}
                    >
                      <div className="form-group">
                        <label htmlFor="settings-name">Project Name</label>
                        <input
                          id="settings-name"
                          type="text"
                          value={settingsDraft.name}
                          onChange={(e) => setSettingsDraft({ ...settingsDraft, name: e.target.value })}
                          disabled={!canEdit || settingsBusy}
                          required
                        />
                      </div>
                      <div className="form-group">
                        <label htmlFor="settings-desc">Description</label>
                        <textarea
                          id="settings-desc"
                          rows={3}
                          value={settingsDraft.description}
                          onChange={(e) => setSettingsDraft({ ...settingsDraft, description: e.target.value })}
                          disabled={!canEdit || settingsBusy}
                        />
                      </div>
                      <div className="form-group">
                        <label htmlFor="settings-status">Status</label>
                        <select
                          id="settings-status"
                          value={settingsDraft.status}
                          onChange={(e) => setSettingsDraft({ ...settingsDraft, status: e.target.value })}
                          disabled={!canEdit || settingsBusy}
                        >
                          <option value="active">active</option>
                          <option value="archived">archived</option>
                        </select>
                      </div>
                      {settingsMsg && (
                        <p className="muted" style={{ marginBottom: "10px" }}>{settingsMsg}</p>
                      )}
                      {canEdit ? (
                        <button type="submit" className="primary" disabled={settingsBusy || !settingsDraft.name.trim()}>
                          <Save size={15} /> {settingsBusy ? "Saving..." : "Save Changes"}
                        </button>
                      ) : (
                        <p className="muted">Only workspace owners or admins can update project settings.</p>
                      )}
                    </form>
                  )}
                </section>
              );
            })()}

            {/* Projects List (single place to create projects) */}
            {activeNav === "workspaces" && (
              <section className="workspaces-section" id="workspaces">
                <div className="section-header">
                  <div>
                    <h2>My Projects ({workspaces.length})</h2>
                    <p className="muted">Create a project here, then invite teammates and attach your AI agents to it.</p>
                  </div>
                  <button className="primary" onClick={() => { setProjectCreatedBanner(null); setShowWorkspaceCreate(true); }}>
                    <Plus size={18} /> Create Project
                  </button>
                </div>

                {projectCreatedBanner && (
                  <div className="success-banner inline" style={{ marginBottom: "16px" }}>
                    <CheckCircle size={16} />
                    <span>{projectCreatedBanner}</span>
                  </div>
                )}

                <div className="workspaces-grid">
                  {workspaces.map((ws) => (
                    <article key={ws.workspace_id} className="workspace-card" onClick={() => handleWorkspaceSelect(ws)}>
                      <div className="workspace-card-header">
                        <h3>{ws.name}</h3>
                        <span className="workspace-status">ID: {ws.id} · {ws.status}</span>
                      </div>
                      <p className="workspace-desc">{ws.description || "Shared AI project"}</p>
                      <div className="workspace-meta">
                        <span>Your role: {ws.user_role}</span>
                      </div>
                      <button className="secondary workspace-enter" onClick={(e) => { e.stopPropagation(); handleWorkspaceSelect(ws); }}>
                        Open Project
                      </button>
                    </article>
                  ))}
                  {workspaces.length === 0 && (
                    <div className="empty-state">
                      <p>No projects yet. Click "Create Project" above to create your first project.</p>
                    </div>
                  )}
                </div>
              </section>
            )}

            {showConnectAgent && (activeNav !== "agent-activity" || newAgentKeyResult) && (
              <div className="modal-overlay" onClick={() => setShowConnectAgent(false)}>
                <div className="modal" onClick={(e) => e.stopPropagation()}>
                  <div className="modal-header">
                    <h2>Connect AI Agent</h2>
                    <button className="modal-close" onClick={() => setShowConnectAgent(false)} aria-label="Close connect agent modal">
                      <X size={20} />
                    </button>
                  </div>
                  {newAgentKeyResult ? (
                    <div>
                      <div className="success-banner inline">
                        <CheckCircle size={16} />
                        <span>Agent <strong><AgentLogo platform={newAgentKeyResult.agent.platform} />{newAgentKeyResult.agent.agent_id}</strong> ({newAgentKeyResult.agent.platform}) connected!</span>
                      </div>
                      <p className="muted">Copy this API key now — it is shown once for your agent or MCP client configuration:</p>
                      {newAgentKeyResult.apiKey ? (
                        <>
                          <pre className="metadata-json">{newAgentKeyResult.apiKey}</pre>
                          <div className="profile-result-actions" style={{ marginBottom: "0.75rem" }}>
                            <button
                              type="button"
                              className="secondary"
                              onClick={async () => {
                                setAgentKeyCopyError("");
                                try {
                                  await navigator.clipboard.writeText(newAgentKeyResult.apiKey);
                                  setAgentKeyCopied(true);
                                  setTimeout(() => setAgentKeyCopied(false), 2000);
                                } catch {
                                  setAgentKeyCopyError("Failed to copy to clipboard. Please copy manually.");
                                }
                              }}
                            >
                              {agentKeyCopied ? <Check size={14} /> : <Copy size={14} />}
                              {agentKeyCopied ? "Copied" : "Copy API Key"}
                            </button>
                          </div>
                          {agentKeyCopyError && <div className="error-banner inline">{agentKeyCopyError}</div>}
                        </>
                      ) : (
                        <p className="muted">For security, this key is shown only once. Rotate your key to generate and copy a new one.</p>
                      )}
                      <p className="muted">MCP endpoint: <code>POST /api/mcp</code> with <code>Authorization: Bearer &lt;API_KEY&gt;</code></p>
                      <div className="modal-actions">
                        <button type="button" className="primary" onClick={() => setShowConnectAgent(false)}>Done</button>
                      </div>
                    </div>
                  ) : (
                    <form onSubmit={handleConnectAgentSubmit}>
                      <div className="form-group">
                        <label><AgentLogo platform={newAgentForm.platform} />Platform</label>
                        <select
                          value={newAgentForm.platform}
                          onChange={(e) => setNewAgentForm({ ...newAgentForm, platform: e.target.value })}
                          disabled={agentConnectBusy}
                        >
                          <option value="chatgpt">ChatGPT</option>
                          <option value="claude">Claude</option>
                          <option value="antigravity">Antigravity</option>
                          <option value="cursor">Cursor</option>
                          <option value="custom">Custom AI Agent</option>
                        </select>
                      </div>
                      <div className="form-group">
                        <label>Display Name <span className="required">*</span></label>
                        <input
                          type="text"
                          value={newAgentForm.name}
                          onChange={(e) => setNewAgentForm({ ...newAgentForm, name: e.target.value })}
                          placeholder="e.g., My Claude Architect"
                          required
                          disabled={agentConnectBusy}
                        />
                      </div>
                      <div className="form-group">
                        <label>Agent ID (optional slug)</label>
                        <input
                          type="text"
                          value={newAgentForm.agentId}
                          onChange={(e) => setNewAgentForm({ ...newAgentForm, agentId: e.target.value })}
                          placeholder="Auto-generated if left blank"
                          pattern="^[a-zA-Z0-9_-]*$"
                          disabled={agentConnectBusy}
                        />
                      </div>
                      {workspaces.length > 0 && (
                        <div className="form-group">
                          <label>Grant Access to Project</label>
                          <select
                            value={newAgentForm.workspaceId}
                            onChange={(e) => setNewAgentForm({ ...newAgentForm, workspaceId: e.target.value })}
                            disabled={agentConnectBusy}
                          >
                            <option value="">General shared memory only</option>
                            {workspaces.map((ws) => (
                              <option key={ws.workspace_id} value={String(ws.id)}>{ws.name}</option>
                            ))}
                          </select>
                        </div>
                      )}
                      <div className="modal-actions">
                        <button type="button" className="secondary" onClick={() => setShowConnectAgent(false)}>Cancel</button>
                        <button type="submit" className="primary" disabled={agentConnectBusy || !newAgentForm.name.trim()}>
                          {agentConnectBusy ? "Connecting..." : "Connect & Issue API Key"}
                        </button>
                      </div>
                    </form>
                  )}
                </div>
              </div>
            )}

            {showModal && (
              <div className="modal-overlay" onClick={() => setShowModal(false)}>
                <div className="modal" onClick={(e) => e.stopPropagation()}>
                  <div className="modal-header">
                    <h2>Add Memory</h2>
                    <button className="modal-close" onClick={() => setShowModal(false)} aria-label="Close modal">
                      <X size={20} />
                    </button>
                  </div>
                  <form onSubmit={handleCreateMemory}>
                    <div className="form-group">
                      <label htmlFor="memory-title">Title (optional)</label>
                      <input
                        id="memory-title"
                        type="text"
                        value={formTitle}
                        onChange={(e) => setFormTitle(e.target.value)}
                        placeholder="Brief title for this memory"
                        maxLength={200}
                        disabled={isCreating}
                      />
                    </div>
                    {workspaces.length > 0 && (
                      <div className="form-group">
                        <label htmlFor="memory-project">Project</label>
                        <select
                          id="memory-project"
                          value={formWorkspaceId}
                          onChange={(e) => setFormWorkspaceId(e.target.value)}
                          disabled={isCreating}
                        >
                          <option value="">General shared memory</option>
                          {workspaces.map((ws) => (
                            <option key={ws.workspace_id} value={String(ws.id)}>
                              {ws.name}
                            </option>
                          ))}
                        </select>
                      </div>
                    )}
                    <div className="form-group">
                      <label htmlFor="memory-category">Category (optional)</label>
                      <select
                        id="memory-category"
                        value={formCategory}
                        onChange={(e) => setFormCategory(e.target.value)}
                        disabled={isCreating}
                      >
                        <option value="">General Knowledge</option>
                        <option value="architecture">Architecture</option>
                        <option value="decision">Technical Decision</option>
                        <option value="implementation">Implementation Detail</option>
                        <option value="bug_resolution">Bug Fix</option>
                        <option value="failed_approach">Failed Approach</option>
                        <option value="lesson_learned">Lesson Learned</option>
                        <option value="convention">Convention / Preference</option>
                      </select>
                    </div>
                    <div className="form-group">
                      <label htmlFor="memory-visibility">Visibility</label>
                      <select
                        id="memory-visibility"
                        value={formVisibility}
                        onChange={(e) => setFormVisibility(e.target.value)}
                        disabled={isCreating}
                      >
                        <option value="shared">Shared (Accessible to authorized team members & agents)</option>
                        <option value="private">Private (Visible only to me)</option>
                      </select>
                    </div>
                    <div className="form-group">
                      <label htmlFor="memory-text">Memory Content <span className="required">*</span></label>
                      <textarea
                        id="memory-text"
                        value={formText}
                        onChange={(e) => setFormText(e.target.value)}
                        placeholder="Describe the decision, learning, or context to remember..."
                        rows={6}
                        required
                        disabled={isCreating}
                      />
                    </div>
                    {createError && (
                      <div className="error-banner inline">
                        <AlertCircle size={16} />
                        <span>{createError}</span>
                      </div>
                    )}
                    <div className="modal-actions">
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => setShowModal(false)}
                        disabled={isCreating}
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        className="primary"
                        disabled={isCreating || !formText.trim()}
                      >
                        {isCreating ? (
                          <>
                            <Loader2 size={18} className="spin" />
                            Saving...
                          </>
                        ) : (
                          <>
                            <CheckCircle size={18} />
                            Save Memory
                          </>
                        )}
                      </button>
                    </div>
                  </form>
                </div>
              </div>
            )}

            {showWorkspaceCreate && (
              <div className="modal-overlay" onClick={() => setShowWorkspaceCreate(false)}>
                <div className="modal" onClick={(e) => e.stopPropagation()}>
                  <div className="modal-header">
                    <h2>Create Project</h2>
                    <button className="modal-close" onClick={() => setShowWorkspaceCreate(false)} aria-label="Close modal">
                      <X size={20} />
                    </button>
                  </div>
                  <form onSubmit={async (e) => {
                    e.preventDefault();
                    setWorkspaceBusy(true);
                    try {
                      const ws = await createWorkspace(newWorkspace.name, newWorkspace.description);
                      setWorkspaces((prev) => [...prev, ws]);
                      setInviteWorkspaceId(ws.workspace_id);
                      setShowWorkspaceCreate(false);
                      setNewWorkspace({ name: "", description: "" });
                      setProjectCreatedBanner(`Project "${ws.name}" created successfully! (Project ID: ${ws.id})`);
                      setActiveNav("workspaces");
                    } catch (err) {
                      alert("Failed to create project: " + err.message);
                    } finally {
                      setWorkspaceBusy(false);
                    }
                  }}>
                    <div className="form-group">
                      <label htmlFor="workspace-name">Project Name <span className="required">*</span></label>
                      <input
                        id="workspace-name"
                        type="text"
                        value={newWorkspace.name}
                        onChange={(e) => setNewWorkspace({ ...newWorkspace, name: e.target.value })}
                        placeholder="e.g., E-Commerce Checkout"
                        maxLength={200}
                        required
                        disabled={workspaceBusy}
                      />
                    </div>
                    <div className="form-group">
                      <label htmlFor="workspace-description">Description (optional)</label>
                      <textarea
                        id="workspace-description"
                        value={newWorkspace.description}
                        onChange={(e) => setNewWorkspace({ ...newWorkspace, description: e.target.value })}
                        placeholder="What is this project about?"
                        rows={3}
                        maxLength={5000}
                        disabled={workspaceBusy}
                      />
                    </div>
                    <div className="modal-actions">
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => setShowWorkspaceCreate(false)}
                        disabled={workspaceBusy}
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        className="primary"
                        disabled={workspaceBusy || !newWorkspace.name.trim()}
                      >
                        {workspaceBusy ? (
                          <>
                            <Loader2 size={18} className="spin" />
                            Creating...
                          </>
                        ) : (
                          <>
                            <Plus size={18} />
                            Create Project
                          </>
                        )}
                      </button>
                    </div>
                  </form>
                </div>
              </div>
            )}

          </div>

          {showConnectAgent && activeNav === "agent-activity" && !newAgentKeyResult && (
            <ConnectWizard agents={connectedAgents} user={humanUser} projects={workspaces}
              initial={newAgentForm.workspaceId} reload={loadConnectedAgents}
              close={() => { setShowConnectAgent(false); loadConnectedAgents(); }} />
          )}

          {selectedMemory && (
            <MemoryDetailModal memory={selectedMemory} onClose={handleCloseDetail} onChanged={refreshMemories} />
          )}

          {launcherState && (
            <ProjectAiLauncherModal
              agent={launcherState.agent}
              workspaces={workspaces}
              initialWorkspace={launcherState.workspace}
              initialTab={launcherState.tab}
              onClose={() => { setLauncherState(null); loadConnectedAgents(); }}
              onLaunched={() => {
                loadConnectedAgents();
                if (selectedWorkspace) {
                  loadWorkspaceActivity(selectedWorkspace.workspace_id);
                }
              }}
              onRemoveAgent={(agent) => {
                setLauncherState(null);
                setRemoveAgentError("");
                setAgentToRemove(agent);
              }}
            />
          )}
          {agentToRemove && (
            <div className="modal-overlay" onClick={() => !removeAgentBusy && setAgentToRemove(null)}>
              <div className="modal-content" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 480 }}>
                <div className="modal-header">
                  <h2 style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                    <Trash2 size={18} style={{ color: "#ef4444" }} /> Remove Agent
                  </h2>
                  <button
                    className="modal-close"
                    onClick={() => !removeAgentBusy && setAgentToRemove(null)}
                    aria-label="Close remove agent modal"
                  >
                    <X size={20} />
                  </button>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.75rem" }}>
                  <AgentLogo platform={agentToRemove.platform} />
                  <strong>{agentToRemove.name}</strong>
                  <span className="muted">({agentToRemove.agent_id})</span>
                </div>
                {(agentToRemove.workspace_ids || []).length > 0 && (
                  <div style={{ marginBottom: "0.75rem" }}>
                    <p className="muted" style={{ marginBottom: "0.25rem" }}>Associated projects:</p>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem" }}>
                      {(agentToRemove.workspace_ids || []).map((wsId) => {
                        const ws = workspaces.find((w) => w.id === wsId);
                        return (
                          <span key={wsId} className="badge">
                            {ws ? ws.name : `Project #${wsId}`}
                          </span>
                        );
                      })}
                    </div>
                  </div>
                )}
                <div className="error-banner inline" style={{ marginBottom: "0.75rem" }}>
                  <AlertCircle size={16} />
                  <span>TeamBrain access for this agent will be revoked immediately (API keys and OAuth tokens invalidated).</span>
                </div>
                <p className="muted" style={{ marginBottom: "1rem" }}>
                  Previously contributed project memories, attribution, tasks, and audit history will remain intact.
                </p>
                {removeAgentError && <div className="error-banner inline">{removeAgentError}</div>}
                <div className="modal-actions">
                  <button
                    type="button"
                    className="secondary"
                    disabled={removeAgentBusy}
                    onClick={() => setAgentToRemove(null)}
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    className="primary"
                    style={{ backgroundColor: "#ef4444", borderColor: "#ef4444" }}
                    disabled={removeAgentBusy}
                    onClick={async () => {
                      if (removeAgentBusy) return;
                      setRemoveAgentBusy(true);
                      setRemoveAgentError("");
                      try {
                        await removeMyAgent(agentToRemove.agent_id);
                        setAgentToRemove(null);
                        await loadConnectedAgents();
                      } catch (err) {
                        setRemoveAgentError(err.message || "Failed to remove agent");
                      } finally {
                        setRemoveAgentBusy(false);
                      }
                    }}
                  >
                    {removeAgentBusy ? <Loader2 size={14} className="spin" /> : <Trash2 size={14} />}
                    {removeAgentBusy ? "Removing..." : "Remove Agent"}
                  </button>
                </div>
              </div>
            </div>
          )}
        </main>
      </AgentDirectory.Provider>
    </div>
  );
}

export default App;
