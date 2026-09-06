# Quick Setup Guide for New Users

## Problem: "No VASP Found" After Cloning

If you cloned this repo and getting "No VASP found" errors, you're **missing API keys**.

## Fix (5 minutes)

### Step 1: Get Free API Keys

Sign up for free API keys (takes 2 minutes each):

1. **Etherscan** (Required for Ethereum)
   - Go to: https://etherscan.io/apis
   - Sign up → Login → API Keys → Create new key
   - Copy your API key

2. **BlockCypher** (Required for Bitcoin)
   - Go to: https://www.blockcypher.com/
   - Sign up → Get your token
   - Copy your token

3. **TronGrid** (Optional, for Tron)
   - Go to: https://www.trongrid.io/
   - Sign up → Get API key
   - Copy your key

### Step 2: Set API Keys in Docker

**Option A: Create a `.env` file** (Recommended)

```bash
# In the project root directory
cd /path/to/SIH
nano .env
```

Add this content:
```env
ETHERSCAN_API_KEY=your_actual_etherscan_key_here
BLOCKCYPHER_API_KEY=your_actual_blockcypher_key_here
TRONGRID_API_KEY=your_actual_trongrid_key_here
```

Save and exit (Ctrl+X, Y, Enter)

**Option B: Edit docker-compose.yml directly**

```yaml
backend:
  environment:
    # Replace with your actual keys
    ETHERSCAN_API_KEY: "ABC123YOUR_KEY_HERE"
    BLOCKCYPHER_API_KEY: "XYZ789YOUR_KEY_HERE"
```

### Step 3: Start Docker

```bash
# Build and start
docker compose up -d

# Check logs to verify seeding worked
docker compose logs backend | grep -i "seed\|vasp"

# You should see: "inserted: 99" or similar
```

### Step 4: Test

Go to http://localhost:3000 and analyze a wallet:
- Try: `0x28C6c06298d514Db089934071355E5743bf21d60` (Binance hot wallet)
- Should find VASP immediately

## Why This Happens

**Without API keys:**
- Free tier = 5 requests/second limit
- One analysis = 100+ requests
- Result: Rate limited → empty data → "No VASP found"

**With API keys:**
- 100,000 requests/day
- Analysis works reliably

## Verify Setup

```bash
# Check VASP database was seeded
docker compose exec backend python -c "
from src.database.session import SessionLocal
from src.models import VASPCluster
db = SessionLocal()
count = db.query(VASPCluster).count()
print(f'VASP addresses: {count}')
db.close()
"
```

Expected output: `VASP addresses: 99` (or more)

If you see `0`, the seeding failed - check logs.

## Still Not Working?

Check the logs:
```bash
docker compose logs backend | grep -i "error\|fail\|rate"
```

Common issues:
- ❌ "rate limit exceeded" → Need API keys
- ❌ "VASP addresses: 0" → Seeding failed, check migrations
- ❌ "Connection refused" → Postgres not ready yet, wait 30 seconds

## For Development (No Docker)

```bash
# Backend
cd backend
cp .env.example .env
# Edit .env and add your API keys
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
python -m scripts.seed_vasp_db

# Frontend
cd frontend
npm install
npm run dev
```

---

**TL;DR**: Get Etherscan and BlockCypher API keys (free), add them to `.env` or docker-compose.yml, restart Docker.
