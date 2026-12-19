import { useState, useEffect } from "react";
import { LayoutDashboard, Bot, Activity, Database, 
History, Users, RefreshCw, Workflow } from "lucide-react";
import AgentParticipants from "./AgentParticipants";
import CollaborationChat from "./CollaborationChat";
import HandoffPanel from "./HandoffPanel";
import SharedMemories from "./SharedMemories";
import DecisionPanel from "./DecisionPanel";
import OrchestrationPanel from "./OrchestrationPanel";

export default function CollaborationDashboard({
  workspace,
  messages = [],
  messagesTotal = 0,
  messagesOffset = 0,
  handoffs = [],
  memories = [],
  decisions = [],
  error,
  busy,
  newMessage,
  recipient,
  messageType,
  newHandoff,
  sending,
  creatingHandoff,
  onSetNewMessage,
  onSetRecipient,
  onSetMessageType,
  onSetNewHandoff,
  onSendMessage,
  onCreateHandoff,
  onUpdateHandoff,
  onSaveMemory,
  onRecordDecision,
  onLoadMoreMessages,
  onRefresh,
}) {
  const [activeSection, setActiveSection] = useState("overview");

  const sections = [
    { id: "overview", label: "Overview", icon: <LayoutDashboard size={16} /> },
    { id: "conversation", label: "Conversation", icon: <Activity size={16} /> },
    { id: "participants", label: "AI Participants", icon: <Bot size={16} /> },
    { id: "handoffs", label: "Handoffs", icon: <History size={16} /> },
    { id: "memories", label: "Shared Memories", icon: <Database size={16} /> },
    { id: "decisions", label: "Decisions", icon: <Users size={16} /> },
    { id: "orchestration", label: "Orchestration", icon: <Workflow size={16} /> },
  ];

  const pendingCount = handoffs.filter((h) => h.status === "pending").length;
  const completedCount = handoffs.filter((h) => h.status === "completed").length;

  const handleRefresh = () => {
    if (onRefresh) onRefresh();
  };

  return (
    <section className="collab-dashboard">
      <header className="dashboard-header">
        <div className="dashboard-brand">
          <LayoutDashboard size={26} />
          <div>
            <h1>AI Collaboration</h1>
            <p className="workspace-sub">
              {workspace?.name || "No workspace selected"} &bull; TeamBrain AI Collaboration Bridge
            </p>
          </div>
        </div>
        <div className="dashboard-actions">
          <button
            type="button"
            className="secondary refresh-btn"
            onClick={handleRefresh}
            aria-label="Refresh collaboration data"
          >
            <RefreshCw size={16} /> Refresh
          </button>
        </div>
      </header>

      <div className="dashboard-explanation">
        <p>
          TeamBrain AI Collaboration Bridge lets humans and AI agents (ChatGPT,
          Claude) share conversations, delegate tasks via handoffs, save shared
          project memories, and record human-approved decisions&mdash;all within
          the selected workspace.
        </p>
      </div>

      <div className="dashboard-summary">
        <div className="summary-card">
          <h3>AI Participants</h3>
          <p className="summary-value">{workspace?.members?.length || 0}</p>
          <p className="summary-label">registered agents and humans</p>
        </div>
        <div className="summary-card">
          <h3>Messages</h3>
          <p className="summary-value">{messagesTotal}</p>
          <p className="summary-label">total collaboration messages</p>
        </div>
        <div className="summary-card">
          <h3>Pending Handoffs</h3>
          <p className="summary-value">{pendingCount}</p>
          <p className="summary-label">awaiting agent action</p>
        </div>
        <div className="summary-card">
          <h3>Completed Handoffs</h3>
          <p className="summary-value">{completedCount}</p>
          <p className="summary-label">finished tasks</p>
        </div>
        <div className="summary-card">
          <h3>Shared Memories</h3>
          <p className="summary-value">{memories.length}</p>
          <p className="summary-label">explicitly saved memories</p>
        </div>
      </div>

      <nav className="dashboard-nav">
        {sections.map((section) => (
          <button
            key={section.id}
            type="button"
            className={`nav-btn ${activeSection === section.id ? "active" : ""}`}
            onClick={() => setActiveSection(section.id)}
            aria-pressed={activeSection === section.id}
          >
            {section.icon}
            <span>{section.label}</span>
          </button>
        ))}
      </nav>

      <div className="dashboard-content">
        {activeSection === "overview" && (
          <div className="overview-grid">
            <div className="overview-col wide">
              <CollaborationChat
                messages={messages}
                total={messagesTotal}
                offset={messagesOffset}
                error={error}
                busy={busy}
                newMessage={newMessage}
                recipient={recipient}
                messageType={messageType}
                onSetNewMessage={onSetNewMessage}
                onSetRecipient={onSetRecipient}
                onSetMessageType={onSetMessageType}
                onSendMessage={onSendMessage}
                onLoadMoreMessages={onLoadMoreMessages}
                onRefresh={onRefresh}
                workspace={workspace}
              />
            </div>
            <div className="overview-col narrow">
              <HandoffPanel
                handoffs={handoffs}
                error={error}
                busy={busy}
                onUpdate={onUpdateHandoff}
                workspace={workspace}
                canUpdate={false}
              />
            </div>
          </div>
        )}
        {activeSection === "conversation" && (
          <CollaborationChat
            messages={messages}
            total={messagesTotal}
            offset={messagesOffset}
            error={error}
            busy={busy}
            newMessage={newMessage}
            recipient={recipient}
            messageType={messageType}
            onSetNewMessage={onSetNewMessage}
            onSetRecipient={onSetRecipient}
            onSetMessageType={onSetMessageType}
            onSendMessage={onSendMessage}
            onLoadMoreMessages={onLoadMoreMessages}
            onRefresh={onRefresh}
            workspace={workspace}
          />
        )}
        {activeSection === "participants" && (
          <AgentParticipants
            members={workspace?.members || []}
            error={error}
            busy={busy}
          />
        )}
        {activeSection === "handoffs" && (
          <HandoffPanel
            handoffs={handoffs}
            error={error}
            busy={busy}
            onUpdate={onUpdateHandoff}
            workspace={workspace}
            canUpdate={false}
          />
        )}
        {activeSection === "memories" && (
          <SharedMemories
            memories={memories}
            error={error}
            busy={busy}
            onSaveMemory={onSaveMemory}
            workspace={workspace}
            onRefresh={onRefresh}
          />
        )}
        {activeSection === "decisions" && (
          <DecisionPanel
            decisions={decisions}
            error={error}
            busy={busy}
            onRecordDecision={onRecordDecision}
            workspace={workspace}
            onRefresh={onRefresh}
          />
        )}
        {activeSection === "orchestration" && (
          <OrchestrationPanel workspace={workspace} />
        )}
      </div>
    </section>
  );
}
