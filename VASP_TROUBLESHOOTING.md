# "No VASP Found" - Complete Troubleshooting Guide

## Why "No VASP Found" Happens (Exact Reasons)

### 1. **Empty VASP Database** ⚠️ MOST COMMON FOR DOCKER USERS
**What happens**: Analysis returns "No VASP addresses in database for this blockchain"

**Root Cause**: 
- Database tables exist but the `vasp_clusters` table is empty
- No VASP addresses = nothing to match against = always "No VASP found"

**Fixed By**:
- The new `docker-entrypoint.sh` automatically runs `seed_vasp_db.py` on container startup
- Loads known exchange addresses for Bitcoin, Ethereum, Tron, etc.

**How to verify**:
```bash
# Check VASP database has data
docker compose exec backend python -c "
from src.database.session import SessionLocal
from src.models import VASPCluster
db = SessionLocal()
count = db.query(VASPCluster).count()
print(f'VASP addresses in database: {count}')
db.close()
"
```

Expected output: `VASP addresses in database: 500+` (or similar)
If you see `0`, the seeding failed.

---

### 2. **API Rate Limiting** ⚠️ INTERMITTENT FAILURES
**What happens**: Works for first few analyses, then fails

**Root Cause**:
- Code makes 100-500+ API calls to blockchain explorers (Etherscan, BlockCypher, etc.)
- **Free API tier limits**:
  - Etherscan: 5 calls/second, 100,000/day
  - BlockCypher: 200 calls/hour (free tier)
  - TronGrid: 15,000 calls/day (free tier)
- When rate limit hit, API returns empty response
- Empty transactions = no paths found = "No VASP found"

**Why intermittent**:
- ✅ First analysis: Under rate limit, gets full transaction history, finds VASP
- ❌ After 5-10 analyses: Rate limit exceeded, gets empty/partial data, no VASP found
- ✅ After 1 hour/next day: Rate limit reset, works again

**Symptoms**:
```
# Backend logs show:
"Trace budget reached (500 addresses) — stopping early with 0 paths found"
"Forward trace complete: 0 unique VASP paths found"
```

**Solutions**:

1. **Get API Keys** (FREE but requires signup):
```bash
# Add to docker-compose.yml or .env file:
ETHERSCAN_API_KEY=your_key_here
BLOCKCYPHER_API_KEY=your_key_here
TRONGRID_API_KEY=your_key_here
```

Sign up at:
- Etherscan: https://etherscan.io/apis
- BlockCypher: https://www.blockcypher.com/
- TronGrid: https://www.trongrid.io/

2. **Reduce trace depth** (fewer API calls):
```typescript
// In frontend, when analyzing:
max_depth: 3  // Instead of default 5
```

3. **Add caching** (already implemented in code but verify Redis is working):
```bash
docker compose exec redis redis-cli PING
# Should return: PONG
```

---

### 3. **Wallet Has No Transactions**
**What happens**: "No paths to VASPs found for {address}"

**Root Cause**:
- The wallet genuinely has no outgoing transactions
- Brand new wallet, or only receives (never sends)
- Cannot trace what doesn't exist

**Solution**: This is legitimate - not all wallets can be attributed

---

### 4. **Max Depth Not Reached**
**What happens**: VASP exists but is 6+ hops away, max_depth is 5

**Root Cause**:
- `max_depth: 5` means only checks 5 transaction hops
- If VASP is at hop 7, it won't be found

**Trade-off**:
- Lower depth = faster, fewer API calls, misses distant VASPs
- Higher depth = slower, more API calls, finds more VASPs

**Solution**:
```typescript
// Increase depth for thorough analysis
max_depth: 7  // More comprehensive but slower
```

---

### 5. **Wrong Blockchain Detection**
**What happens**: Analysis runs but uses wrong blockchain

**Root Cause**:
- Address format is ambiguous (some formats work on multiple chains)
- Code detects Ethereum but wallet is actually Polygon
- Queries wrong VASP database

**Solution**: Always specify chain explicitly:
```typescript
chain: "ethereum"  // Don't rely on auto-detect
```

---

## Quick Diagnostic Commands

