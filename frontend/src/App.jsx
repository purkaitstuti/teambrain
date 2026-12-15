import { useState, useEffect, useRef } from "react";
import {
  Brain, Database, GitBranch, History,
  Search, Plus, Activity, Bot, Loader2,
  AlertCircle, CheckCircle, X,
  Send, RefreshCw, Wifi, WifiOff,
  ChevronRight, Clock, FileText, Tag,
  Copy, ExternalLink, Edit, Trash2, Save, Eye,
  Users, UserPlus, UserCheck, UserX, Shield,
  BadgeCheck, BadgeX, Settings, ArrowRightLeft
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
          {agent.created_at && (
            <span className="agent-created">Registered {formatTimestamp(agent.created_at)}</span>
          )}
        </div>
      </div>
      <ChevronRight size={18} className="card-chevron" />
    </article>
  );
}

function AgentDetailModal({ agent, onClose, onUpdate, onDeactivate }) {
  const [isEditing, setIsEditing] = useState(false);
  const [editName, setEditName] = useState(agent.name);
  const [editType, setEditType] = useState(agent.type);
  const [editDescription, setEditDescription] = useState(agent.description || "");
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState(null);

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

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!formData.agent_id.trim() || !formData.name.trim()) return;

    setIsCreating(true);
    setError(null);
    try {
      await createAgent(formData.agent_id, formData.name, formData.type, formData.description);
      onCreate();
      onClose();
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
          <div className="modal-actions">
            <button
              type="button"
              className="secondary"
              onClick={onClose}
              disabled={isCreating}
            >
              Cancel
            </button>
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

  const [connectionStatus, setConnectionStatus] = useState("checking");
  const [healthChecked, setHealthChecked] = useState(false);

  const [contextQuestion, setContextQuestion] = useState("");
  const [contextResult, setContextResult] = useState(null);
  const [isGettingContext, setIsGettingContext] = useState(false);
  const [contextError, setContextError] = useState(null);

  const [selectedMemory, setSelectedMemory] = useState(null);

  const [agents, setAgents] = useState([]);
  const [selectedAgent, setSelectedAgent] = useState(null);
  const [showAgentModal, setShowAgentModal] = useState(false);
  const [agentsLoaded, setAgentsLoaded] = useState(false);

  const [activeNav, setActiveNav] = useState("overview");
  const [failedMemories, setFailedMemories] = useState([]);

  const searchTimeoutRef = useRef(null);
  const abortControllerRef = useRef(null);

  const connectionStatusRef = useRef("checking");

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

  const handleNav = (view) => {
    setActiveNav(view);
    if (view === "failed-fixes") loadFailedFixes();
    document.querySelector(".main")?.scrollTo({ top: 0 });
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
      const created = await createMemory(formText.trim(), formTitle.trim() || null);
      setCreateSuccess(true);
      setFormTitle("");
      setFormText("");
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

    try {
      const data = await getContext(contextQuestion.trim());
      setContextResult(data.context);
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
    "agents": "AGENTS",
  };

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
        <button type="button" className={`nav ${activeNav === "agents" ? "active" : ""}`} onClick={() => handleNav("agents")}><Users /> Agents</button>

        <div className="sidebar-bottom">
          {getConnectionIndicator()}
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
              <pre>{typeof contextResult === "string" ? contextResult : JSON.stringify(contextResult, null, 2)}</pre>
              <button
                className="secondary"
                onClick={() => { setContextResult(null); setContextQuestion(""); }}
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
          />
        )}
      </main>
    </div>
  );
}

export default App;