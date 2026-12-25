import AgentLogo from "../AgentLogo";
import { useState, useEffect, useCallback } from "react";
import { Search, Filter, Loader2, AlertCircle, RefreshCw, Save, Lock, Bot, UserCheck, Tag, X } from "lucide-react";
import { formatTimestamp } from "./formatTimestamp";

export default function SharedMemories({
  memories = [],
  error,
  busy,
  onSaveMemory,
  workspace,
  onRefresh,
}) {
  const [searchQuery, setSearchQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [showSaveForm, setShowSaveForm] = useState(false);
  const [newMemory, setNewMemory] = useState({ content: "", title: "", category: "", visibility: "shared" });

  const categories = [...new Set(memories.map((m) => m.kind || m.metadata?.category).filter(Boolean))];

  const filtered = memories.filter((m) => {
    const text = ((m.title || "") + " " + (m.text || m.content || "") + " " + (m.about || "")).toLowerCase();
    if (searchQuery && !text.includes(searchQuery.toLowerCase())) return false;
    const cat = m.kind || m.metadata?.category || "";
    if (categoryFilter && cat !== categoryFilter) return false;
    return true;
  });

  const handleSave = async (e) => {
    e.preventDefault();
    if (!newMemory.content.trim()) return;
    await onSaveMemory(
      newMemory.content.trim(),
      newMemory.title.trim() || undefined,
      newMemory.category.trim() || undefined,
      newMemory.visibility
    );
    setNewMemory({ content: "", title: "", category: "", visibility: "shared" });
    setShowSaveForm(false);
  };

  if (busy) {
    return (
      <section className="collab-panel collab-empty">
        <Loader2 size={24} className="spin" />
        <p className="muted">Loading shared memories&hellip;</p>
      </section>
    );
  }

  if (error) {
    return (
      <section className="collab-panel collab-empty">
        <AlertCircle size={16} />
        <p className="muted">Unable to load memories: {error}</p>
        <button type="button" className="secondary retry-btn" onClick={onRefresh} aria-label="Retry">
          <RefreshCw size={14} /> Retry
        </button>
      </section>
    );
  }

  return (
    <section className="collab-panel collab-memories">
      <div className="panel-header">
        <h2 className="panel-title">Shared Project Memories</h2>
        <p className="panel-sub">
          Memories explicitly saved for this workspace and visible to both AI agents.
          Saving is explicit&mdash;not every conversation becomes memory.
        </p>
      </div>

      <div className="memories-controls">
        <div className="search-box">
          <Search size={16} />
          <input
            type="text"
            placeholder="Search memories&hellip;"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            aria-label="Search memories"
          />
        </div>
        {categories.length > 0 && (
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            aria-label="Filter by category"
          >
            <option value="">All categories</option>
            {categories.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>
        )}
        <button
          type="button"
          className="secondary"
          onClick={() => setShowSaveForm(!showSaveForm)}
          aria-label={showSaveForm ? "Hide save form" : "Save memory"}
        >
          {showSaveForm ? <X size={14} /> : <Save size={14} />}
          {showSaveForm ? " Hide" : " Save Memory"}
        </button>
      </div>

      {showSaveForm && (
        <form className="save-memory-form" onSubmit={handleSave}>
          <div className="form-group">
            <label>Memory Content <span className="required">*</span></label>
            <textarea
              value={newMemory.content}
              onChange={(e) => setNewMemory({ ...newMemory, content: e.target.value })}
              rows={4}
              placeholder="What insight should be saved as shared project memory?"
              required
            />
          </div>
          <div className="form-row">
            <div className="form-group">
              <label>Title (optional)</label>
              <input
                type="text"
                value={newMemory.title}
                onChange={(e) => setNewMemory({ ...newMemory, title: e.target.value })}
                placeholder="e.g., Caching Decision"
              />
            </div>
            <div className="form-group">
              <label>Category (optional)</label>
              <input
                type="text"
                value={newMemory.category}
                onChange={(e) => setNewMemory({ ...newMemory, category: e.target.value })}
                placeholder="e.g., decision, architecture"
              />
            </div>
          </div>
          <div className="form-group">
            <label>Visibility</label>
            <select
              value={newMemory.visibility}
              onChange={(e) => setNewMemory({ ...newMemory, visibility: e.target.value })}
            >
              <option value="shared">Shared (visible to AI agents)</option>
              <option value="private">Private (human only)</option>
            </select>
          </div>
          <div className="form-actions">
            <button type="button" className="secondary" onClick={() => setShowSaveForm(false)}>
              Cancel
            </button>
            <button type="submit" className="primary" disabled={!newMemory.content.trim()}>
              <Save size={16} /> Save as Shared Memory
            </button>
          </div>
        </form>
      )}

      {filtered.length === 0 && !busy && !error && (
        <div className="empty-state">
          <p>{memories.length === 0 ? "No shared memories in this workspace yet." : "No shared memories match your filters."}</p>
          <p className="muted">
            Use "Save Memory" above to explicitly save a collaboration insight as
            shared project memory.
          </p>
        </div>
      )}

      <div className="memory-list">
        {filtered.map((m) => {
          const metadata = m.metadata || {};
          const title = m.title || m.name || m.about || "Untitled Memory";
          const content = m.text || m.content || m.description || "";
          const createdAt = formatTimestamp(m.created_at || m.createdAt || m.timestamp);
          const visibility = m.visibility || metadata.visibility || "shared";
          const agentId = m.labels?.agent_id || m.agent_id || metadata?.agent_id;
          const agentName = m.labels?.agent_name || m.agent_name || metadata?.agent_name;
          const agentPlatform = m.agent_platform || metadata?.platform;
          const humanName = m.human_name || metadata?.human_name;
          const kind = m.kind || metadata?.category;
          const memoryId = m.db_id || m.id;

          return (
            <article key={memoryId} className="memory-item">
              <div className="memory-item-header">
                <h4 className="memory-item-title">{title}</h4>
                <span className={`visibility-badge ${visibility === "private" ? "visibility-private" : "visibility-shared"}`}>
                  {visibility === "private" ? <Lock size={11} /> : <Bot size={11} />}
                  {visibility}
                </span>
              </div>
              <p className="memory-item-preview">{truncate(content, 200)}</p>
              <div className="memory-item-meta">
                {createdAt && (
                  <span className="meta-item">
                    <span className="meta-label">Created</span>
                    <span className="meta-value">{createdAt}</span>
                  </span>
                )}
                {(agentName || agentId) && (
                  <span className="meta-item agent-badge">
                    <AgentLogo platform={m.agent_platform} agentId={agentId} />
                    {agentName || agentId}
                    {agentPlatform && <span className="platform-tag">{agentPlatform}</span>}
                  </span>
                )}
                {humanName && (
                  <span className="meta-item human-badge">
                    <UserCheck size={11} /> {humanName}
                  </span>
                )}
                {kind && (
                  <span className="meta-item kind-badge">
                    <Tag size={11} /> {kind}
                  </span>
                )}
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}

function truncate(text, maxLength) {
  if (!text) return "";
  if (text.length <= maxLength) return text;
  return text.slice(0, maxLength).trim() + "…";
}
