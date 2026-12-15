"""Two independent agents exchanging knowledge through the standardized
TeamBrain interface (SDK, plain HTTP underneath - no AI provider involved).

Authentication: each agent acts with its own API key issued by a
TeamBrain administrator. Provide an administrator session token via
``TEAMBRAIN_ADMIN_TOKEN`` and this example registers two fresh agents
(unique IDs per run) and captures their one-time keys; alternatively set
``TEAMBRAIN_ALPHA_AGENT_ID`` / ``TEAMBRAIN_ALPHA_API_KEY`` and
``TEAMBRAIN_BETA_AGENT_ID`` / ``TEAMBRAIN_BETA_API_KEY`` for pre-issued
agents. Against a backend running with
``TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV=1`` it also works with no keys
(local development only).

Usage:
    TEAMBRAIN_ADMIN_TOKEN=... python examples/two_agent_workflow.py

Flow:
  1. Agent Alpha registers, receives a task, retrieves context (other agents'
     knowledge first), "does the task", saves its finding.
  2. Agent Beta registers, receives a related task, retrieves context BEFORE
     starting and reuses Alpha's finding (attribution intact), then saves its
     own complementary finding.
  3. Agent Alpha searches shared memory and retrieves Beta's finding.
"""

import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sdk"))

from teambrain_client import TeamBrainClient, TeamBrainError  # noqa: E402

BASE_URL = os.environ.get("TEAMBRAIN_BASE_URL", "http://127.0.0.1:8000")


def agent_client(api_key):
    return TeamBrainClient(BASE_URL, timeout=60, api_key=api_key)


def provision_agents():
    """Return ((alpha_id, alpha_client), (beta_id, beta_client), run_suffix)."""
    admin_token = os.environ.get("TEAMBRAIN_ADMIN_TOKEN")
    if admin_token:
        admin = TeamBrainClient(BASE_URL, timeout=60, admin_token=admin_token)
        suffix = uuid.uuid4().hex[:8]
        alpha_id = f"example-agent-alpha-{suffix}"
        beta_id = f"example-agent-beta-{suffix}"
        alpha_key = admin.register_agent_with_key(alpha_id, "Alpha Agent")["api_key"]
        beta_key = admin.register_agent_with_key(beta_id, "Beta Agent")["api_key"]
        print("Registered two agents with administrator-issued API keys (keys not printed).")
        return (alpha_id, agent_client(alpha_key)), (beta_id, agent_client(beta_key)), suffix

    alpha_key = os.environ.get("TEAMBRAIN_ALPHA_API_KEY")
    beta_key = os.environ.get("TEAMBRAIN_BETA_API_KEY")
    if alpha_key and beta_key:
        alpha_id = os.environ.get("TEAMBRAIN_ALPHA_AGENT_ID", "example-agent-alpha")
        beta_id = os.environ.get("TEAMBRAIN_BETA_AGENT_ID", "example-agent-beta")
        return (alpha_id, agent_client(alpha_key)), (beta_id, agent_client(beta_key)), uuid.uuid4().hex[:8]

    raise SystemExit(
        "No credentials configured. Set TEAMBRAIN_ADMIN_TOKEN (administrator "
        "session token) or TEAMBRAIN_ALPHA_API_KEY/TEAMBRAIN_BETA_API_KEY "
        "with their agent IDs. Against a local dev backend started with "
        "TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV=1, set ALLOW_DEV_EXAMPLE=1 to "
        "run unauthenticated."
    )


def provision_dev_agents():
    client = TeamBrainClient(BASE_URL, timeout=60)
    suffix = uuid.uuid4().hex[:8]
    alpha_id = f"example-agent-alpha-{suffix}"
    beta_id = f"example-agent-beta-{suffix}"
    for agent_id, name in ((alpha_id, "Alpha Agent"), (beta_id, "Beta Agent")):
        try:
            client.register_agent(agent_id, name, "ai")
        except TeamBrainError:
            pass
    print("WARNING: running unauthenticated against a dev-mode backend.")
    return (alpha_id, client), (beta_id, client), suffix


