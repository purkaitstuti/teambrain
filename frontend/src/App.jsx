import { useState, useEffect, useRef } from "react";
import {
  Brain, Database, GitBranch, History,
  Search, Plus, Activity, Bot, Loader2,
  AlertCircle, CheckCircle, X,
  Send, RefreshCw, Wifi, WifiOff,
  ChevronRight, Clock, FileText, Tag,
  Copy, ExternalLink, Edit, Trash2, Save, Eye,
  Users, UserPlus, UserCheck, UserX, Shield,
  BadgeCheck, BadgeX, Settings, ArrowRightLeft,
  KeyRound, LogOut, Lock, MessageSquare, Bell, LayoutDashboard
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
  listAgents,
  getAgent,
  createAgent,
  updateAgent,
  deactivateAgent,
  getAgentLabels,
  adminLogin,
  adminLogout,
  getAdminMe,
  rotateAgentApiKey,
  revokeAgentApiKey,
  listTasks,
  getTask,
  getMemoryRelationships,
  getReviewQueue,
  getReliability,
  listJobs,
  retryJob,
  retryFailedSync,
  reviewRelationship,
  reviewConsolidation,
  listConsolidations,
  createConsolidation,
  getAdminToken,
  setAdminToken,
  // human auth
  humanRegister,
  humanLogin,
  humanLogout,
  humanMe,
  humanDeactivate,
  // workspace
  createWorkspace,
  listWorkspaces,
  getWorkspace,
  updateWorkspace,
  listWorkspaceMembers,
  addWorkspaceMember,
  updateWorkspaceMember,
  removeWorkspaceMember,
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
} from "./services/api";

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

function OneTimeApiKey({ apiKey }) {
  const [copied, setCopied] = useState(false);
  if (!apiKey) return null;
  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(apiKey);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  return (
    <div className="one-time-key">
      <p><KeyRound size={14} /> Agent API key — shown only once. Copy it now and store it securely; it cannot be retrieved again.</p>
      <code>{apiKey}</code>
      <button type="button" className="secondary" onClick={handleCopy}>
        {copied ? <CheckCircle size={14} /> : <Copy size={14} />} {copied ? "Copied" : "Copy key"}
      </button>
    </div>
  );
}

function AdminLoginGate({ onLoggedIn }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [autofillNotice, setAutofillNotice] = useState(null);

  // Testing convenience only: one-click fill of the local test
  // administrator credentials, shown solely in the Vite dev server
  // (import.meta.env.DEV) and never in production builds. Override via
  // frontend/.env.local: VITE_TEST_ADMIN_USERNAME / VITE_TEST_ADMIN_PASSWORD.
  const testAutofillEnabled = import.meta.env.DEV;
  const testAdminUsername = import.meta.env.VITE_TEST_ADMIN_USERNAME || "live-admin";
  const testAdminPassword = import.meta.env.VITE_TEST_ADMIN_PASSWORD || "live-admin-password";

  const handleTestAutofill = () => {
    setError(null);
    setUsername(testAdminUsername);
    setPassword(testAdminPassword);
    setAutofillNotice("Test credentials filled. Click Sign in.");
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!username.trim() || !password) return;
    setIsSubmitting(true);
    setError(null);
    try {
      const data = await adminLogin(username.trim(), password);
      onLoggedIn(data.admin || { username: username.trim() });
    } catch (err) {
      setError(err.status === 429 ? "Too many failed attempts. Try again later." : "Invalid username or password.");
      setPassword("");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="login-screen">
      <div className="modal login-card">
        <div className="brand login-brand">
          <Brain size={30} /><span>TeamBrain</span>
        </div>
        <h2><Lock size={18} /> Administrator sign-in</h2>
        <p className="login-note">
          TeamBrain requires authentication. Sign in with the administrator
          account configured on the server to manage agents and keys.
        </p>
        <form onSubmit={handleSubmit} autoComplete="on">
          <div className="form-group">
            <label htmlFor="admin-username">Username <span className="required">*</span></label>
            <input
              id="admin-username" name="username" type="text" value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username" required disabled={isSubmitting}
            />
          </div>
          <div className="form-group">
            <label htmlFor="admin-password">Password <span className="required">*</span></label>
            <input
              id="admin-password" name="password" type="password" value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password" required disabled={isSubmitting}
            />
          </div>
          {autofillNotice && (
            <div className="success-banner inline">
              <CheckCircle size={16} />
              <span>{autofillNotice}</span>
            </div>
          )}
          {error && (
            <div className="error-banner inline">
              <AlertCircle size={16} />
              <span>{error}</span>
            </div>
          )}
          <button type="submit" className="primary login-btn" disabled={isSubmitting || !username.trim() || !password}>
            {isSubmitting ? <Loader2 size={16} className="spin" /> : <LogOut size={16} />} Sign in
          </button>
          {testAutofillEnabled && (
            <button
              type="button"
              className="secondary login-btn autofill-btn"
              onClick={handleTestAutofill}
              disabled={isSubmitting}
            >
              <KeyRound size={16} /> Autofill test credentials
            </button>
          )}
        </form>
      </div>
    </div>
  );
}

