# Quick start

## Docker

Install and start Docker Engine or Docker Desktop with Compose v2.24 or newer.

```bash
git clone https://github.com/ayushchandrapatel7051/BlockWeave.git
cd BlockWeave
docker compose up -d --build
docker compose ps
```

Open [AXIOM](http://localhost:3000), then check the [Knowledge Base](http://localhost:3000/knowledge) and the [sample graph](http://localhost:3000/graph?demo=1). The backend migrates PostgreSQL and loads the bundled provider wallet labels on startup. [API health](http://localhost:8000/health)

To enable live Ethereum analysis, copy `backend/.env.example` to `backend/.env`, set `ETHERSCAN_API_KEY`, and run `docker compose up -d backend` again. Save a completed analysis as a case to open it in the VASP Map.

## Other methods

Use [SETUP.md](SETUP.md) for local Uvicorn and Next.js with native or containerized databases. Use [WINDOWS_SETUP.md](WINDOWS_SETUP.md) for Docker Desktop, WSL2, and native PowerShell commands.
