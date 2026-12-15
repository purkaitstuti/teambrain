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
