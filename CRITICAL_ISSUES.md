# Critical Issues & Ambiguities Found

## 🚨 CRITICAL SECURITY ISSUES

### 1. **EXPOSED API KEYS IN GIT** ⚠️⚠️⚠️ URGENT
**File**: `backend/.env`
**Problem**: Contains REAL API keys committed to git repository:
```
BLOCKCYPHER_API_KEY=939d7a1bd3084aa49b5c1bd36bb6fdc5
ETHERSCAN_API_KEY=DVDJB13HCR2GSIBK6D4A7Q7UDS2UW36XMP
TRONGRID_API_KEY=40d4b550-41ae-4628-94ff-677e8af45d80
```

**Why this is bad**:
- These keys are PUBLIC in your git history
- Anyone cloning the repo can use YOUR API quota
- Can't be revoked from git history without force push
- Keys could be rate-limited/blocked by others abusing them

**Impact**: 
- Your API quota gets exhausted by strangers
- Analysis fails for everyone using the repo
- Security violation

**Fix Required**:
1. Revoke these API keys immediately from the provider websites
2. Generate new keys
3. Remove `.env` from git tracking
4. Add `.env` to `.gitignore` (it should already be there)
5. Use `.env.example` for templates only

---

## 🔴 HIGH PRIORITY ISSUES

### 2. **`.env` Tracked in Git**
**Problem**: The `.env` file should NEVER be in git, but it is:
```bash
git ls-files backend/.env  # Will show it's tracked
```

**Why wrong**: 
- `.env` contains secrets (API keys, passwords, database URLs)
- Should be local-only, different per environment
- `.env.example` is the template, `.env` is the actual secrets

**Fix**:
```bash
# Remove from git
git rm --cached backend/.env
git commit -m "Remove .env from git (contains secrets)"

# Verify .gitignore has it
echo ".env" >> .gitignore
```

### 3. **No `.env` File Created in Docker**
**Problem**: Docker containers don't get `.env` file automatically
- `docker-compose.yml` sets environment variables directly
- But backend code reads from `.env` file via `pydantic_settings`
- Mismatch between docker-compose env vars and Settings class

**Impact**: Some settings might not load in Docker

**Fix**: Either:
- A) Use `env_file` in docker-compose.yml (recommended)
- B) Ensure all settings have defaults in `config.py`

### 4. **API Keys Not Set in Docker**
**File**: `docker-compose.yml`
**Problem**: Backend service doesn't have blockchain API keys set
```yaml
backend:
  environment:
    # Missing:
    ETHERSCAN_API_KEY: ""
    BLOCKCYPHER_API_KEY: ""
    TRONGRID_API_KEY: ""
```

**Impact**: Docker users hit rate limits immediately = "No VASP found"

**Fix**: Add to docker-compose.yml or document where to get keys

---

## ⚠️ MEDIUM PRIORITY ISSUES

### 5. **Health Check Endpoints Not Implemented**
**File**: `backend/src/api/main.py:117-119`
```python
"database": "operational",  # TODO: Add actual DB health check
"cache": "operational"       # TODO: Add actual Redis health check
```

**Problem**: Health endpoint always returns "operational" even if DB is down
- Docker doesn't know if services are really ready
- Can't use for load balancer health checks

**Fix**: Implement actual health checks

### 6. **Missing Alembic Configuration Check**
**File**: `backend/docker-entrypoint.sh:18`
```bash
alembic upgrade head || echo "⚠️  Migrations failed or not configured"
```

**Problem**: Silently ignores migration failures
- If Alembic isn't configured, container starts anyway
- Database might be in wrong state

**Fix**: Make migration failures fatal or check if alembic.ini exists

### 7. **No Frontend `.env` Handling**
**Problem**: Frontend has no `.env` or `.env.example` file
- API URL is hardcoded in docker-compose: `NEXT_PUBLIC_API_URL=http://localhost:8000`
- Works for local Docker, breaks in production or different ports

**Fix**: Create `frontend/.env.example`:
```env
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_WS_URL=ws://localhost:8000
```

### 8. **Insecure Default Credentials**
**Files**: docker-compose.yml, backend/.env
```yaml
POSTGRES_PASSWORD: postgres
NEO4J_PASSWORD: neo4j_password
SECRET_KEY: your-secret-key-change-in-production
```

**Problem**: 
- Default passwords are weak and in git
- Production deployments might use these by mistake
- No warning to change them

**Fix**: Add warnings in README, use strong defaults

### 9. **No Volume for Backend Logs**
**File**: docker-compose.yml
**Problem**: Backend creates logs in `/app/logs/` inside container
- Not mounted as volume
- Logs are lost when container is removed
- Can't inspect historical logs

**Fix**: Add volume:
```yaml
volumes:
  - ./backend:/app
  - ./logs:/app/logs  # Add this
```

### 10. **Frontend Volume Mount Issues**
**File**: docker-compose.yml:149-151
```yaml
volumes:
  - ./frontend:/app
  - /app/node_modules  # Anonymous volume
  - /app/.next         # Anonymous volume
```

**Problem**: 
- Anonymous volumes prevent local `node_modules` from being used
- Makes development confusing (local install vs container install)
- `.next` volume might cause stale build issues

**Ambiguity**: Are developers supposed to run `npm install` locally or only in Docker?

---

## 🟡 LOW PRIORITY / DOCUMENTATION ISSUES

### 11. **Missing Documentation on Local vs Docker Development**
**Problem**: Unclear which workflow to use:
- Run everything in Docker?
- Run backend in Docker, frontend locally?
- Run everything locally?

