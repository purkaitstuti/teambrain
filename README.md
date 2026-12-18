# TeamBrain

One Project. Multiple Agents. One Collective Memory.

TeamBrain is an open-source shared memory platform
for human developers and AI coding agents.

## Features

- Shared project memory
- Failed debugging attempt tracking
- Architectural decision history
- Cross-agent context retrieval
- Project knowledge dashboard

## Technology

- React
- FastAPI
- Geniffy
- MCP
- Python agent SDK (`sdk/`)

## Agent integration

External AI agents connect over HTTP or the stdlib-only Python SDK in
`sdk/teambrain_client.py`, authenticating with per-agent API keys issued
by an administrator (SHA-256 hashes stored; plaintext shown once). See
[docs/agent-integration.md](docs/agent-integration.md)
and the runnable two-agent example in `examples/two_agent_workflow.py`.

## Two ways to collaborate (read this first)

TeamBrain supports two distinct collaboration models. Normal day-to-day
collaboration uses **A**; **B** is an optional, separately-billed advanced
feature.

**A. Connect your own ChatGPT/Claude account through MCP (primary, no provider keys).**
You connect your existing ChatGPT and Claude clients to TeamBrain using the
built-in MCP OAuth 2.1 + PKCE flow (add a custom MCP server / connector in
your AI client and authorize it). Your AI client then uses your own account
and subscription — TeamBrain never sees or stores your ChatGPT/Claude
password, API key, or provider session cookie. TeamBrain only mediates
shared memory, messages, and handoffs using the authenticated MCP identity
and your workspace permissions. No OpenAI/Anthropic API key is required.

**B. Optional server-side orchestration (advanced, provider keys required).**
TeamBrain can also drive AI-to-AI runs autonomously by calling OpenAI and
Anthropic APIs directly from the server. This uses your own provider API
keys, is billed separately by those providers, and is disabled by default.
Enable it only when you want automated orchestration with
`AI_ORCHESTRATION_ENABLED=true` plus `OPENAI_API_KEY` / `ANTHROPIC_API_KEY`.
It is not needed for normal collaboration.

See [docs/architecture.md](docs/architecture.md) for the details.

## Development

Frontend:
cd frontend
npm install
npm run dev

Backend:
cd backend
python -m venv .venv
pip install -r requirements.txt
uvicorn app.main:app --reload

## Project Status

Under development.
