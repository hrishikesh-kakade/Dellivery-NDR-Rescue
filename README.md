# Dellivery NDR resolution agent

Phase 2: TMS integration and reliability (no chat agent yet). Cases are ingested from the
TMS; writes are exactly-once, verified by GET, and survive crashes and lost responses.

See `docs/architecture.md`, `docs/discovery.md`,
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
alembic upgrade head
uvicorn app.main:app
pytest                          # database tests need TEST_DATABASE_URL
ruff check .
```
`TEST_DATABASE_URL` must point at a separate, empty database: the tests wipe it.