**Fix**: Document the recommended workflow

### 12. **Neo4j Not Actually Used**
**Problem**: Neo4j container runs but code doesn't use it
- No graph queries in the codebase
- `py2neo` in requirements but not imported anywhere
- Just PostgreSQL and Redis are used

**Question**: Is Neo4j for future features or can it be removed?

### 13. **Celery Configured but Not Used**
**Problem**: 
- `celery` and `flower` in requirements.txt
- Environment variables set in docker-compose
- But no `celery_app.py` exists
- Background tasks use FastAPI BackgroundTasks instead

**Impact**: Confusing for new developers

**Fix**: Either implement Celery or remove references

### 14. **CORS Origins Not Configurable**
**File**: `backend/src/utils/config.py:57-59`
```python
CORS_ORIGINS: List[str] = Field(
    default=["http://localhost:3000", "http://localhost:3001"]
)
```

**Problem**: 
- Hardcoded localhost
- Won't work in production with real domain
- Docker containers can't talk to each other (need container names)

**Fix**: Add `http://frontend:3000` for Docker internal communication

### 15. **Inconsistent Port Usage**
**Files**: Multiple
- Backend: 8000 (docker-compose.yml)
- Backend: 8000 (config.py default)
- Frontend: 3000 (docker-compose.yml)
- Prometheus: 9090 (config.py but not in docker-compose)
- Flower: 5555 (old docker-compose, now removed)

**Ambiguity**: Which services should be exposed externally vs internal only?

### 16. **No Database Backup Strategy**
**Problem**: Docker volumes have data but no backup/restore documented
- `postgres_data`, `neo4j_data`, `redis_data` volumes
- If volume corrupted, all VASP data lost
- Need to re-seed

**Fix**: Document backup commands

### 17. **Rate Limiting Not Implemented**
**File**: `backend/src/utils/config.py:62-63`
```python
RATE_LIMIT_PER_MINUTE: int = Field(default=60)
RATE_LIMIT_PER_HOUR: int = Field(default=1000)
```

**Problem**: Settings exist but no rate limiting middleware in FastAPI
- API can be spammed
- No protection against abuse

### 18. **No Authentication**
**File**: `backend/src/api/routes/analysis.py:177`
```python
user_id=None,  # No auth in MVP
```

**Problem**: 
- JWT settings in config but not used
- Anyone can use the API
- No user tracking

**OK for MVP** but should be documented as missing

### 19. **Time Zone Issues**
**Files**: Multiple Python files use `datetime.utcnow()`
**Problem**: 
- Python 3.12 deprecated `utcnow()` 
- Should use `datetime.now(timezone.utc)`
- Mix of naive and aware datetimes

**Impact**: Potential timezone bugs

### 20. **No Testing Configuration**
**Problem**: 
- `pytest` in requirements.txt
- No test files exist (`tests/` directory missing)
- Can't run `docker compose exec backend pytest`

**Fix**: Either add tests or remove pytest from requirements

---

## Summary of Critical Actions Needed

### Immediate (Security):
1. ⚠️ **Revoke exposed API keys** (Etherscan, BlockCypher, TronGrid)
2. ⚠️ **Remove `.env` from git tracking**
3. ⚠️ **Generate new API keys** and keep them local only

### High Priority (Functionality):
4. Add API keys to docker-compose.yml (as env vars or env_file)
5. Create frontend `.env.example`
6. Implement actual health checks
7. Document whether Neo4j/Celery are needed or remove them

### Medium Priority (DevEx):
8. Add volume for backend logs
9. Document local vs Docker development workflow
10. Add database backup documentation
11. Fix CORS for Docker container networking

### Low Priority (Nice to Have):
12. Implement rate limiting
13. Add authentication
14. Fix timezone deprecation warnings
15. Add tests or remove pytest

---

## Quick Fix Script

```bash
#!/bin/bash
# Run this to fix the most critical issues

echo "🔧 Fixing critical security issues..."

# 1. Untrack .env file
git rm --cached backend/.env
echo "✅ Removed .env from git tracking"

# 2. Verify .gitignore has .env
grep -q "^\.env$" .gitignore || echo ".env" >> .gitignore
echo "✅ Added .env to .gitignore"

# 3. Create frontend .env.example
cat > frontend/.env.example << 'EOF'
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_WS_URL=ws://localhost:8000
EOF
echo "✅ Created frontend/.env.example"

# 4. Add .env.local to frontend .gitignore
echo ".env.local" >> frontend/.gitignore
echo "✅ Added .env.local to frontend/.gitignore"

echo ""
echo "⚠️  MANUAL ACTIONS REQUIRED:"
echo "1. Revoke these API keys immediately:"
echo "   - Etherscan: DVDJB13HCR2GSIBK6D4A7Q7UDS2UW36XMP"
echo "   - BlockCypher: 939d7a1bd3084aa49b5c1bd36bb6fdc5"
echo "   - TronGrid: 40d4b550-41ae-4628-94ff-677e8af45d80"
echo ""
echo "2. Generate new API keys at:"
echo "   - https://etherscan.io/apis"
echo "   - https://www.blockcypher.com/"
echo "   - https://www.trongrid.io/"
echo ""
echo "3. Update backend/.env with new keys (local only, not git)"
echo ""
echo "4. Commit the changes:"
echo "   git add .gitignore frontend/.env.example"
echo "   git commit -m 'Security: Remove .env from git, add templates'"
```

Save this as `fix_security.sh` and run it!
