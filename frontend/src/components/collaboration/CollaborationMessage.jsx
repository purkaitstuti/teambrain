import AgentLogo from "../AgentLogo";
import { User, Activity, Clock, Send, Lock, Check } from "lucide-react";
import { formatTimestamp } from "./formatTimestamp";

export default function CollaborationMessage({ message }) {
  const author = message.author || {};
  const recipient = message.recipient || {};
  const createdAt = formatTimestamp(message.created_at);
  const readAt = formatTimestamp(message.read_at);
  const isAgent = author.kind === "agent";
  const isOwn = author.kind === "human" && author.user_id;
  const deliveryStatus = message.delivery_status || "sent";
  const messageType = message.message_type || "message";
  const hasRecipient = Boolean(recipient.agent_id);

  const typeLabels = {
    message: "Message",
    handoff_request: "Handoff Request",
    task_assignment: "Task Assignment",
    review_request: "Review Request",
    review_response: "Review Response",
    decision_proposal: "Decision Proposal",
    decision_update: "Decision Update",
  };

  const statusLabels = {
    sent: "Sent",
    delivered: "Delivered",
    read: "Read",
  };

  return (
    <article
      className={`collab-message ${isOwn ? "message-own" : "message-theirs"} ${messageType}`}
      role="listitem"
    >
      <div className="message-header">
        <div className="message-author">
          {isAgent ? <AgentLogo platform={author.platform} agentId={author.agent_id} /> : <User size={14} />}
          <span className="author-name">{author.name || author.user_id || author.agent_id || "Unknown"}</span>
          {author.platform && (
            <span className="platform-tag">{author.platform}</span>
          )}
          <span className="type-tag">{typeLabels[messageType] || messageType}</span>
        </div>
        <div className="message-meta">
          {createdAt && <span className="time"><Clock size={11} /> {createdAt}</span>}
          {hasRecipient && (
            <span className="recipient-tag">
              <Activity size={11} /> to <AgentLogo platform={recipient.platform} agentId={recipient.agent_id} />{recipient.name || recipient.agent_id}
            </span>
          )}
        </div>
      </div>

      <div className="message-body">
        <p className="message-content">{message.content}</p>
      </div>

      <div className="message-footer">
        <div className="delivery-status">
          <span className={`status status-${deliveryStatus}`} title={statusLabels[deliveryStatus] || deliveryStatus}>
            {deliveryStatus === "read" ? <Check size={12} /> : <Send size={12} />}
            {statusLabels[deliveryStatus] || deliveryStatus}
            {deliveryStatus === "read" && readAt && <span className="read-time">({readAt})</span>}
          </span>
          {message.referenced_memory_id && (
            <span className="ref-tag">
              <Lock size={11} /> Memory #{message.referenced_memory_id}
            </span>
          )}
          {message.referenced_task_id && (
            <span className="ref-tag">
              <Activity size={11} /> Task #{message.referenced_task_id}
            </span>
          )}
        </div>
      </div>
    </article>
  );
}
