# Docker Setup Guide

## What Docker Does Automatically

### ✅ Python 3.11 Environment
- **YES** - The backend Dockerfile (`FROM python:3.11-slim`) creates a Python 3.11 environment
- All dependencies from `requirements.txt` are installed automatically via `RUN pip install --no-cache-dir -r requirements.txt`

### ✅ PostgreSQL Database
- **YES** - PostgreSQL container automatically creates the database named `blockchain_intelligence`
- Uses credentials: `postgres/postgres`
- Database is accessible at `localhost:5432`
- Data persists in Docker volume `postgres_data`

### ✅ Neo4j Graph Database
- **YES** - Neo4j container automatically sets up the graph database
- Uses credentials: `neo4j/neo4j_password`
- Web UI accessible at `http://localhost:7474`
- Bolt protocol at `localhost:7687`

### ✅ Redis Cache
- **YES** - Redis container automatically starts with persistence enabled
- Accessible at `localhost:6379`

## What is Celery?

**Celery** is a distributed task queue system for running background jobs. It's used for:
- Long-running blockchain analysis tasks
- Asynchronous transaction tracing
- Scheduled reports generation
- Heavy computations that shouldn't block API requests

**Current Status**: Celery is listed in `requirements.txt` but **NOT configured** in your backend code. The `celery_worker` service has been removed from docker-compose.yml to prevent crashes.

## Fixed Issues

### 1. Node Version Mismatch ✅
- **Before**: Dockerfile used Node 18
- **After**: Updated to Node 20 (required for Next.js 16)

### 2. ESLint Compatibility ✅
- **Before**: ESLint 8.57.1 (incompatible with eslint-config-next 16)
- **After**: Updated to ESLint 9.0.0

### 3. Removed Non-Working Services ✅
- **Removed**: `celery_worker` service (no celery_app.py exists)
- **Removed**: `flower` monitoring service (unnecessary without Celery)
- **Removed**: Unnecessary health checks and networks
- **Added**: `restart: unless-stopped` for automatic recovery

## How to Use Docker

### First Time Setup

```bash
# 1. Navigate to project root
cd /home/cybernetic-coder/Projects/SIH

# 2. Build all containers
docker compose build

# 3. Start all services
docker compose up -d

# 4. Check if all services are running
docker compose ps

# 5. View logs
docker compose logs -f
```

### Development Workflow

```bash
# Start services
docker compose up -d

# Stop services
docker compose down

# Rebuild after dependency changes
docker compose build backend
docker compose build frontend

# View specific service logs
docker compose logs -f backend
docker compose logs -f frontend

# Execute commands in containers
docker compose exec backend python -m pytest
docker compose exec frontend npm run lint
```

### Database Setup

```bash
# Access PostgreSQL
docker compose exec postgres psql -U postgres -d blockchain_intelligence

# Run Alembic migrations
docker compose exec backend alembic upgrade head

# Seed database
docker compose exec backend python scripts/seed_vasp_db.py
```

## Service Ports

| Service    | Port | Access URL                      |
|------------|------|---------------------------------|
| Frontend   | 3000 | http://localhost:3000           |
| Backend    | 8000 | http://localhost:8000/docs      |
| PostgreSQL | 5432 | postgresql://localhost:5432     |
| Neo4j Web  | 7474 | http://localhost:7474           |
| Neo4j Bolt | 7687 | bolt://localhost:7687           |
| Redis      | 6379 | redis://localhost:6379          |

## Troubleshooting

### Container Won't Start
```bash
# Check logs
docker compose logs <service-name>

# Restart specific service
docker compose restart <service-name>

# Remove and recreate
docker compose down
docker compose up -d
```

### Database Connection Issues
```bash
# Check if PostgreSQL is ready
docker compose exec postgres pg_isready -U postgres

# Check Neo4j status
docker compose exec neo4j cypher-shell -u neo4j -p neo4j_password "RETURN 1"
```

### Port Already in Use
```bash
# Find what's using the port
sudo lsof -i :3000
sudo lsof -i :8000

# Kill the process or change port in docker-compose.yml
```

### Fresh Start (Nuclear Option)
```bash
# Stop and remove everything including volumes
docker compose down -v

# Rebuild from scratch
docker compose build --no-cache
docker compose up -d
```

## For New Team Members

### Prerequisites
- Docker and Docker Compose installed
- Git configured

### Setup Steps
```bash
# 1. Clone repository
git clone <repository-url>
cd SIH

# 2. Install frontend dependencies locally (for IDE support)
cd frontend
npm install

# 3. Start Docker services
cd ..
docker compose up -d

# 4. Wait for services to be healthy (about 30 seconds)
docker compose ps

# 5. Run database migrations
docker compose exec backend alembic upgrade head

# 6. Access the application
# Frontend: http://localhost:3000
# API Docs: http://localhost:8000/docs
```

## Adding Celery (Future Enhancement)

If you want to add Celery for background tasks:

1. Create `backend/src/utils/celery_app.py`:
```python
from celery import Celery
from src.utils.config import settings

celery_app = Celery(
    "blockchain_intelligence",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND
)

celery_app.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='UTC',
    enable_utc=True,
)
```

2. Uncomment celery_worker service in docker-compose.yml

3. Define tasks in `backend/src/tasks/`

## Environment Variables

All environment variables are defined in docker-compose.yml. For production, create a `.env` file:

```env
POSTGRES_PASSWORD=your_secure_password
NEO4J_PASSWORD=your_secure_password
DATABASE_URL=postgresql://postgres:your_password@postgres:5432/blockchain_intelligence
```

## Docker Volumes

Persistent data is stored in Docker volumes:
- `postgres_data` - PostgreSQL database files
- `neo4j_data` - Neo4j graph database files
- `redis_data` - Redis persistence files

To backup:
```bash
docker run --rm -v sih_postgres_data:/data -v $(pwd):/backup ubuntu tar czf /backup/postgres_backup.tar.gz /data
```

## Performance Tips

1. **Allocate more memory to Docker** (Docker Desktop Settings)
   - Recommended: 4GB minimum, 8GB optimal

2. **Use Docker BuildKit** for faster builds
   ```bash
   export DOCKER_BUILDKIT=1
   docker compose build
   ```

3. **Prune unused resources** periodically
   ```bash
   docker system prune -a
   ```
