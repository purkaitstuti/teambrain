import AgentLogo from "../AgentLogo";
import { Clock, Activity, Play, Pause, RefreshCw, CheckCircle2 } from "lucide-react";

const STAGE_LABELS = {
  planning: "Planning",
  execution: "Execution",
  review: "Review",
  memory_save: "Memory Save",
  human_approval: "Human Approval",
  completed: "Completed",
};

const STATUS_LABELS = {
  pending: "Pending",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
  paused: "Paused",
};

export default function OrchestrationRunStatus({ run, onStageChange, busy }) {
  const canAdvance = run.stage !== "completed" && !["completed", "failed", "cancelled"].includes(run.status);

  const nextStages = {
    planning: ["execution", "human_approval"],
    execution: ["review", "memory_save"],
    review: ["execution", "memory_save", "human_approval"],
    memory_save: ["human_approval", "completed"],
    human_approval: ["memory_save", "completed"],
  }[run.stage] || [];

  return (
    <div className="orchestration-card">
      <div className="card-header">
        <h2>Live Run Status</h2>
        <p className="muted">Current stage, turn counter, and run health.</p>
      </div>
      <div className="status-grid">
        <div className="status-card">
          <div className="status-label">Status</div>
          <div className={`status-value status-${run.status}`}>{STATUS_LABELS[run.status] || run.status}</div>
        </div>
        <div className="status-card">
          <div className="status-label">Stage</div>
          <div className="status-value">{STAGE_LABELS[run.stage] || run.stage}</div>
        </div>
        <div className="status-card">
          <div className="status-label">Turn</div>
          <div className="status-value">{run.current_turn} / {run.max_turns}</div>
        </div>
        <div className="status-card">
          <div className="status-label">Current Agent</div>
          <div className="status-value">{(run.current_agent || run.current_agent_id) && <AgentLogo platform={run.current_agent?.platform} agentId={run.current_agent_id} />}{run.current_agent?.name || run.current_agent_id || "\u2014"}</div>
        </div>
      </div>

      <div className="stage-progress">
        <div className="stage-label">Workflow Stage</div>
        <div className="stage-timeline">
          {["planning", "execution", "review", "memory_save", "human_approval", "completed"].map((stage) => {
            const isActive = run.stage === stage;
            const isDone = ["planning", "execution", "review", "memory_save", "human_approval", "completed"]
              .indexOf(stage) <= ["planning", "execution", "review", "memory_save", "human_approval", "completed"].indexOf(run.stage);
            return (
              <div key={stage} className={`stage-step ${isActive ? "active" : ""} ${isDone ? "done" : ""}`} title={STAGE_LABELS[stage]}>
                <div className="step-marker">{isActive ? <Play size={12} /> : isDone ? <CheckCircle2 /> : <Clock size={12} />}</div>
                <div className="step-label">{STAGE_LABELS[stage]}</div>
              </div>
            );
          })}
        </div>
      </div>

      {canAdvance && nextStages.length > 0 && (
        <div className="stage-actions">
          <label>Advance to:</label>
          <div className="stage-btns">
            {nextStages.map((s) => (
              <button
                key={s}
                type="button"
                className="secondary stage-btn"
                onClick={() => onStageChange(s)}
                disabled={busy}
              >
                {STAGE_LABELS[s]}
              </button>
            ))}
          </div>
        </div>
      )}

      {run.human_approval_required && !run.human_approved && (
        <div className="approval-banner">
          <Clock size={14} />
          <span>Human approval is required before this run can be completed.</span>
        </div>
      )}
    </div>
  );
}
