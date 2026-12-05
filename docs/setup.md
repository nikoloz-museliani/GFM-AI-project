# Local setup

## Prerequisites

- Python 3.11 or newer
- Node.js 20 or newer
- PowerShell on Windows (the helper scripts are PowerShell)
- Docker only if using the optional PostgreSQL service

The quick demo uses SQLite and does not need Docker, an LLM key, or TBC
credentials. It uses mock payment only.

## Start locally on Windows

From the `family-ai` directory, install backend dependencies if needed and start
the two processes in separate PowerShell windows:

```powershell
python -m venv ..\.venv
..\.venv\Scripts\python -m pip install -r backend\requirements.txt
.\scripts\run-backend.ps1
```

```powershell
cd frontend
npm install
cd ..
.\scripts\run-frontend.ps1
```

Open `http://localhost:3000`. The API health check is
`http://127.0.0.1:8000/health`. The frontend uses `BACKEND_URL` and defaults to
`http://127.0.0.1:8000`.

If the backend does not seed a fresh SQLite database at startup, use the owner
account seeded for the demo and run `scripts/reset-demo.ps1` while the API is up.
Reset drops the current demo records; do not point it at a database with data you
need to keep.

## Optional PostgreSQL

The included Compose file starts only a local database; it does not start the API
or frontend. From the repository directory:

```powershell
docker compose up -d db
$env:DATABASE_URL = 'postgresql+psycopg://family_ai:family_ai_local_only@localhost:5432/family_ai'
```

Then start the API in the same shell so it inherits `DATABASE_URL`. The app uses
SQLAlchemy `create_all`; there are no Alembic migrations. PostgreSQL setup is
provided but is not claimed as verified until run in the target environment.

## Optional integrations

Set `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` in `.env` to enable the
OpenAI-compatible planner. Keep them empty to use the deterministic planner. The
LLM path has not been verified against a live provider in this repository.

TBC Checkout remains disabled by default. Enable it only with official merchant
sandbox onboarding details and credentials. Do not substitute production
credentials. See [API integrations](api-integrations.md).

## Helper commands

- `scripts/run-backend.ps1` — start FastAPI on loopback port 8000.
- `scripts/run-frontend.ps1` — start Next.js dev server on port 3000.
- `scripts/reset-demo.ps1` — reset demo state via the owner-only API.
- `scripts/verify.ps1` — run backend pytest; `-BuildFrontend` also runs the
  frontend production build.
