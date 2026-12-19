import { Bot, Activity, AlertCircle, Loader2, ArrowRight, CheckCircle2 } from "lucide-react";

const PROVIDER_ICONS = {
  openai: <Bot size={14} />,
  anthropic: <ArrowRight size={14} />,
};

export default function OrchestrationTimeline({ run, assignments, onInvoke, onDeliver, onRequestReview, busy }) {
  const items = assignments || [];

  return (
    <div className="orchestration-card">
      <div className="card-header">
        <h2>Agent Task Timeline</h2>
        <p className="muted">Individual agent tasks, provider invocations, and results.</p>
      </div>

      {items.length === 0 && (
        <div className="empty-state">
          <Activity size={24} />
          <p>No agent tasks yet. Assign a task to begin execution.</p>
        </div>
      )}

      {items.length > 0 && (
        <div className="timeline-list">
          {items.map((a) => {
            const isDone = a.status === "completed" || a.status === "failed";
            const providerIcon = PROVIDER_ICONS[a.provider_name] || <Bot size={14} />;
            return (
              <div key={a.id} className={`timeline-item ${a.status}`}>
                <div className="timeline-header">
                  <div className="timeline-agent">{providerIcon} {a.agent_name || a.agent_id}</div>
                  <div className="timeline-provider">{a.provider_name}</div>
                  <div className={`timeline-status status-${a.status}`}>{a.status}</div>
                </div>
                <div className="timeline-prompt">{a.task_prompt}</div>
                {a.system_prompt && (
                  <div className="timeline-system">System: {a.system_prompt}</div>
                )}
                {a.result_text && (
                  <div className="timeline-result">
                    <strong>Result:</strong> {a.result_text}
                  </div>
                )}
                {a.finish_reason && (
                  <div className="timeline-meta">
                    <span className="meta-item">Finish: {a.finish_reason}</span>
                    <span className="meta-item">Turn {a.turn_number}</span>
                    {a.usage && typeof a.usage === "object" && (
                      <span className="meta-item">
                        {a.usage.total_tokens ?? 0} tokens
                      </span>
                    )}
                  </div>
                )}
                {a.error_message && (
                  <div className="timeline-error">
                    <AlertCircle size={14} /> {a.error_message}
                  </div>
                )}
                <div className="timeline-actions">
                  {!isDone && (
                    <>
                      <button
                        type="button"
                        className="secondary invoke-btn"
                        onClick={() => onInvoke(a.id)}
                        disabled={busy || a.status === "running"}
                      >
                        {a.status === "running" ? <><Loader2 size={14} className="spin" /> Invoking...</> : <><Play size={14} /> Invoke Provider</>}
                      </button>
                      <button
                        type="button"
                        className="secondary deliver-btn"
                        onClick={() => {
                          const text = window.prompt("Enter the agent's result text:");
                          if (text !== null) {
                            onDeliver(a.id, { result_text: text.trim(), finish_reason: undefined });
                          }
                        }}
                        disabled={busy}
                      >
                        Deliver Result
                      </button>
                    </>
                  )}
                  {isDone && (
                    <button type="button" className="secondary request-review-btn" onClick={() => onRequestReview({
                      reviewer_agent_id: a.agent_id,
                      review_prompt: `Please review the following result from ${a.agent_name || a.agent_id} (${a.provider_name}):\n\n${a.result_text || "(no text)"}`,
                    })} disabled={busy}>
                      <CheckCircle2 size={14} /> Request Review
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
