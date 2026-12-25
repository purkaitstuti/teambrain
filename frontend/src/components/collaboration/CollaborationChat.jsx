import AgentLogo from "../AgentLogo";
import { useState, useEffect, useCallback, useRef } from "react";
import { Send, RefreshCw, Loader2, X, AlertCircle, ChevronDown } from "lucide-react";
import CollaborationMessage from "./CollaborationMessage";

export default function CollaborationChat({
  messages = [],
  total = 0,
  offset = 0,
  error,
  busy,
  newMessage,
  recipient,
  messageType,
  onSetNewMessage,
  onSetRecipient,
  onSetMessageType,
  onSendMessage,
  onLoadMoreMessages,
  onRefresh,
  workspace,
}) {
  const [isSending, setIsSending] = useState(false);
  const [localError, setLocalError] = useState(null);
  const messagesEndRef = useRef(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  const handleSend = async (e) => {
    e.preventDefault();
    if (!newMessage.trim()) return;
    setLocalError(null);
    setIsSending(true);
    try {
      await onSendMessage(e);
    } catch (err) {
      setLocalError(err.message || "Failed to send message.");
    } finally {
      setIsSending(false);
    }
  };

  const handleLoadMore = async () => {
    if (onLoadMoreMessages) await onLoadMoreMessages();
  };

  const handleRetry = () => {
    setLocalError(null);
    if (onRefresh) onRefresh();
  };

  const messageTypes = [
    { value: "message", label: "Message" },
    { value: "review_request", label: "Review Request" },
    { value: "handoff_request", label: "Handoff Request" },
    { value: "task_assignment", label: "Task Assignment" },
  ];

  const agentMembers = (workspace?.members || []).filter(
    (m) => m.identity && m.identity.kind === "agent" && m.identity.agent_id
  );
  const recipientOptions = [
    { value: "", label: "Broadcast to workspace" },
    ...agentMembers.map((m) => ({
      value: m.identity.agent_id,
      label: m.identity.name
        ? `${m.identity.name} (${m.identity.platform || m.identity.agent_id})`
        : m.identity.agent_id,
    })),
  ];

  if (busy) {
    return (
      <section className="collab-panel collab-empty">
        <Loader2 size={24} className="spin" />
        <p className="muted">Loading conversation&hellip;</p>
      </section>
    );
  }

  return (
    <section className="collab-panel collab-chat">
      <div className="chat-header">
        <h2 className="panel-title">Shared Conversation</h2>
        <p className="panel-sub">
          Messages between humans and AI agents in "{workspace?.name || "this workspace"}".
          Delivery status reflects backend state only.
        </p>
      </div>

      {error && (
        <div className="error-banner inline">
          <AlertCircle size={16} />
          <span>{error}</span>
          <button type="button" className="secondary retry-btn" onClick={handleRetry} aria-label="Retry">
            <RefreshCw size={14} /> Retry
          </button>
        </div>
      )}

      {localError && (
        <div className="error-banner inline">
          <AlertCircle size={16} />
          <span>{localError}</span>
        </div>
      )}

      <div className="messages-container" ref={messagesEndRef}>
        {messages.length === 0 && !busy && !error && !localError && (
          <div className="empty-state">
            <p>No messages yet. Start the conversation below.</p>
          </div>
        )}
        {messages.map((msg) => (
          <CollaborationMessage key={msg.id} message={msg} />
        ))}
        {messages.length > 0 && messages.length < total && (
          <button
            type="button"
            className="load-more-btn secondary"
            onClick={handleLoadMore}
            disabled={busy}
          >
            {busy ? (
              <>
                <Loader2 size={14} className="spin" /> Loading older messages…
              </>
            ) : (
              <>
                <ChevronDown size={14} /> Show older messages
              </>
            )}
          </button>
        )}
        {messages.length > 0 && messages.length >= total && (
          <p className="muted">No more messages.</p>
        )}
      </div>

      <form className="chat-send-form" onSubmit={handleSend}>
        <div className="send-controls">
          {recipient && <AgentLogo agentId={recipient} platform={agentMembers.find(m => m.identity.agent_id === recipient)?.identity.platform} />}
          <select
            value={recipient}
            onChange={(e) => onSetRecipient(e.target.value)}
            disabled={isSending}
            aria-label="Recipient"
          >
            {recipientOptions.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <select
            value={messageType}
            onChange={(e) => onSetMessageType(e.target.value)}
            disabled={isSending}
            aria-label="Message type"
          >
            {messageTypes.map((opt) => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
        </div>
        <div className="send-input">
          <textarea
            value={newMessage}
            onChange={(e) => onSetNewMessage(e.target.value)}
            placeholder="Type a message to share with the workspace or a specific AI agent&hellip;"
            rows={2}
            disabled={isSending}
            required
            maxLength={10000}
          />
          <button
            type="submit"
            className="primary send-btn"
            disabled={isSending || !newMessage.trim()}
          >
            {isSending ? (
              <>
                <Loader2 size={16} className="spin" /> Sending…
              </>
            ) : (
              <>
                <Send size={18} /> Send
              </>
            )}
          </button>
        </div>
        <p className="send-hint">
          Messages are stored with delivery status from the backend. Sending to an AI
          agent does not automatically wake that agent.
        </p>
      </form>
    </section>
  );
}