function MemoryCard({ memory, onClick, onRetry }) {
  const title = memory.title || memory.name || memory.about || "Untitled Memory";
  const content = memory.text || memory.content || memory.description || "";
  const sourceId = memory.db_id ?? memory.source_id ?? memory.id ?? memory.sourceId;
  const status = memory.status || memory.state;
  const createdAt = formatTimestamp(memory.created_at || memory.createdAt || memory.timestamp);
  const metadata = memory.metadata;
  const agentId = memory.labels?.agent_id || memory.agent_id || metadata?.agent_id;
  const agentName = memory.labels?.agent_name || memory.agent_name || metadata?.agent_name;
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
            <span className="meta-item">
              <Clock size={12} /> {createdAt}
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
              {syncStatus === "synced" ? "Synced" : syncStatus === "failed" ? "Sync failed" : "Pending sync"}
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
              <Shield size={12} />
              {agentName || agentId}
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
    const mid = memory.db_id ?? memory.id;
    if (!mid) return;
    let cancelled = false;
    getMemoryRelationships(mid)
      .then((rels) => { if (!cancelled) setRelationships(rels); })
      .catch(() => { if (!cancelled) setRelationships([]); });
    return () => { cancelled = true; };
  }, [memory.id, memory.db_id]);

  const title = memory.title || memory.name || "Untitled Memory";
  const content = memory.text || memory.content || memory.description || "";
  const sourceId = memory.source_id || memory.id || memory.sourceId;
  const status = memory.status || memory.state;
  const createdAt = formatTimestamp(memory.created_at || memory.createdAt || memory.timestamp);
  const metadata = memory.metadata;
  const memoryId = memory.db_id ?? memory.id;
  const agentId = memory.labels?.agent_id || memory.agent_id || metadata?.agent_id;
  const agentName = memory.labels?.agent_name || memory.agent_name || metadata?.agent_name;
  const agentType = memory.labels?.agent_type || memory.agent_type || metadata?.agent_type;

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
                  className="secondary icon-btn"
                  onClick={handleEditClick}
                  aria-label="Edit memory"
                  disabled={isSaving || isDeleting}
                >
                  <Edit size={18} />
                </button>
                <button
                  className={`secondary icon-btn ${deleteConfirm ? "danger" : ""}`}
                  onClick={handleDeleteClick}
                  aria-label={deleteConfirm ? "Confirm delete" : "Delete memory"}
                  disabled={isSaving || isDeleting}
                >
                  <Trash2 size={18} />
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
                  {status && (
                    <div className="metadata-item">
                      <dt>Status</dt>
                      <dd><span className="status-badge">{status}</span></dd>
                    </div>
                  )}
                  {memory.sync_status && (
                    <div className="metadata-item">
                      <dt>Sync Status</dt>
                      <dd>
                        <span className={`meta-tag sync-badge sync-${memory.sync_status}`}>
                          {memory.sync_status}
                        </span>
                        {memory.sync_error && <span className="sync-error-text">{memory.sync_error}</span>}
                      </dd>
                    </div>
                  )}
                  {memory.kind && (
                    <div className="metadata-item">
                      <dt>Kind</dt>
                      <dd><span className="status-badge">{memory.kind}</span></dd>
                    </div>
                  )}
                  {memory.about && (
                    <div className="metadata-item">
                      <dt>About</dt>
                      <dd>{memory.about}</dd>
                    </div>
                  )}
                  {memory.said_at && (
                    <div className="metadata-item">
                      <dt>Said At</dt>
                      <dd>{formatTimestamp(memory.said_at)}</dd>
                    </div>
                  )}
                  {memory.date && (
                    <div className="metadata-item">
                      <dt>Date</dt>
                      <dd>{memory.date}</dd>
                    </div>
                  )}
                  {memory.learned_at && (
                    <div className="metadata-item">
                      <dt>Learned At</dt>
                      <dd>{formatTimestamp(memory.learned_at)}</dd>
                    </div>
                  )}
                  {memory.source && (
                    <div className="metadata-item">
                      <dt>Source</dt>
                      <dd>
                        {memory.source.title && <span>{memory.source.title}</span>}
                        {memory.source.kind && <span className="meta-tag">{memory.source.kind}</span>}
                      </dd>
                    </div>
                  )}
                  {(agentId || agentName || agentType) && (
                    <div className="metadata-item">
                      <dt>Contributing Agent</dt>
                      <dd>
                        {agentName && <span className="agent-name">{agentName}</span>}
                        {agentId && <span className="agent-id">({agentId})</span>}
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
                  {Object.keys(memory).length > 0 && (
                    <div className="metadata-item">
                      <dt>All Fields</dt>
                      <dd>
                        <details>
                          <summary>Show raw memory object</summary>
                          <pre className="metadata-json">{JSON.stringify(memory, null, 2)}</pre>
                        </details>
                      </dd>
                    </div>
                  )}
                </dl>
              </div>

              {relationships.length > 0 && (
                <div className="detail-section">
                  <h3>Relationships ({relationships.length})</h3>
                  {memory.lifecycle_status && memory.lifecycle_status !== "current" && (
                    <p className="muted">
                      Knowledge status: <strong>{memory.lifecycle_status.replace(/_/g, " ")}</strong>
                      {memory.superseded_by_id ? ` — superseded by memory #${memory.superseded_by_id}` : ""}
                    </p>
                  )}
                  <ul className="relationships-list">
                    {relationships.map((rel) => {
                      const other = rel.source_memory_id === (memory.db_id ?? memory.id)
                        ? rel.target_memory
                        : rel.source_memory;
                      return (
                        <li key={rel.id}>
                          <strong>{rel.relationship_type.replace(/_/g, " ")}</strong> memory #{other?.id ?? "?"}
                          {other?.title ? ` (${other.title})` : ""}
                          {" · "}{rel.status}
                          {rel.needs_review ? " · needs review" : ""}
                          {rel.explanation ? <span> — {rel.explanation}</span> : null}
                          {rel.actor_label ? <span className="muted"> · recorded by {rel.actor_label}</span> : null}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}

              {memory.history && memory.history.length > 0 && (
                <div className="detail-section">
                  <h3>History ({memory.history.length})</h3>
                  <dl className="metadata-list">
                    {memory.history.map((h, i) => (
                      <div key={i} className="metadata-item history-item">
                        <dt>Version {memory.history.length - i}</dt>
                        <dd>
                          <pre className="metadata-json">{h.text}</pre>
                          {h.status && <span className="status-badge">{h.status}</span>}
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

function AgentCard({ agent, onClick }) {
  return (
    <article className="agent-card" onClick={() => onClick(agent)}>
      <div className="agent-avatar">
        <span className="agent-type-icon">
          {agent.type === "ai" ? <Bot size={20} /> : agent.type === "human" ? <Users size={20} /> : <Shield size={20} />}
        </span>
      </div>
      <div className="agent-info">
        <div className="agent-header">
          <h3 className="agent-name">{agent.name}</h3>
          <span className={`agent-status ${agent.active ? "active" : "inactive"}`}>
            {agent.active ? (
              <>
                <BadgeCheck size={12} /> Active
              </>
            ) : (
              <>
                <BadgeX size={12} /> Inactive
              </>
            )}
          </span>
        </div>
        <p className="agent-type">{agent.type}</p>
        {agent.description && <p className="agent-description">{agent.description}</p>}
        <div className="agent-meta">
          <span className="agent-id">ID: {agent.agent_id}</span>
          {agent.has_api_key && <span className="meta-item status-badge"><KeyRound size={11} /> API key issued</span>}
          {agent.created_at && (
            <span className="agent-created">Registered {formatTimestamp(agent.created_at)}</span>
          )}
        </div>
      </div>
      <ChevronRight size={18} className="card-chevron" />
    </article>
  );
}

function AgentDetailModal({ agent, onClose, onUpdate, onDeactivate, isAdmin }) {
  const [isEditing, setIsEditing] = useState(false);
  const [editName, setEditName] = useState(agent.name);
  const [editType, setEditType] = useState(agent.type);
  const [editDescription, setEditDescription] = useState(agent.description || "");
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState(null);
  const [issuedKey, setIssuedKey] = useState(null);
  const [isRotating, setIsRotating] = useState(false);

  const handleRotateKey = async () => {
    if (!confirm(`Rotate the API key for "${agent.name}"? The current key will stop working immediately.`)) return;
    setIsRotating(true);
    setError(null);
    try {
      const result = await rotateAgentApiKey(agent.agent_id);
      setIssuedKey(result.api_key);
      if (result.agent) onUpdate(result.agent);
    } catch (err) {
      setError(err.message);
    } finally {
      setIsRotating(false);
    }
  };

  const handleRevokeKey = async () => {
    if (!confirm(`Revoke the API key for "${agent.name}"? The agent will no longer be able to authenticate.`)) return;
    setError(null);
    try {
      const result = await revokeAgentApiKey(agent.agent_id);
      setIssuedKey(null);
      if (result.agent) onUpdate(result.agent);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleSave = async () => {
    if (!editName.trim()) return;
    setIsSaving(true);
    setError(null);
    try {
      const updated = await updateAgent(agent.agent_id, {
        name: editName,
        type: editType,
        description: editDescription,
      });
      onUpdate(updated);
      setIsEditing(false);
    } catch (err) {
      setError(err.message);
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeactivate = async () => {
    if (!confirm(`Deactivate agent "${agent.name}"? This cannot be undone from the UI.`)) return;
    try {
      await deactivateAgent(agent.agent_id);
      onClose();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="modal-overlay" onClick={onClose} role="dialog" aria-modal="true" aria-labelledby="agent-detail-title">
      <div className="modal agent-detail-modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          {isEditing ? (
            <div className="edit-header">
              <input
                type="text"
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                placeholder="Agent name"
                className="edit-title-input"
                maxLength={200}
                autoFocus
              />
              <select
                value={editType}
                onChange={(e) => setEditType(e.target.value)}
                className="edit-type-select"
              >
                <option value="ai">AI Agent</option>
                <option value="human">Human Developer</option>
                <option value="other">Other</option>
              </select>
            </div>
          ) : (
            <>
              <div className="agent-detail-header">
                <div className="agent-avatar large">
                  <span className="agent-type-icon">
                    {agent.type === "ai" ? <Bot size={28} /> : agent.type === "human" ? <Users size={28} /> : <Shield size={28} />}
                  </span>
                </div>
                <div>
                  <h2 id="agent-detail-title" className="detail-title">{agent.name}</h2>
                  <span className={`agent-status ${agent.active ? "active" : "inactive"}`}>
                    {agent.active ? <BadgeCheck size={14} /> : <BadgeX size={14} />}
                    {agent.active ? " Active" : " Inactive"}
                  </span>
                </div>
              </div>
              <div className="modal-actions-inline">
                <button
                  className="secondary icon-btn"
                  onClick={() => setIsEditing(true)}
                  aria-label="Edit agent"
                  disabled={isSaving}
                >
                  <Edit size={18} />
                </button>
                {agent.active && (
                  <button
                    className="secondary icon-btn danger"
                    onClick={handleDeactivate}
                    aria-label="Deactivate agent"
                    disabled={isSaving}
                  >
                    <UserX size={18} />
                  </button>
                )}
                <button className="modal-close" onClick={onClose} aria-label="Close detail view" disabled={isSaving}>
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

        <div className="detail-content">
          {isEditing ? (
            <div className="edit-form">
              <div className="form-group">
                <label htmlFor="edit-agent-name">Name <span className="required">*</span></label>
                <input
                  id="edit-agent-name"
                  type="text"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  required
                  disabled={isSaving}
                />
              </div>
              <div className="form-group">
                <label htmlFor="edit-agent-type">Type <span className="required">*</span></label>
                <select
                  id="edit-agent-type"
                  value={editType}
                  onChange={(e) => setEditType(e.target.value)}
                  disabled={isSaving}
                >
                  <option value="ai">AI Agent</option>
                  <option value="human">Human Developer</option>
                  <option value="other">Other</option>
                </select>
              </div>
              <div className="form-group">
                <label htmlFor="edit-agent-description">Description</label>
                <textarea
                  id="edit-agent-description"
                  value={editDescription}
                  onChange={(e) => setEditDescription(e.target.value)}
                  rows={4}
                  disabled={isSaving}
                />
              </div>
              <div className="modal-actions">
                <button
                  type="button"
                  className="secondary"
                  onClick={() => setIsEditing(false)}
                  disabled={isSaving}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="primary"
                  onClick={handleSave}
                  disabled={isSaving || !editName.trim()}
                >
                  {isSaving ? <Loader2 size={18} className="spin" /> : <Save size={18} />} Save
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="detail-section">
                <h3>Profile</h3>
                <dl className="metadata-list">
                  <div className="metadata-item">
                    <dt>Type</dt>
                    <dd><span className="status-badge">{agent.type}</span></dd>
                  </div>
                  <div className="metadata-item">
                    <dt>Agent ID</dt>
                    <dd><code>{agent.agent_id}</code></dd>
                  </div>
                  {agent.description && (
                    <div className="metadata-item">
                      <dt>Description</dt>
                      <dd>{agent.description}</dd>
                    </div>
                  )}
                  <div className="metadata-item">
                    <dt>Status</dt>
                    <dd>{agent.active ? "Active" : "Inactive"}</dd>
                  </div>
                  {agent.created_at && (
                    <div className="metadata-item">
                      <dt>Created</dt>
                      <dd>{formatTimestamp(agent.created_at)}</dd>
                    </div>
                  )}
                  {agent.updated_at && agent.updated_at !== agent.created_at && (
                    <div className="metadata-item">
                      <dt>Last Updated</dt>
                      <dd>{formatTimestamp(agent.updated_at)}</dd>
                    </div>
                  )}
                </dl>
              </div>

              <div className="detail-section">
                <h3>API Key</h3>
                <dl className="metadata-list">
                  <div className="metadata-item">
                    <dt>Credential</dt>
                    <dd>
                      {agent.has_api_key
                        ? <span className="status-badge">Key issued{agent.api_key_created_at ? ` ${formatTimestamp(agent.api_key_created_at)}` : ""}</span>
                        : agent.api_key_revoked_at
                          ? <span className="status-badge">Revoked {formatTimestamp(agent.api_key_revoked_at)}</span>
                          : <span className="status-badge">No key issued</span>}
                    </dd>
                  </div>
                </dl>
                {issuedKey && <OneTimeApiKey apiKey={issuedKey} />}
                {isAdmin ? (
                  <div className="credential-actions">
                    <button type="button" className="secondary" onClick={handleRotateKey} disabled={isRotating}>
                      {isRotating ? <Loader2 size={14} className="spin" /> : <KeyRound size={14} />} Rotate key
                    </button>
                    {agent.has_api_key && (
                      <button type="button" className="secondary danger-btn" onClick={handleRevokeKey}>
                        <Shield size={14} /> Revoke key
                      </button>
                    )}
                  </div>
                ) : (
                  <p className="metadata-note">Only an administrator can issue, rotate or revoke API keys.</p>
                )}
              </div>

              <div className="detail-section">
                <h3>Attribution Labels</h3>
                <p className="metadata-note">These labels are automatically added to memories created by this agent.</p>
                <dl className="metadata-list">
                  <div className="metadata-item">
                    <dt>Labels</dt>
                    <dd>
                      <pre className="metadata-json">{JSON.stringify({ agent_id: agent.agent_id, agent_name: agent.name, agent_type: agent.type }, null, 2)}</pre>
                    </dd>
                  </div>
                </dl>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function AddAgentModal({ onClose, onCreate }) {
  const [formData, setFormData] = useState({ agent_id: "", name: "", type: "ai", description: "" });
  const [isCreating, setIsCreating] = useState(false);
  const [error, setError] = useState(null);
  const [issuedKey, setIssuedKey] = useState(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!formData.agent_id.trim() || !formData.name.trim()) return;

    setIsCreating(true);
    setError(null);
    try {
      const result = await createAgent(formData.agent_id, formData.name, formData.type, formData.description);
      onCreate();
      if (result.api_key) {
        setIssuedKey(result.api_key);
      } else {
        onClose();
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setIsCreating(false);
    }
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h2>Register Agent</h2>
          <button className="modal-close" onClick={onClose} aria-label="Close modal">
            <X size={20} />
          </button>
        </div>
        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label htmlFor="agent-id">Agent ID <span className="required">*</span></label>
            <input
              id="agent-id"
              type="text"
              value={formData.agent_id}
              onChange={(e) => setFormData({ ...formData, agent_id: e.target.value })}
              placeholder="Unique identifier (e.g., chatgpt-agent, antigravity, human-dev)"
              maxLength={100}
              pattern="^[a-zA-Z0-9_-]+$"
              required
              disabled={isCreating}
              title="Letters, numbers, underscores, and hyphens only"
            />
            <small className="form-hint">Letters, numbers, underscores, and hyphens only</small>
          </div>
          <div className="form-group">
            <label htmlFor="agent-name">Name <span className="required">*</span></label>
            <input
              id="agent-name"
              type="text"
              value={formData.name}
              onChange={(e) => setFormData({ ...formData, name: e.target.value })}
              placeholder="Display name (e.g., ChatGPT Coding Agent)"
              maxLength={200}
              required
              disabled={isCreating}
            />
          </div>
          <div className="form-group">
            <label htmlFor="agent-type">Type <span className="required">*</span></label>
            <select
              id="agent-type"
              value={formData.type}
              onChange={(e) => setFormData({ ...formData, type: e.target.value })}
              disabled={isCreating}
            >
              <option value="ai">AI Agent</option>
              <option value="human">Human Developer</option>
              <option value="other">Other</option>
            </select>
          </div>
          <div className="form-group">
            <label htmlFor="agent-description">Description</label>
            <textarea
              id="agent-description"
              value={formData.description}
              onChange={(e) => setFormData({ ...formData, description: e.target.value })}
              placeholder="What does this agent do? What are its responsibilities?"
              rows={3}
              disabled={isCreating}
            />
          </div>
          {error && (
            <div className="error-banner inline">
              <AlertCircle size={16} />
              <span>{error}</span>
            </div>
          )}
          {issuedKey && <OneTimeApiKey apiKey={issuedKey} />}
          <div className="modal-actions">
            <button
              type="button"
              className="secondary"
              onClick={onClose}
              disabled={isCreating}
            >
              {issuedKey ? "Done" : "Cancel"}
            </button>
            {!issuedKey && (
            <button
              type="submit"
              className="primary"
              disabled={isCreating || !formData.agent_id.trim() || !formData.name.trim()}
            >
              {isCreating ? (
                <>
                  <Loader2 size={18} className="spin" />
                  Registering...
                </>
              ) : (
                <>
                  <UserPlus size={18} />
                  Register Agent
                </>
              )}
            </button>
            )}
          </div>
        </form>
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
  const [formAgentId, setFormAgentId] = useState("");

  const [connectionStatus, setConnectionStatus] = useState("checking");
  const [healthChecked, setHealthChecked] = useState(false);

  const [contextQuestion, setContextQuestion] = useState("");
  const [contextResult, setContextResult] = useState(null);
  const [contextAgentId, setContextAgentId] = useState("");
  const [contextRequester, setContextRequester] = useState(null);
  const [isGettingContext, setIsGettingContext] = useState(false);
  const [contextError, setContextError] = useState(null);

  const [selectedMemory, setSelectedMemory] = useState(null);

  const [agents, setAgents] = useState([]);
  const [selectedAgent, setSelectedAgent] = useState(null);
  const [showAgentModal, setShowAgentModal] = useState(false);
  const [agentsLoaded, setAgentsLoaded] = useState(false);

  const [activeNav, setActiveNav] = useState("overview");
  const [failedMemories, setFailedMemories] = useState([]);

  const [authChecked, setAuthChecked] = useState(false);
  const [adminUser, setAdminUser] = useState(null);
  const [devUnauthenticated, setDevUnauthenticated] = useState(false);
  const [tasks, setTasks] = useState([]);
  const [selectedTask, setSelectedTask] = useState(null);
  const [reviewQueue, setReviewQueue] = useState({ relationships: [], consolidations: [], stale_consolidations: [] });
  const [reviewBusy, setReviewBusy] = useState(false);
  const [reliability, setReliability] = useState(null);
  const [reliabilityJobs, setReliabilityJobs] = useState([]);
  const [reliabilityLoading, setReliabilityLoading] = useState(false);
  const [reliabilityError, setReliabilityError] = useState(null);
  const [reliabilityBusy, setReliabilityBusy] = useState(false);

  // Workspace state
  const [workspaces, setWorkspaces] = useState([]);
  const [selectedWorkspace, setSelectedWorkspace] = useState(null);
  const [workspaceMembers, setWorkspaceMembers] = useState([]);
  const [workspaceTasks, setWorkspaceTasks] = useState([]);
  const [workspaceDiscussions, setWorkspaceDiscussions] = useState([]);
  const [workspaceKnowledge, setWorkspaceKnowledge] = useState([]);
  const [workspaceNotifications, setWorkspaceNotifications] = useState([]);
  const [workspaceActivity, setWorkspaceActivity] = useState([]);
  const [workspaceInvite, setWorkspaceInvite] = useState({ humanUserId: "", agentId: "", role: "member" });
  const [newTask, setNewTask] = useState({ title: "", description: "", priority: "medium" });
  const [newDiscussion, setNewDiscussion] = useState({ content: "", threadId: null, referencedMemoryId: null, referencedTaskId: null });
  const [workspaceBusy, setWorkspaceBusy] = useState(false);
  const [showWorkspaceCreate, setShowWorkspaceCreate] = useState(false);
  const [newWorkspace, setNewWorkspace] = useState({ name: "", description: "" });

  const searchTimeoutRef = useRef(null);
  const abortControllerRef = useRef(null);

  const connectionStatusRef = useRef("checking");

  // Resolve the administrator session once at startup. In dev
  // unauthenticated mode /api/admin/me succeeds without a token.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const me = await getAdminMe();
        if (cancelled) return;
        setAdminUser(me.admin || { username: "admin" });
        setDevUnauthenticated(Boolean(me.dev_unauthenticated));
      } catch {
        if (cancelled) return;
        if (getAdminToken()) setAdminToken(null);
        setAdminUser(null);
      } finally {
        if (!cancelled) setAuthChecked(true);
      }
    })();
    return () => { cancelled = true; };
  }, []);

  const handleLoggedIn = (admin) => {
    setAdminUser(admin);
    setDevUnauthenticated(false);
    loadAgents();
    loadFailedFixes();
    refreshMemories();
  };

  const handleLogout = async () => {
    try {
      await adminLogout();
    } catch {
      setAdminToken(null);
    }
    setAdminUser(null);
    setAgents([]);
    setMemories([]);
  };

  useEffect(() => {
    let cancelled = false;

    const pollConnection = async () => {
      try {
        await checkHealth();
        if (cancelled) return;
        const wasConnected = connectionStatusRef.current === "connected";
        connectionStatusRef.current = "connected";
        setConnectionStatus("connected");
        if (!wasConnected) {
          loadAgents();
        }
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

  const loadAgents = async () => {
    try {
      const data = await listAgents(true);
      setAgents(data.agents || []);
    } catch (err) {
      console.warn("Failed to load agents:", err.message);
    } finally {
      setAgentsLoaded(true);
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

  const loadReview = async () => {
    try {
      const data = await getReviewQueue();
      setReviewQueue({
        relationships: data.relationships || [],
        consolidations: data.consolidations || [],
        stale_consolidations: data.stale_consolidations || [],
      });
    } catch (err) {
      console.warn("Failed to load review queue:", err.message);
    }
  };

  const loadReliability = async () => {
    setReliabilityLoading(true);
    setReliabilityError(null);
    try {
      const [summary, failedJobs] = await Promise.all([
        getReliability(),
        listJobs("failed", 20),
      ]);
      setReliability(summary);
      setReliabilityJobs(failedJobs);
    } catch (err) {
      setReliabilityError(err.message);
    } finally {
      setReliabilityLoading(false);
    }
  };

  const handleRetryJob = async (jobId) => {
    if (!window.confirm(`Retry background job #${jobId}? It will be requeued for processing.`)) return;
    setReliabilityBusy(true);
    try {
      await retryJob(jobId);
      await loadReliability();
    } catch (err) {
      window.alert(`Job retry failed: ${err.message}`);
    } finally {
      setReliabilityBusy(false);
    }
  };

  const handleRetryFailedSync = async () => {
    if (!window.confirm("Enqueue Geniffy sync retries for all pending/failed memories? Retries are idempotent and will not duplicate synced memories.")) return;
    setReliabilityBusy(true);
    try {
      const data = await retryFailedSync();
      window.alert(`Enqueued ${data.enqueued ?? 0} sync job(s) for ${data.considered ?? 0} pending/failed memor${data.considered === 1 ? "y" : "ies"}.`);
      await loadReliability();
    } catch (err) {
      window.alert(`Sync retry failed: ${err.message}`);
    } finally {
      setReliabilityBusy(false);
    }
  };

  const handleReviewRelationship = async (id, decision) => {
    const reason = window.prompt(`Reason for ${decision} (optional):`, "") || null;
    setReviewBusy(true);
    try {
      await reviewRelationship(id, decision, reason);
      await loadReview();
      refreshMemories();
    } catch (err) {
      window.alert(`Review failed: ${err.message}`);
    } finally {
      setReviewBusy(false);
    }
  };

  const handleReviewConsolidation = async (id, decision) => {
    const reason = window.prompt(`Reason for ${decision} (optional):`, "") || null;
    setReviewBusy(true);
    try {
      await reviewConsolidation(id, decision, reason);
      await loadReview();
    } catch (err) {
      window.alert(`Review failed: ${err.message}`);
    } finally {
      setReviewBusy(false);
    }
  };

  const handleNav = (view) => {
    setActiveNav(view);
    if (view === "failed-fixes") loadFailedFixes();
    if (view === "tasks") loadTasks();
    if (view === "review") loadReview();
    if (view === "reliability") loadReliability();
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
          <div className="overview-grid">
            <div className="overview-card">
              <h3>Members ({workspaceMembers.length})</h3>
              <ul className="member-list">
                {workspaceMembers.map((m) => (
                  <li key={m.id} className="member-item">
                    <span className="member-role">{m.identity?.kind === "human" ? "👤" : "🤖"} {m.identity?.name || m.identity?.user_id || m.identity?.agent_id}</span>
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
        );
      case "workspace-members":
        return (
          <div>
            <form onSubmit={async (e) => {
              e.preventDefault();
              setWorkspaceBusy(true);
              try {
                const body = {
                  human_user_id: workspaceInvite.humanUserId || null,
                  agent_id: workspaceInvite.agentId || null,
                  role: workspaceInvite.role,
                };
                await addWorkspaceMember(selectedWorkspace.workspace_id, body);
                setWorkspaceInvite({ humanUserId: "", agentId: "", role: "member" });
                await loadWorkspaceMembers(selectedWorkspace.workspace_id);
              } catch (err) {
                alert("Failed to add member: " + err.message);
              } finally {
                setWorkspaceBusy(false);
              }
            }}>
              <div className="invite-form">
                <input
                  type="text"
                  placeholder="Human User ID (optional)"
                  value={workspaceInvite.humanUserId}
                  onChange={(e) => setWorkspaceInvite({ ...workspaceInvite, humanUserId: e.target.value })}
                />
                <input
                  type="text"
                  placeholder="Agent ID (optional)"
                  value={workspaceInvite.agentId}
                  onChange={(e) => setWorkspaceInvite({ ...workspaceInvite, agentId: e.target.value })}
                />
                <select value={workspaceInvite.role} onChange={(e) => setWorkspaceInvite({ ...workspaceInvite, role: e.target.value })}>
                  <option value="member">Member</option>
                  <option value="admin">Admin</option>
                  <option value="viewer">Viewer</option>
                </select>
                <button type="submit" className="primary" disabled={workspaceBusy || (!workspaceInvite.humanUserId && !workspaceInvite.agentId)}>
                  {workspaceBusy ? "Adding..." : "Invite Member"}
                </button>
              </div>
            </form>
            <div className="members-table">
              {workspaceMembers.map((m) => (
                <div key={m.id} className="member-row">
                  <div className="member-info">
                    <span className="member-kind">{m.identity?.kind === "human" ? "👤" : "🤖"}</span>
                    <span className="member-name">{m.identity?.name || m.identity?.email || m.identity?.agent_id || m.identity?.user_id}</span>
                    <span className="member-email">{m.identity?.email || ""}</span>
                  </div>
                  <span className="role-badge">{m.role}</span>
                  <div className="member-actions">
                    {m.role !== "owner" && (
                      <>
                        <select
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
                    <button className="secondary" onClick={() => {}}>View</button>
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
                    <span className="discussion-author">{msg.author?.kind === "agent" ? "🤖 " : "👤 "}{msg.author?.name || msg.author?.email || "Unknown"}</span>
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
            <p className="muted">Memories shared within this workspace. Includes human and agent contributions.</p>
            <div className="knowledge-grid">
              {workspaceKnowledge.map((m) => (
                <article key={m.db_id || m.id} className="knowledge-card">
                  <div className="knowledge-header">
                    <h4>{m.title || "Untitled"}</h4>
                    <span className="knowledge-kind">{m.kind || "detail"}</span>
                  </div>
                  <p className="knowledge-text">{m.text || m.content}</p>
                  <div className="knowledge-meta">
                    <span className="knowledge-author">
                      {m.human_name ? "👤 " + m.human_name : m.agent_name ? "🤖 " + m.agent_name : "Unknown"}
                    </span>
                    {m.lifecycle_status && m.lifecycle_status !== "current" && (
                      <span className={`lifecycle-badge lifecycle-${m.lifecycle_status}`}>{m.lifecycle_status}</span>
                    )}
                    {m.conflict_warning && (
                      <span className="conflict-badge">⚠ Possible contradiction</span>
                    )}
                  </div>
                </article>
              ))}
            </div>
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
                    <span className="notification-actor">{n.actor?.kind === "human" ? "👤" : "🤖"} {n.actor?.name || "System"}</span>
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
            <p className="muted">Select a workspace or create a new one to start collaborating.</p>
          </div>
        );
    }
  };

  // Workspace loading functions
  const loadWorkspaces = async () => {
    try {
      const data = await listWorkspaces();
      setWorkspaces(data);
    } catch {
      setWorkspaces([]);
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

  const loadWorkspaceKnowledge = async (workspaceId) => {
    try {
      // Search for workspace memories - we can use listMemories with workspace_id param
      // For now, search with a broad query
      const data = await searchMemories("*", 50, null);
      setWorkspaceKnowledge(data.results || []);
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

  const handleWorkspaceSelect = async (workspace) => {
    setSelectedWorkspace(workspace);
    setActiveNav("workspace-overview");
    await loadWorkspaceMembers(workspace.workspace_id);
    await loadWorkspaceTasks(workspace.workspace_id);
    await loadWorkspaceDiscussions(workspace.workspace_id);
    await loadWorkspaceKnowledge(workspace.workspace_id);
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
    if (connectionStatus === "connected") {
      loadFailedFixes();
    }
  }, [connectionStatus]);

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
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    const performSearch = async () => {
      if (!debouncedQuery.trim()) {
        try {
          const data = await listMemories(null, 50, 0);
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
        const data = await searchMemories(debouncedQuery, 20);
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
  }, [debouncedQuery]);

  const handleCreateMemory = async (e) => {
    e.preventDefault();
    if (!formText.trim()) return;

    setIsCreating(true);
    setCreateError(null);
    setCreateSuccess(false);

    try {
      const created = await createMemory(formText.trim(), formTitle.trim() || null, formAgentId || null);
      setCreateSuccess(true);
      setFormTitle("");
      setFormText("");
      setFormAgentId("");
      setShowModal(false);
      if (created.sync_status === "failed") {
        setSyncNotice("Memory saved locally; Geniffy sync failed. Use Retry sync on the memory to try again.");
      }
      if (debouncedQuery.trim()) {
        const data = await searchMemories(debouncedQuery, 20);
        setMemories(data.results || []);
      } else {
        const data = await listMemories(null, 50, 0);
        setMemories(data.memories || []);
      }
    } catch (err) {
      setCreateError(err.message);
    } finally {
      setIsCreating(false);
    }
  };

  const refreshMemories = async () => {
    try {
      if (debouncedQuery.trim()) {
        const data = await searchMemories(debouncedQuery, 20);
        setMemories(data.results || []);
      } else {
        const data = await listMemories(null, 50, 0);
        setMemories(data.memories || []);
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
    setContextRequester(null);

    try {
      const requester = contextAgentId
        ? agents.find((a) => a.agent_id === contextAgentId)
        : null;
      const data = await getContext(contextQuestion.trim(), contextAgentId || null);
      setContextResult(data.context);
      setContextRequester(requester ? `${requester.name} (${requester.agent_id})` : null);
    } catch (err) {
      setContextError(err.message);
    } finally {
      setIsGettingContext(false);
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

  const handleAgentClick = (agent) => {
    setSelectedAgent(agent);
  };

  const handleCloseAgentDetail = () => {
    setSelectedAgent(null);
  };

  const handleAgentUpdate = (updatedAgent) => {
    setAgents(agents.map(a => a.agent_id === updatedAgent.agent_id ? updatedAgent : a));
    if (selectedAgent?.agent_id === updatedAgent.agent_id) {
      setSelectedAgent(updatedAgent);
    }
  };

  const handleAgentCreate = () => {
    loadAgents();
  };

  const handleAgentDeactivate = () => {
    setAgents(agents.map(a => a.active ? a : { ...a, active: false }));
    setSelectedAgent(null);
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
    "agent-activity": "AGENT ACTIVITY",
    "tasks": "TASKS",
    "review": "REVIEW QUEUE",
    "reliability": "RELIABILITY",
    "agents": "AGENTS",
    "workspaces": "WORKSPACES",
    "workspace-overview": "WORKSPACE OVERVIEW",
    "workspace-members": "MEMBERS",
    "workspace-tasks": "WORKSPACE TASKS",
    "workspace-discussions": "DISCUSSIONS",
    "workspace-knowledge": "KNOWLEDGE",
    "workspace-reviews": "REVIEWS",
    "workspace-notifications": "NOTIFICATIONS",
  };

  if (!authChecked) {
    return (
      <div className="login-screen">
        <Loader2 size={28} className="spin" />
      </div>
    );
  }

  if (!adminUser) {
    return <AdminLoginGate onLoggedIn={handleLoggedIn} />;
  }

  const isAdmin = Boolean(adminUser);

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <Brain size={30} />
          <span>TeamBrain</span>
        </div>

        <p className="label">WORKSPACE</p>
        <button type="button" className={`nav ${activeNav === "overview" ? "active" : ""}`} onClick={() => handleNav("overview")}><Activity /> Overview</button>
        <button type="button" className={`nav ${activeNav === "shared-memory" ? "active" : ""}`} onClick={() => handleNav("shared-memory")}><Database /> Shared Memory</button>
        <button type="button" className={`nav ${activeNav === "failed-fixes" ? "active" : ""}`} onClick={() => handleNav("failed-fixes")}><History /> Failed Fixes</button>
        <button type="button" className={`nav ${activeNav === "agent-activity" ? "active" : ""}`} onClick={() => handleNav("agent-activity")}><GitBranch /> Agent Activity</button>
        <button type="button" className={`nav ${activeNav === "tasks" ? "active" : ""}`} onClick={() => handleNav("tasks")}><FileText /> Tasks</button>
        <button type="button" className={`nav ${activeNav === "review" ? "active" : ""}`} onClick={() => handleNav("review")}><Shield /> Review Queue</button>
        {isAdmin && <button type="button" className={`nav ${activeNav === "reliability" ? "active" : ""}`} onClick={() => handleNav("reliability")}><Activity /> Reliability</button>}
        <button type="button" className={`nav ${activeNav === "agents" ? "active" : ""}`} onClick={() => handleNav("agents")}><Users /> Agents</button>

        <p className="label">MY WORKSPACES</p>
        <button type="button" className={`nav ${activeNav === "workspaces" ? "active" : ""}`} onClick={() => handleNav("workspaces")}><Users /> Workspaces</button>

        <div className="sidebar-bottom">
          {getConnectionIndicator()}
          {devUnauthenticated ? (
            <p className="dev-mode-badge"><AlertCircle size={12} /> Dev unauthenticated</p>
          ) : (
            <>
              <p className="admin-user"><Shield size={12} /> {adminUser?.username}</p>
              <button type="button" className="secondary logout-btn" onClick={handleLogout}>
                <LogOut size={14} /> Log out
              </button>
            </>
          )}
          <p>TeamBrain v1.0</p>
        </div>
      </aside>

      <main className="main">
        <header>
          <div>
            <p className="muted">WORKSPACE / {pageLabels[activeNav]}</p>
            <h1>Project Intelligence</h1>
            <p className="subtitle">
              One project. Multiple agents. One collective memory.
            </p>
          </div>
          <div className="header-actions">
            <button className="primary" onClick={() => setShowModal(true)}>
              <Plus size={18} /> Add Memory
            </button>
            <button className="secondary" onClick={() => setShowAgentModal(true)}>
              <UserPlus size={18} /> Register Agent
            </button>
          </div>
        </header>

        {activeNav === "overview" && (
          <>
        <section className="hero" id="overview">
          <div>
            <span className="badge">AI COLLABORATION PLATFORM</span>
            <h2>Never lose your<br />project context again.</h2>
            <p>
              Give every developer and coding agent access
              to shared project knowledge.
            </p>
          </div>
          <Brain size={100} className="hero-icon" />
        </section>

        <section className="stats">
          <div className="stat">
            <Database />
            <p>Project Memories</p>
            <h2>{memories.length}</h2>
          </div>
          <div className="stat">
            <Bot />
            <p>Connected Agents</p>
            <h2>{agents.filter(a => a.active).length}</h2>
          </div>
          <div className="stat">
            <History />
            <p>Failed Fixes</p>
            <h2>{failedMemories.length}</h2>
          </div>
          <div className="stat">
            <Activity />
            <p>Memory Status</p>
            <h2>{connectionStatus === "connected" ? "Live" : connectionStatus === "error" ? "Error" : "Offline"}</h2>
          </div>
        </section>
          </>
        )}

        {activeNav === "shared-memory" && (
          <>
        <section className="memory-section" id="shared-memory">
          <div className="section-heading">
            <div>
              <h2>Shared Project Memory</h2>
              <p>Knowledge available to your coding agents.</p>
            </div>
            <div className="search">
              <Search size={17} />
              <input
                placeholder="Search memories..."
                value={searchQuery}
                onChange={handleSearchChange}
                disabled={isSearching}
                aria-label="Search memories"
              />
              {isSearching && <Loader2 size={17} className="spin" />}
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
                  ? "No matching memories found."
                  : "Search for memories or add a new one."}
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
              <label htmlFor="context-agent" className="visually-hidden">
                Requesting agent
              </label>
              <select
                id="context-agent"
                className="edit-type-select"
                value={contextAgentId}
                onChange={(e) => setContextAgentId(e.target.value)}
                disabled={isGettingContext}
                aria-label="Requesting agent (optional)"
              >
                <option value="">Any agent / anonymous</option>
                {agents.map((agent) => (
                  <option key={agent.agent_id} value={agent.agent_id}>
                    {agent.name} ({agent.agent_id})
                  </option>
                ))}
              </select>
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
              <h3>Relevant Context</h3>
              {contextRequester && (
                <p className="context-requester">
                  Retrieved shared context for {contextRequester}.
                </p>
              )}
              <pre>{typeof contextResult === "string" ? contextResult : JSON.stringify(contextResult, null, 2)}</pre>
              <button
                className="secondary"
                onClick={() => { setContextResult(null); setContextQuestion(""); setContextRequester(null); }}
              >
                <RefreshCw size={16} /> New Question
              </button>
            </div>
          )}
        </section>
          </>
        )}

        {activeNav === "failed-fixes" && (
          <>
        <section className="failed-fixes-section" id="failed-fixes">
          <div className="section-heading">
            <div>
              <h2>Failed Fixes</h2>
              <p>Memories whose Geniffy sync failed. They are saved locally — retry sync to push them again.</p>
            </div>
            <button className="secondary" onClick={loadFailedFixes} disabled={connectionStatus !== "connected"}>
              <RefreshCw size={16} /> Refresh
            </button>
          </div>

          {(connectionStatus === "disconnected" || connectionStatus === "error") && (
            <div className="empty-state disconnected-state">
              <WifiOff size={32} />
              <p>Backend unavailable. Failed fixes cannot be loaded.</p>
            </div>
          )}

          {connectionStatus === "connected" && failedMemories.length === 0 && (
            <div className="empty-state">
              <CheckCircle size={32} />
              <p>No failed fixes. Every memory is synced.</p>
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
        </section>
          </>
        )}

        {activeNav === "agents" && (
          <>
        <section className="agents-section" id="agents">
          <div className="section-heading">
            <div>
              <h2>Registered Agents</h2>
              <p>Agents contributing to shared project memory.</p>
            </div>
            <button className="secondary" onClick={() => setShowAgentModal(true)}>
              <UserPlus size={16} /> Add Agent
            </button>
          </div>

          {!agentsLoaded && (
            <div className="loading-state">
              <Loader2 size={24} className="spin" />
              <p>Loading agents…</p>
            </div>
          )}

          {agentsLoaded && agents.length === 0 && (
            <div className="empty-state">
              <Users size={32} />
              <p>No agents registered yet. Click "Add Agent" to register one.</p>
            </div>
          )}

          <div className="agents-grid">
            {agents.map((agent) => (
              <AgentCard
                key={agent.agent_id}
                agent={agent}
                onClick={handleAgentClick}
              />
            ))}
          </div>
        </section>
          </>
        )}

        {activeNav === "agent-activity" && (
          <>
        <section className="agent-activity-section" id="agent-activity">
          <div className="section-heading">
            <div>
              <h2>Agent Activity</h2>
              <p>Most recent memory contributions from registered agents.</p>
            </div>
            <button className="secondary" onClick={refreshMemories} disabled={connectionStatus !== "connected"}>
              <RefreshCw size={16} /> Refresh
            </button>
          </div>

          {memories.length === 0 && connectionStatus === "connected" && (
            <div className="empty-state">
              <Activity size={32} />
              <p>No agent activity yet. Memories added by agents will appear here.</p>
            </div>
          )}

          {(connectionStatus === "disconnected" || connectionStatus === "error") && (
            <div className="empty-state disconnected-state">
              <WifiOff size={32} />
              <p>Backend unavailable. Agent activity cannot be loaded.</p>
            </div>
          )}

          <div className="activity-list">
            {memories.slice(0, 10).map((memory, index) => {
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
                  <div className="activity-icon"><Bot size={16} /></div>
                  <div className="activity-main">
                    <p className="activity-title">{truncate(title, 80)}</p>
                    <p className="muted activity-meta">
                      {(agentName || agentId) ? `${agentName || agentId}` : "Unattributed"}
                      {createdAt ? ` · ${createdAt}` : ""}
                      {memory.sync_status === "failed" ? " · Sync failed" : memory.sync_status === "pending" ? " · Pending sync" : ""}
                    </p>
                  </div>
                  <ChevronRight size={16} className="card-chevron" aria-hidden="true" />
                </article>
              );
            })}
          </div>
        </section>
          </>
        )}

        {activeNav === "tasks" && (
          <section className="agent-activity-section" id="tasks">
            <div className="section-heading">
              <div>
                <h2>Agent Tasks</h2>
                <p>Lifecycle records for automatic knowledge capture. Only findings agents explicitly submit are captured as shared knowledge.</p>
              </div>
              <button className="secondary" onClick={loadTasks} disabled={connectionStatus !== "connected"}>
                <RefreshCw size={16} /> Refresh
              </button>
            </div>
            {tasks.length === 0 && connectionStatus === "connected" && (
              <div className="empty-state">
                <FileText size={32} />
                <p>No agent tasks yet. Tasks started through the SDK or task API will appear here.</p>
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
                      {task.agent_id} · {task.status}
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
              <p className="muted">{selectedTask.agent_id} · {selectedTask.status} · {selectedTask.task_ref}</p>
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
                      {r.existing_agent_id ? ` · existing memory by ${r.existing_agent_name || r.existing_agent_id}` : ""}
                      {r.sync_status ? ` · sync: ${r.sync_status}` : ""}
                    </li>
                  ))}
                </ul>
              )}
              <p className="muted">Raw reports are never stored on the task record; only these sanitized outcomes are retained.</p>
            </div>
          </div>
        )}

        {activeNav === "review" && (
          <section className="agent-activity-section" id="review">
            <div className="section-heading">
              <div>
                <h2>Review Queue</h2>
                <p>Administrator review of proposed relationships, contradictions, supersessions and consolidated summaries. Originals are always preserved; approval never deletes history.</p>
              </div>
              <button className="secondary" onClick={loadReview} disabled={connectionStatus !== "connected" || reviewBusy}>
                <RefreshCw size={16} /> Refresh
              </button>
            </div>

            <h3>Pending relationships ({reviewQueue.relationships.length})</h3>
            {reviewQueue.relationships.length === 0 && <p className="muted">Nothing awaiting review.</p>}
            <div className="activity-list">
              {reviewQueue.relationships.map((rel) => (
                <article key={rel.id} className="activity-item" style={{ cursor: "default" }}>
                  <div className="activity-icon"><Shield size={16} /></div>
                  <div className="activity-main">
                    <p className="activity-title">
                      {rel.relationship_type.replace(/_/g, " ")}: #{rel.source_memory_id} → #{rel.target_memory_id}
                    </p>
                    <p className="muted activity-meta">
                      {rel.source_memory?.title || ""} ↔ {rel.target_memory?.title || ""}
                      {rel.actor_label ? ` · recorded by ${rel.actor_label}` : ""}
                    </p>
                    {rel.explanation && <p className="muted activity-meta">{rel.explanation}</p>}
                    <div className="review-actions">
                      <button className="secondary" disabled={reviewBusy} onClick={() => handleReviewRelationship(rel.id, "approve")}>Approve</button>
                      <button className="secondary" disabled={reviewBusy} onClick={() => handleReviewRelationship(rel.id, "reject")}>Reject</button>
                      {rel.relationship_type === "contradicts" && (
                        <button className="secondary" disabled={reviewBusy} onClick={() => handleReviewRelationship(rel.id, "resolve")}>Mark resolved</button>
                      )}
                      {rel.source_memory_id && (
                        <button className="secondary" onClick={() => getMemory(rel.source_memory_id).then(setSelectedMemory).catch(() => {})}>Inspect source</button>
                      )}
                    </div>
                  </div>
                </article>
              ))}
            </div>

            <h3>Candidate consolidations ({reviewQueue.consolidations.length})</h3>
            {reviewQueue.consolidations.length === 0 && <p className="muted">No candidate consolidations.</p>}
            <div className="activity-list">
              {reviewQueue.consolidations.map((cons) => (
                <article key={cons.id} className="activity-item" style={{ cursor: "default" }}>
                  <div className="activity-icon"><Database size={16} /></div>
                  <div className="activity-main">
                    <p className="activity-title">{cons.title} <span className="status-badge">derived summary</span></p>
                    <p className="muted activity-meta">Sources: {(cons.source_memory_ids || []).join(", ")}{cons.actor_label ? ` · created by ${cons.actor_label}` : ""}</p>
                    <pre className="detail-text">{cons.summary}</pre>
                    <div className="review-actions">
                      <button className="secondary" disabled={reviewBusy} onClick={() => handleReviewConsolidation(cons.id, "approve")}>Publish</button>
                      <button className="secondary" disabled={reviewBusy} onClick={() => handleReviewConsolidation(cons.id, "reject")}>Reject</button>
                    </div>
                  </div>
                </article>
              ))}
            </div>

            {reviewQueue.stale_consolidations.length > 0 && (
              <>
                <h3>Stale consolidations ({reviewQueue.stale_consolidations.length})</h3>
                <p className="muted">A source memory changed, was superseded, or was deleted. Regenerate via the API/SDK before publishing.</p>
                <div className="activity-list">
                  {reviewQueue.stale_consolidations.map((cons) => (
                    <article key={cons.id} className="activity-item" style={{ cursor: "default" }}>
                      <div className="activity-icon"><AlertCircle size={16} /></div>
                      <div className="activity-main">
                        <p className="activity-title">{cons.title} <span className="status-badge lifecycle-conflicted">stale</span></p>
                        <p className="muted activity-meta">Sources: {(cons.source_memory_ids || []).join(", ")}</p>
                      </div>
                    </article>
                  ))}
                </div>
              </>
            )}
            </section>
        )}

        {activeNav === "reliability" && (
          <section className="page-section" id="reliability">
            <div className="section-header">
              <h2>Reliability Dashboard</h2>
              <button className="secondary" onClick={() => loadReliability()} disabled={reliabilityLoading}>
                <RefreshCw size={16} /> Refresh
              </button>
            </div>
            {reliabilityLoading && <p className="muted">Loading operational status...</p>}
            {reliabilityError && (
              <div className="error-banner">
                <AlertCircle size={16} /> Failed to load reliability status: {reliabilityError}
              </div>
            )}
            {!reliabilityLoading && !reliabilityError && reliability && (
              <>
                <div className="overview-grid">
                  <div className="overview-card">
                    <h3>Database</h3>
                    <p className="stat-value">{reliability.database}</p>
                  </div>
                  <div className="overview-card">
                    <h3>Geniffy</h3>
                    <p className="stat-value">{reliability.geniffy?.configured ? "Configured" : "Not configured"}</p>
                  </div>
                  <div className="overview-card">
                    <h3>Pending sync</h3>
                    <p className="stat-value">{reliability.memory_sync?.pending ?? 0}</p>
                    <p className="muted">Oldest pending: {reliability.memory_sync?.oldest_pending_age_seconds != null ? `${Math.round(reliability.memory_sync.oldest_pending_age_seconds)}s` : "—"}</p>
                  </div>
                  <div className="overview-card">
                    <h3>Failed sync</h3>
                    <p className="stat-value">{reliability.memory_sync?.failed ?? 0}</p>
                    <p className="muted">Synced: {reliability.memory_sync?.synced ?? 0}</p>
                  </div>
                  <div className="overview-card">
                    <h3>Background jobs</h3>
                    <p className="stat-value">{reliability.jobs?.pending ?? 0} pending</p>
                    <p className="muted">Running: {reliability.jobs?.running ?? 0} · Failed: {reliability.jobs?.failed ?? 0} · Completed: {reliability.jobs?.completed ?? 0}</p>
                  </div>
                </div>

                <div className="section-actions">
                  <button className="primary" onClick={handleRetryFailedSync} disabled={reliabilityBusy || !(reliability.memory_sync?.pending || reliability.memory_sync?.failed)}>
                    Retry failed sync
                  </button>
                </div>

                <h3>Failed background jobs</h3>
                {reliabilityJobs.length === 0 && <p className="muted">No failed jobs.</p>}
                <div className="activity-list">
                  {reliabilityJobs.map((job) => (
                    <article key={job.id} className="activity-item" style={{ cursor: "default" }}>
                      <div className="activity-icon"><AlertCircle size={16} /></div>
                      <div className="activity-main">
                        <p className="activity-title">Job #{job.id} · {job.job_type} <span className="status-badge lifecycle-conflicted">failed</span></p>
                        <p className="muted activity-meta">Attempts: {job.attempts}/{job.max_attempts}{job.dedupe_key ? ` · ${job.dedupe_key}` : ""}</p>
                        {job.last_error && <p className="muted activity-meta">Error: {job.last_error}</p>}
                        <div className="review-actions">
                          <button className="secondary" disabled={reliabilityBusy} onClick={() => handleRetryJob(job.id)}>Retry job</button>
                        </div>
                      </div>
                    </article>
                  ))}
                </div>

                <h3>Recent operational errors</h3>
                {(reliability.recent_errors || []).length === 0 && <p className="muted">No recent errors.</p>}
                <div className="activity-list">
                  {(reliability.recent_errors || []).map((err, idx) => (
                    <article key={`${err.kind}-${err.id}-${idx}`} className="activity-item" style={{ cursor: "default" }}>
                      <div className="activity-icon"><AlertCircle size={16} /></div>
                      <div className="activity-main">
                        <p className="activity-title">{err.kind === "job" ? `Job #${err.id} (${err.job_type})` : `Memory #${err.memory_id} sync failed`}</p>
                        {err.error && <p className="muted activity-meta">{err.error}</p>}
                      </div>
                    </article>
                  ))}
                </div>
              </>
            )}
          </section>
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
                  <Users size={16} /> All Workspaces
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

        {/* Workspaces List */}
        {activeNav === "workspaces" && (
          <section className="workspaces-section" id="workspaces">
            <div className="section-header">
              <h2>My Workspaces</h2>
              <button className="primary" onClick={() => { setShowWorkspaceCreate(true); }}>
                <Plus size={18} /> Create Workspace
              </button>
            </div>
            <div className="workspaces-grid">
              {workspaces.map((ws) => (
                <article key={ws.workspace_id} className="workspace-card" onClick={() => handleWorkspaceSelect(ws)}>
                  <div className="workspace-card-header">
                    <h3>{ws.name}</h3>
                    <span className="workspace-status">{ws.status}</span>
                  </div>
                  <p className="workspace-desc">{ws.description || "No description"}</p>
                  <div className="workspace-meta">
                    <span>Your role: {ws.user_role}</span>
                  </div>
                  <button className="secondary workspace-enter" onClick={(e) => { e.stopPropagation(); handleWorkspaceSelect(ws); }}>
                    Enter Workspace
                  </button>
                </article>
              ))}
              {workspaces.length === 0 && (
                <div className="empty-state">
                  <p>No workspaces yet. Create one to start collaborating.</p>
                </div>
              )}
            </div>
          </section>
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
                <div className="form-group">
                  <label htmlFor="memory-agent">Agent (optional)</label>
                  <select
                    id="memory-agent"
                    value={formAgentId}
                    onChange={(e) => setFormAgentId(e.target.value)}
                    disabled={isCreating}
                  >
                    <option value="">Unattributed</option>
                    {agents.map((agent) => (
                      <option key={agent.agent_id} value={agent.agent_id}>
                        {agent.name} ({agent.agent_id})
                      </option>
                    ))}
                  </select>
                  <span className="form-hint">
                    Saved memories are shared: any registered agent can retrieve them, with attribution.
                  </span>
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
              {createSuccess && (
                <div className="success-banner">
                  <CheckCircle size={16} />
                  <span>Memory saved successfully!</span>
                </div>
              )}
            </div>
          </div>
        )}

        {showWorkspaceCreate && (
          <div className="modal-overlay" onClick={() => setShowWorkspaceCreate(false)}>
            <div className="modal" onClick={(e) => e.stopPropagation()}>
              <div className="modal-header">
                <h2>Create Workspace</h2>
                <button className="modal-close" onClick={() => setShowWorkspaceCreate(false)} aria-label="Close modal">
                  <X size={20} />
                </button>
              </div>
              <form onSubmit={async (e) => {
                e.preventDefault();
                setWorkspaceBusy(true);
                try {
                  const ws = await createWorkspace(newWorkspace.name, newWorkspace.description);
                  setWorkspaces([...workspaces, ws]);
                  setShowWorkspaceCreate(false);
                  setNewWorkspace({ name: "", description: "" });
                  handleWorkspaceSelect(ws);
                } catch (err) {
                  alert("Failed to create workspace: " + err.message);
                } finally {
                  setWorkspaceBusy(false);
                }
              }}>
                <div className="form-group">
                  <label htmlFor="workspace-name">Name <span className="required">*</span></label>
                  <input
                    id="workspace-name"
                    type="text"
                    value={newWorkspace.name}
                    onChange={(e) => setNewWorkspace({ ...newWorkspace, name: e.target.value })}
                    placeholder="Workspace name"
                    maxLength={200}
                    required
                    disabled={workspaceBusy}
                  />
                </div>
                <div className="form-group">
                  <label htmlFor="workspace-description">Description</label>
                  <textarea
                    id="workspace-description"
                    value={newWorkspace.description}
                    onChange={(e) => setNewWorkspace({ ...newWorkspace, description: e.target.value })}
                    placeholder="Optional description"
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
                        Create Workspace
                      </>
                    )}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {showAgentModal && (
          <AddAgentModal onClose={() => setShowAgentModal(false)} onCreate={handleAgentCreate} />
        )}

        {selectedMemory && (
          <MemoryDetailModal memory={selectedMemory} onClose={handleCloseDetail} onChanged={refreshMemories} />
        )}

        {selectedAgent && (
          <AgentDetailModal
            agent={selectedAgent}
            onClose={handleCloseAgentDetail}
            onUpdate={handleAgentUpdate}
            onDeactivate={handleAgentDeactivate}
            isAdmin={isAdmin}
          />
        )}
      </main>
    </div>
  );
}

export default App;