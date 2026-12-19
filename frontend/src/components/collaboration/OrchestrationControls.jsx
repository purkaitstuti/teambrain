import { Pause, Play, X, CheckCircle2, AlertCircle, Loader2 } from "lucide-react";

export default function OrchestrationControls({ run, isTerminal, onComplete, onPause, onCancel, busy }) {
  const canComplete = run.stage === "completed" || run.stage === "human_approval" || run.stage === "memory_save";
  const isRunning = run.status === "running" || run.status === "pending";

  return (
    <div className="orchestration-card">
      <div className="card-header">
        <h2>Run Controls</h2>
        <p className="muted">Pause, cancel, or complete the collaboration run.</p>
      </div>
      <div className="control-grid">
        {isRunning && !isTerminal && (
          <>
            <button
              type="button"
              className="secondary pause-btn"
              onClick={onPause}
              disabled={busy}
            >
              {busy ? <><Loader2 size={16} className="spin" /> Pausing...</> : <><Pause size={16} /> Pause Run</>}
            </button>
            <button
              type="button"
              className="danger cancel-btn"
              onClick={onCancel}
              disabled={busy}
            >
              {busy ? <><Loader2 size={16} className="spin" /> Cancelling...</> : <><X size={16} /> Cancel Run</>}
            </button>
          </>
        )}
        {!isTerminal && canComplete && (
          <button
            type="button"
            className="primary complete-btn"
            onClick={onComplete}
            disabled={busy}
          >
            {busy ? <><Loader2 size={16} className="spin" /> Completing...</> : <><CheckCircle2 size={16} /> Complete Run</>}
          </button>
        )}
        {!isTerminal && !canComplete && (
          <button type="button" className="secondary complete-btn" disabled>
            <AlertCircle size={16} /> Complete Not Available
          </button>
        )}
      </div>

      {isTerminal && (
        <div className="terminal-badge">
          <CheckCircle2 size={16} />
          <span>Run is {run.status}. No further actions available.</span>
        </div>
      )}

      {run.human_approval_required && !run.human_approved && !isTerminal && (
        <div className="approval-hint">
          <AlertCircle size={14} />
          <span>Human approval required. Completion is gated until a human approves.</span>
        </div>
      )}
    </div>
  );
}
