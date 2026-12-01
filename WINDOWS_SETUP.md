# Windows setup

## Docker Desktop

Install Git and Docker Desktop with its WSL2 backend. Start Docker Desktop in Linux container mode. In PowerShell, run:

```powershell
git clone https://github.com/ayushchandrapatel7051/BlockWeave.git
Set-Location BlockWeave
docker compose version
docker compose up -d --build
docker compose ps
Invoke-RestMethod http://localhost:8000/health
```

Open [AXIOM](http://localhost:3000) and the [Knowledge Base](http://localhost:3000/knowledge). Compose requires v2.24 or newer. The repository uses Git attributes to check out Docker shell scripts with LF line endings.

To enable live traces, copy the example file with `Copy-Item backend/.env.example backend/.env`, set the needed API keys, then recreate the backend with `docker compose up -d backend`.

## WSL2 development

Install a WSL2 Linux distribution, then install Python 3.11 and Node.js 22 within it. Clone into the Linux home directory when running Python and Next.js inside WSL. Follow the [Linux setup commands](SETUP.md#start-uvicorn-and-nextjs). Enable Docker Desktop's integration for your distribution if using containerized databases. Use WSL2 or full Docker for the Spark pipeline on Windows.

## Native PowerShell

Install Python 3.11 with the Windows Python launcher and Node.js 22. For native PostgreSQL, start the PostgreSQL service and create the [application user and database](SETUP.md#native-development). Alternatively run `docker compose up -d postgres neo4j redis` from the root and keep the database defaults in the example configuration.

In the backend terminal, from the repository root:

```powershell
Set-Location backend
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# For native PostgreSQL, edit DATABASE_URL before running migrations.
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.alembic_preflight
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m scripts.seed_vasp_db
.\.venv\Scripts\python.exe -m uvicorn src.api.main:app --reload --host 127.0.0.1 --port 8000
```

In a second PowerShell terminal, from the repository root:

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

The explicit Python path and `npm.cmd` work without changing PowerShell's execution policy. Use `Invoke-RestMethod http://localhost:8000/health` to verify the API and visit [http://localhost:3000](http://localhost:3000).

## Troubleshooting

- Check `docker compose logs backend` if the frontend is waiting for the backend. Confirm that PostgreSQL and Uvicorn can use their configured ports.
- If Docker reports `^M` or a bad interpreter on an older checkout, run `git check-attr eol -- backend/docker-entrypoint.sh`. Use a fresh checkout with the repository's LF attributes, then rebuild the image.
- If PowerShell can reach the API but the browser cannot, check the browser-facing endpoint and exact CORS origin. See [setup troubleshooting](SETUP.md#verify-and-troubleshoot).