def main():
    if os.environ.get("TEAMBRAIN_ADMIN_TOKEN") or os.environ.get("TEAMBRAIN_ALPHA_API_KEY"):
        (alpha_id, alpha_client), (beta_id, beta_client), run_suffix = provision_agents()
    elif os.environ.get("ALLOW_DEV_EXAMPLE") == "1":
        (alpha_id, alpha_client), (beta_id, beta_client), run_suffix = provision_dev_agents()
    else:
        (alpha_id, alpha_client), (beta_id, beta_client), run_suffix = provision_agents()
    print(f"Agents: {alpha_id}, {beta_id}")

    hex32 = uuid.uuid4().hex
    run_tokens = " ".join(hex32[i:i + 4] for i in range(0, 32, 4))

    # --- Agent Alpha: start task -> context -> work -> complete (capture) --
    alpha_task = "Investigate why the harbor lighthouse keeper rota swaps keep failing"
    started = alpha_client.start_task(alpha_id, alpha_task, project="example")
    alpha_ref = started["task"]["task_ref"]
    print(f"\nAlpha started task {alpha_ref}; context memories: {len(started['memories'])}")

    alpha_finding = (
        "Harbor lighthouse keeper rota swaps failed because Tuesday handover notes were "
        "kept in a paper logbook; moving the rota handover to a shared digital log fixed it. "
        f"During verification run {run_suffix} the north pier crew confirmed the digital "
        f"handover checklist was completed before every Tuesday swap window opened. "
        f"Run marker tokens: {run_tokens}."
    )
    progress = alpha_client.report_progress(alpha_id, alpha_ref,
        reusable_findings=[{"content": alpha_finding, "title": "Rota handover root cause", "category": "detail"}])
    completed = alpha_client.complete_task(alpha_id, alpha_ref,
        discoveries=["Tuesday handover notes in a paper logbook caused missed rota swaps at the harbor"],
        lessons_learned=[f"Shared digital handover logs prevented every missed Tuesday swap in verification run {run_suffix}; marker tokens {run_tokens}"])
    print(f"Alpha capture: progress={progress['capture_summary']} complete={completed['capture_summary']}")
    assert (progress["capture_summary"]["saved"] + progress["capture_summary"]["related"] +
            completed["capture_summary"]["saved"] + completed["capture_summary"]["related"]) >= 1

    # --- Agent Beta: related task -> context FIRST -> work -> complete ----
    beta_task = "Plan harbor lighthouse keeper rota coverage for the storm season"
    context = beta_client.start_task(beta_id, beta_task, project="example",
                                     description="harbor lighthouse keeper rota storm season coverage",
                                     limit=15)
    beta_ref = context["task"]["task_ref"]
    attributed = [m for m in context["memories"] if m.get("agent_id") == alpha_id]
    assert attributed, "Beta did not retrieve Alpha's knowledge before starting its task"
    print(f"\nBeta retrieved Alpha's knowledge before its task (attributed to {attributed[0]['agent_name']}):")
    print(f"  {attributed[0]['text'][:120]}...")

    beta_finding = (
        "For storm-season coverage of the harbor lighthouse keeper rota, pair the keeper "
        "with the assistant keeper on Tuesdays, reusing the shared digital handover log. "
        f"Verification run {run_suffix} also scheduled extra assistant-keeper shifts "
        f"whenever gale warnings closed the north pier approach road. Run marker tokens: {run_tokens}."
    )
    beta_done = beta_client.complete_task(beta_id, beta_ref, decisions=[
        {"content": beta_finding, "title": "Storm-season rota coverage plan", "category": "plan"}])
    print(f"Beta capture: {beta_done['capture_summary']}")
    assert beta_done["capture_summary"]["saved"] + beta_done["capture_summary"]["related"] >= 1

    # --- Agent Alpha searches and finds Beta's contribution -------------
    results = alpha_client.search_memories(alpha_id, "harbor lighthouse keeper rota storm season coverage", limit=15)
    from_beta = [r for r in results if r.get("agent_id") == beta_id]
    assert from_beta, "Alpha did not retrieve Beta's knowledge via search"
    print(f"\nAlpha retrieved Beta's knowledge via search (attributed to {from_beta[0]['agent_name']}):")
    print(f"  {from_beta[0]['text'][:120]}...")

    print("\nPASS: two independent agents exchanged knowledge through the standardized TeamBrain interface.")


if __name__ == "__main__":
    main()
