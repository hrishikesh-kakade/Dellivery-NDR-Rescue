# Dellivery NDR resolution agent

Phase 1: design and skeleton. See `docs/architecture.md`, `docs/discovery.md`,
`docs/sandbox-findings.md`, `docs/deploy.md`.

## Run locally
With Docker: `docker compose up --build`, then open http://localhost:8000.

Without Docker (Python 3.11+, Node 22, a Postgres you can reach):
```
cd frontend && npm ci && npm run build && cd ..
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows; on macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
set DATABASE_URL=...            # PowerShell: $env:DATABASE_URL="..."
uvicorn app.main:app
pytest
```
