import AgentLogo from "../AgentLogo";
export default function OrchestrationResults({ run, assignments }) {
  const completedAssignments = (assignments || []).filter((a) => a.status === "completed");
  const resultText = run.result_summary || "";

  return (
    <div className="orchestration-card">
      <div className="card-header">
        <h2>Results</h2>
        <p className="muted">Final run outcome and saved results.</p>
      </div>

      {run.result_summary && (
        <div className="result-summary">
          <h3>Result Summary</h3>
          <pre className="result-text">{run.result_summary}</pre>
        </div>
      )}

      {run.result_memory_id && (
        <div className="result-memory">
          <h3>Saved Memory</h3>
          <p>Result saved to shared project memory #{run.result_memory_id}.</p>
        </div>
      )}

      {completedAssignments.length > 0 && (
        <div className="completed-tasks">
          <h3>Completed Agent Tasks ({completedAssignments.length})</h3>
          <div className="task-list">
            {completedAssignments.map((a) => (
              <div key={a.id} className="completed-task">
                <div className="task-agent"><AgentLogo platform={a.provider_name} agentId={a.agent_id} />{a.agent_name || a.agent_id}</div>
                <div className="task-provider">{a.provider_name}</div>
                <div className="task-result">{a.result_text || "(no text)"}</div>
                {a.usage && typeof a.usage === "object" && (
                  <div className="task-usage">
                    {a.usage.total_tokens ?? 0} tokens &bull; finish: {a.finish_reason || "\u2014"}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {!run.result_summary && completedAssignments.length === 0 && (
        <div className="empty-state">
          <p>No results yet. Complete the run to see the final outcome.</p>
        </div>
      )}
    </div>
  );
}
