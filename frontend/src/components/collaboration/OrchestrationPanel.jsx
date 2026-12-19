import { useState, useEffect, useCallback } from "react";
import { Play, Pause, X, CheckCircle, AlertCircle, 
Loader2, Bot, Activity, Database, Clock, ArrowRight, Settings, RefreshCw } from "lucide-react";
import {
  startCollaborationRun,
  listCollaborationRuns,
  getCollaborationRun,
  assignCollaborationTask,
  invokeCollaborationTask,
  deliverCollaborationResult,
  requestCollaborationReview,
  advanceCollaborationStage,
  completeCollaborationRun,
  pauseCollaborationRun,
  cancelCollaborationRun,
  recordCollaborationUsage,
} from "../../services/api";
import OrchestrationStart from "./OrchestrationStart";
import OrchestrationRunStatus from "./OrchestrationRunStatus";
import OrchestrationTimeline from "./OrchestrationTimeline";
import OrchestrationUsage from "./OrchestrationUsage";
import OrchestrationControls from "./OrchestrationControls";
import OrchestrationResults from "./OrchestrationResults";

export default function OrchestrationPanel({ workspace }) {
  const [runs, setRuns] = useState([]);
  const [currentRunId, setCurrentRunId] = useState(null);
  const [currentRun, setCurrentRun] = useState(null);
  const [assignments, setAssignments] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [activeView, setActiveView] = useState("runs"); // runs | run-detail
  const [startForm, setStartForm] = useState({ title: "", description: "", maxTurns: 6, humanApproval: false });

  const loadRuns = useCallback(async () => {
    if (!workspace) return;
    setLoading(true);
    setError(null);
    try {
      const data = await listCollaborationRuns({ workspace_id: String(workspace.id) });
      setRuns(data.runs || []);
    } catch (err) {
      setError(err.message || "Failed to load collaboration runs.");
    } finally {
      setLoading(false);
    }
  }, [workspace]);

  useEffect(() => {
    loadRuns();
  }, [workspace, loadRuns]);

  const handleStartRun = async (e) => {
    e.preventDefault();
    if (!workspace) return;
    setBusy(true);
    setError(null);
    try {
      const run = await startCollaborationRun({
        workspace_id: workspace.id,
        title: startForm.title.trim(),
        description: startForm.description.trim(),
        max_turns: startForm.maxTurns,
        human_approval_required: startForm.humanApproval,
      });
      setRuns([run, ...runs]);
      setCurrentRunId(run.run_id);
      setActiveView("run-detail");
      setStartForm({ title: "", description: "", maxTurns: 6, humanApproval: false });
      await loadCurrentRun();
    } catch (err) {
      setError(err.message || "Failed to start collaboration run.");
    } finally {
      setBusy(false);
    }
  };

  const loadCurrentRun = useCallback(async () => {
    if (!currentRunId) return;
    setLoading(true);
    setError(null);
    try {
      const run = await getCollaborationRun(currentRunId);
      setCurrentRun(run);
      // Assignments are fetched via run detail in a future endpoint; for now
      // derive from the run record. Keep assignments empty until a dedicated
      // list endpoint exists; the timeline shows run-level state.
      setAssignments([]);
    } catch (err) {
      setError(err.message || "Failed to load run details.");
    } finally {
      setLoading(false);
    }
  }, [currentRunId]);

  useEffect(() => {
    loadCurrentRun();
  }, [currentRunId, loadCurrentRun]);

  const handleAssignTask = async (body) => {
    if (!currentRunId) return;
    setBusy(true);
    setError(null);
    try {
      const assignment = await assignCollaborationTask(currentRunId, body);
      setAssignments([assignment, ...assignments]);
      setCurrentRun({ ...currentRun, current_turn: (currentRun?.current_turn || 0) + 1 });
      await loadCurrentRun();
    } catch (err) {
      setError(err.message || "Failed to assign task.");
    } finally {
      setBusy(false);
    }
  };

  const handleInvokeTask = async (assignmentId) => {
    if (!currentRunId) return;
    setBusy(true);
    setError(null);
    try {
      const result = await invokeCollaborationTask(currentRunId, assignmentId);
      setAssignments(assignments.map((a) =>
        a.id === assignmentId ? { ...a, status: result.status, result_text: result.result_text, finish_reason: result.finish_reason, usage: result.usage } : a
      ));
      await loadCurrentRun();
    } catch (err) {
      setError(err.message || "Failed to invoke provider.");
    } finally {
      setBusy(false);
    }
  };

  const handleDeliverResult = async (assignmentId, body) => {
    if (!currentRunId) return;
    setBusy(true);
    setError(null);
    try {
      const result = await deliverCollaborationResult(assignmentId, body);
      setAssignments(assignments.map((a) =>
        a.id === assignmentId ? { ...a, status: result.status, result_text: result.result_text, finish_reason: result.finish_reason } : a
      ));
      await loadCurrentRun();
    } catch (err) {
      setError(err.message || "Failed to deliver result.");
    } finally {
      setBusy(false);
    }
  };

  const handleRequestReview = async (body) => {
    if (!currentRunId) return;
    setBusy(true);
    setError(null);
    try {
      const assignment = await requestCollaborationReview(currentRunId, body);
      setAssignments([assignment, ...assignments]);
      await loadCurrentRun();
    } catch (err) {
      setError(err.message || "Failed to request review.");
    } finally {
      setBusy(false);
    }
  };

  const handleAdvanceStage = async (nextStage) => {
    if (!currentRunId) return;
    setBusy(true);
    setError(null);
    try {
      const run = await advanceCollaborationStage(currentRunId, { next_stage: nextStage });
      setCurrentRun(run);
      await loadCurrentRun();
    } catch (err) {
      setError(err.message || "Failed to advance stage.");
    } finally {
      setBusy(false);
    }
  };

  const handleCompleteRun = async () => {
    if (!currentRunId) return;
    setBusy(true);
    setError(null);
    try {
      const run = await completeCollaborationRun(currentRunId);
      setCurrentRun(run);
      setRuns(runs.map((r) => r.run_id === run.run_id ? run : r));
      await loadCurrentRun();
    } catch (err) {
      setError(err.message || "Failed to complete run.");
    } finally {
      setBusy(false);
    }
  };

  const handlePauseRun = async () => {
    if (!currentRunId) return;
    setBusy(true);
    setError(null);
    try {
      const run = await pauseCollaborationRun(currentRunId);
      setCurrentRun(run);
      setRuns(runs.map((r) => r.run_id === run.run_id ? run : r));
      await loadCurrentRun();
    } catch (err) {
      setError(err.message || "Failed to pause run.");
    } finally {
      setBusy(false);
    }
  };

  const handleCancelRun = async () => {
    if (!currentRunId) return;
    setBusy(true);
    setError(null);
    try {
      const run = await cancelCollaborationRun(currentRunId);
      setCurrentRun(run);
      setRuns(runs.map((r) => r.run_id === run.run_id ? run : r));
      await loadCurrentRun();
    } catch (err) {
      setError(err.message || "Failed to cancel run.");
    } finally {
      setBusy(false);
    }
  };

  const handleRecordUsage = async (body) => {
    if (!currentRunId) return;
    setBusy(true);
    setError(null);
    try {
      const run = await recordCollaborationUsage(currentRunId, body);
      setCurrentRun(run);
      await loadCurrentRun();
    } catch (err) {
      setError(err.message || "Failed to record usage.");
    } finally {
      setBusy(false);
    }
  };

  const isTerminal = currentRun && ["completed", "failed", "cancelled"].includes(currentRun.status);

  return (
    <section className="orchestration-panel">
      <header className="dashboard-header">
        <div className="dashboard-brand">
          <Activity size={26} />
          <div>
            <h1>AI Orchestration <span className="optional-tag">Optional / Advanced</span></h1>
            <p className="workspace-sub">
              {workspace?.name || "No workspace selected"} &bull; Server-side provider orchestration (separate billing)
            </p>
          </div>
        </div>
        <div className="dashboard-actions">
          <button
            type="button"
            className="secondary refresh-btn"
            onClick={loadRuns}
            aria-label="Refresh runs"
            disabled={loading}
          >
            <RefreshCw size={16} /> Refresh
          </button>
        </div>
      </header>

      {error && (
        <div className="error-banner inline">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      )}

      {activeView === "runs" && (
        <>
          <div className="dashboard-explanation">
            <p>
              <strong>Optional / advanced.</strong> This feature drives AI-to-AI runs
              by calling OpenAI and Anthropic provider APIs directly from the server
              using your own provider API keys (billed separately by those providers).
              It is disabled by default (<code>AI_ORCHESTRATION_ENABLED</code>).
              For normal collaboration, connect your own ChatGPT/Claude account to
              TeamBrain via MCP OAuth 2.1 + PKCE &mdash; that path needs no provider keys.
            </p>
            <p className="muted">
              TeamBrain orchestrates ChatGPT (OpenAI) and Claude (Anthropic)
              through their provider APIs. Start a collaboration run, assign
              tasks to agents, invoke providers, review results, save memories,
              and gate completion behind human approval&mdash;without manually
              switching between AI conversations.
            </p>
          </div>

          <div className="orchestration-runs">
            <h2>Collaboration Runs</h2>
            <div className="toolbar">
              <button
                type="button"
                className="primary"
                onClick={() => setActiveView("start")}
                disabled={busy || loading}
              >
                <Play size={16} /> Start Collaboration Run
              </button>
            </div>
            {loading && (
              <div className="loading"><Loader2 size={20} className="spin" /> Loading runs...</div>
            )}
            {!loading && runs.length === 0 && (
              <p className="muted">No collaboration runs yet. Start one above to begin orchestrating AI agents.</p>
            )}
            {!loading && runs.length > 0 && (
              <div className="run-list">
                {runs.map((run) => (
                  <div key={run.id} className={`run-item ${currentRunId === run.run_id ? "active" : ""}`} onClick={() => setCurrentRunId(run.run_id)}>
                    <div className="run-item-main">
                      <div className="run-item-title">{run.title}</div>
                      <div className="run-item-meta">
                        <span className={`status-badge status-${run.status}`}>{run.status}</span>
                        <span className="meta-item"><Clock size={12} /> {run.stage}</span>
                        <span className="meta-item">Turn {run.current_turn}/{run.max_turns}</span>
                        {run.human_approval_required && <span className="meta-item approval-tag">Approval Required</span>}
                      </div>
                    </div>
                    <div className="run-item-actions">
                      {currentRunId !== run.run_id && (
                        <button type="button" className="secondary" onClick={(e) => { e.stopPropagation(); setCurrentRunId(run.run_id); }}>
                          View
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      )}

      {activeView === "start" && (
        <OrchestrationStart
          workspace={workspace}
          onStart={handleStartRun}
          onCancel={() => setActiveView("runs")}
          busy={busy}
          form={startForm}
          onSetForm={(k, v) => setStartForm({ ...startForm, [k]: v })}
        />
      )}

      {activeView === "run-detail" && currentRun && (
        <>
          <div className="toolbar">
            <button type="button" className="secondary" onClick={() => setActiveView("runs")}>
              <ArrowRight size={16} /> Back to Runs
            </button>
          </div>
          <OrchestrationRunStatus
            run={currentRun}
            onStageChange={handleAdvanceStage}
            busy={busy}
          />
          <OrchestrationTimeline
            run={currentRun}
            assignments={assignments}
            onInvoke={handleInvokeTask}
            onDeliver={handleDeliverResult}
            onRequestReview={handleRequestReview}
            busy={busy}
          />
          <OrchestrationUsage
            run={currentRun}
            onRecord={handleRecordUsage}
            busy={busy}
          />
          <OrchestrationControls
            run={currentRun}
            isTerminal={isTerminal}
            onComplete={handleCompleteRun}
            onPause={handlePauseRun}
            onCancel={handleCancelRun}
            busy={busy}
          />
          <OrchestrationResults
            run={currentRun}
            assignments={assignments}
          />
        </>
      )}
    </section>
  );
}
