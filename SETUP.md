# BlockWeave setup

Use the repository root for Docker commands. Use `backend/` for Python commands and `frontend/` for npm commands. The [Windows guide](WINDOWS_SETUP.md) has PowerShell equivalents.

```bash
git clone https://github.com/ayushchandrapatel7051/BlockWeave.git
cd BlockWeave
```

## Choose an installation method

| Method | What to install locally | What starts the application |
| --- | --- | --- |
| Full Docker | Docker Engine or Docker Desktop with Compose v2.24+ | Compose starts all services |
| Hybrid development | Docker, Python 3.11.x, Node.js 22 | Compose starts data services. Run Uvicorn and Next.js on the host |
| Native development | Python 3.11.x, Node.js 22, PostgreSQL 15+ | Start services on the host, then run Uvicorn and Next.js |

Java 17 is required to run PySpark on the host. The Docker image includes Java and uses Python 3.11 with Spark 3.5.3 for both the driver and workers. Redis and Neo4j provide optional cache and graph services in native development.

## Full Docker

1. Start Docker and confirm that `docker compose version` and `docker info` succeed.
2. For live analysis, copy `backend/.env.example` to `backend/.env` and fill in the API keys you use. A fresh clone can start without this file.
3. Build and start from the repository root.

   ```bash
   docker compose up -d --build
   docker compose ps
   docker compose logs -f backend
   ```

Uvicorn starts after Alembic migrations and registry seeding finish. The frontend waits for the backend health check. Use `docker compose down` to stop services while retaining their named volumes.

The Hadoop 3.3.6 image uses Linux amd64. For the full stack on an ARM host, enable amd64 emulation in Docker. The hybrid data services can run without the Hadoop containers.

### Full-stack service URLs

| Service | Default address |
| --- | --- |
| AXIOM | [localhost:3000](http://localhost:3000) |
| FastAPI / Swagger | [localhost:8000/docs](http://localhost:8000/docs) |
| Neo4j Browser | [localhost:7474](http://localhost:7474) |
| Hadoop NameNode | [localhost:9870](http://localhost:9870) |
| Spark Master | [localhost:8080](http://localhost:8080) |

PostgreSQL, Neo4j Bolt, and Redis publish ports 5432, 7687, and 6379. Stop any native instances using the same ports before starting the matching containers. Allow several gigabytes of memory and disk for Hadoop, Spark, database images, and build layers.

## Hybrid development

Start the three database services from the repository root.

```bash
docker compose up -d postgres neo4j redis
docker compose exec postgres pg_isready -U postgres -d blockchain_intelligence
```

Then follow the [Uvicorn and Next.js instructions](#start-uvicorn-and-nextjs). The copied backend configuration already matches these database credentials. The host backend uses Spark in local mode by default. Use full Docker for the standalone Spark and WebHDFS stack.

## Native development

Install and start PostgreSQL 15 or newer. In `psql` as a PostgreSQL administrator, create the local application role and database. On Linux with peer authentication, `sudo -u postgres psql` usually opens the administrator session. On macOS use the administrator created by your PostgreSQL installation.

```sql
CREATE ROLE blockweave LOGIN PASSWORD 'local-only-password';
CREATE DATABASE blockchain_intelligence OWNER blockweave;
```

After copying `backend/.env.example`, set the connection string to match the role you created.

```dotenv
DATABASE_URL=postgresql://blockweave:local-only-password@localhost:5432/blockchain_intelligence
```

Use URL encoding for password characters with a special meaning in URLs. To enable Neo4j enrichment, run Neo4j Community 5, set the password, and use its default `neo4j` database in `backend/.env`. To enable caching, start Redis 7 and set `REDIS_URL`. The standard local ports and variable names are in the example file.

## Start Uvicorn and Next.js

These commands use Bash on Linux, macOS, or WSL2. Install Python 3.11 and Node.js 22 first. In the backend terminal, run the following from the repository root.

```bash
cd backend
cp -n .env.example .env
# For a native database, set DATABASE_URL in .env before running migrations.
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m scripts.alembic_preflight
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m scripts.seed_vasp_db
.venv/bin/python -m uvicorn src.api.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal at the repository root, run the frontend.

```bash
cd frontend
npm ci
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). If your API uses a different address, copy `frontend/.env.example` to `frontend/.env.local`, set `NEXT_PUBLIC_API_URL`, and restart Next.js. When changing the frontend origin, add it to the JSON array `CORS_ORIGINS` in `backend/.env` and restart Uvicorn. Use the browser-facing API URL, such as `http://localhost:8000`, even when the backend runs in Docker.

### Live blockchain data and Spark

- Set `ETHERSCAN_API_KEY` for live Ethereum traces. The Ethereum Graph launcher and Overview use Ethereum mainnet.
- Set `BLOCKCYPHER_API_KEY` or `TRONGRID_API_KEY` if using the corresponding Bitcoin or TRON API. Sample views, provider wallet lookup, and the sample Spark dataset work with blank blockchain keys.
- For local Spark, install Java 17, set `JAVA_HOME` to that installation, and run `java -version`. The default local driver uses `SPARK_MASTER_URL=local[*]` and falls back to local Parquet storage when WebHDFS is unavailable. Use [Big Data & ML](http://localhost:3000/bigdata) to run the sample pipeline.
- Source attribution, the on-chain data API, and the optional behavioral risk models are separate inputs. The bundled provider address registry loads during setup. Trained risk-model bundles can be built separately and are excluded from the clone. [Scoring documentation](docs/SCORING_ALGORITHMS.md)

## Verify and troubleshoot

Run these checks after startup.

```bash
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8000/api/v1/providers
```

- **API unavailable.** Check the Uvicorn terminal or `docker compose logs backend`. Confirm port 8000 is available and the backend can reach PostgreSQL. The health endpoint returns HTTP 503 when PostgreSQL is unreachable. It reports Redis availability separately.
- **Knowledge Base is empty.** Run `python -m scripts.seed_vasp_db` with the backend interpreter from `backend/`, or `docker compose exec backend python -m scripts.seed_vasp_db` after the containers are running. Rerunning the seed preserves existing custom labels.
- **Case picker has no entries.** A fresh database has no investigations. Run a wallet trace and save it as a case to populate the picker.
- **Browser cannot reach the API.** Verify the browser-facing API URL and the exact frontend origin in `CORS_ORIGINS`. `localhost` and `127.0.0.1` are separate origins. The examples allow both on ports 3000 and 3001.
- **Migrations fail.** Compare `python -m alembic current` with `python -m alembic heads`. Use the [migration guide](backend/ALEMBIC_GUIDE.md) to repair a legacy schema while keeping data.
- **Docker frontend dependencies appear stale.** Rebuild the frontend and renew its anonymous dependency volume with `docker compose up -d --build --renew-anon-volumes frontend`.
- **Big Data stays in local fallback.** That is expected for the native path without HDFS. On Docker, check `docker compose logs hadoop-namenode hadoop-datanode spark-master spark-worker` and wait for HDFS DataNode registration before running the pipeline. [Big Data architecture](docs/BIGDATA_ML_ARCHITECTURE.md)