### Check Everything is Working:
```bash
# 1. Check containers are running
docker compose ps

# 2. Check database has VASP data
docker compose exec backend python -m scripts.seed_vasp_db
# Should show: "inserted: X, updated: Y"

# 3. Check backend logs for rate limit errors
docker compose logs backend | grep -i "rate\|limit\|error"

# 4. Test a known exchange address (should find immediately)
# Binance cold wallet (Ethereum):
curl -X POST http://localhost:8000/api/v1/analyze \
  -H "Content-Type: application/json" \
  -d '{"wallet_address":"0xF977814e90dA44bFA03b6295A0616a897441aceC","chain":"ethereum"}'

# Should return success with VASP name
```

---

## For Your Users (Docker Setup)

When someone clones the repo and runs `docker compose up`:

✅ **Automatic (No Manual Steps)**:
1. PostgreSQL creates empty database
2. Backend waits for PostgreSQL to be ready
3. Runs Alembic migrations (creates tables)
4. Runs VASP seeding (loads exchange addresses)
5. Starts API server

⏱️ **First startup takes ~30 seconds** (migrations + seeding)

🔄 **Subsequent startups are faster** (~5 seconds) because:
- Database already exists
- Seeding script is idempotent (skips existing records)

---

## Common Errors & Fixes

### Error: "relation 'vasp_clusters' does not exist"
**Cause**: Migrations didn't run
**Fix**:
```bash
docker compose exec backend alembic upgrade head
docker compose restart backend
```

### Error: "No VASP addresses in database"
**Cause**: Seeding failed or didn't run
**Fix**:
```bash
docker compose exec backend python -m scripts.seed_vasp_db
```

### Error: "API rate limit exceeded"
**Cause**: Too many requests to blockchain explorers
**Fix**: Add API keys (see section 2 above) or wait 1 hour

### Error: "Connection refused" to PostgreSQL
**Cause**: Backend started before PostgreSQL was ready
**Fix**: The entrypoint script should handle this, but if it persists:
```bash
docker compose restart backend
```

---

## Rate Limit Guidelines

**Free Tier (No API Keys)**:
- ~5-10 analyses per hour
- Wait 10+ minutes between analyses

**With Free API Keys** (Recommended):
- ~50-100 analyses per hour
- Much more reliable

**Paid Tier**:
- Unlimited analyses
- Best for production

---

## Testing Different Scenarios

### Test 1: Known Exchange Address (Should Work)
```bash
# Coinbase deposit address
curl -X POST http://localhost:8000/api/v1/analyze \
  -H "Content-Type: application/json" \
  -d '{"wallet_address":"0x503828976D22510aad0201ac7EC88293211D23Da","chain":"ethereum"}'
```
Expected: VASP name = "Coinbase", hops = 0 (direct match)

### Test 2: User Wallet with Exchange Activity (Should Work)
```bash
# Random user wallet that sent to Binance
curl -X POST http://localhost:8000/api/v1/analyze \
  -H "Content-Type: application/json" \
  -d '{"wallet_address":"0x28C6c06298d514Db089934071355E5743bf21d60","chain":"ethereum","max_depth":5}'
```
Expected: VASP name found after 1-3 hops

### Test 3: Empty/New Wallet (Should Fail Legitimately)
```bash
# Newly generated wallet with no transactions
curl -X POST http://localhost:8000/api/v1/analyze \
  -H "Content-Type: application/json" \
  -d '{"wallet_address":"0x0000000000000000000000000000000000000001","chain":"ethereum"}'
```
Expected: "No paths to VASPs found" (legitimate failure)

---

## Summary

**For Docker users, "No VASP found" was caused by**:
1. ❌ **OLD**: Database migrations never ran, VASP table empty
2. ✅ **NEW**: `docker-entrypoint.sh` automatically runs migrations + seeding

**For all users (intermittent failures)**:
- Cause: API rate limiting on blockchain explorers
- Solution: Get free API keys from Etherscan, BlockCypher, TronGrid
- Add keys to `.env` or docker-compose.yml

**Verification**:
```bash
# Should return 500+ addresses
docker compose exec backend python -c "
from src.database.session import SessionLocal
from src.models import VASPCluster
db = SessionLocal()
print(f'VASP count: {db.query(VASPCluster).count()}')
"
```

If count > 0, database is properly seeded! 🎉
