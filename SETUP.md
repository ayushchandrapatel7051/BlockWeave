# 🚀 Setup Guide - Blockchain Intelligence Platform

Complete setup instructions for Windows and Ubuntu/Linux systems.

---

## 📋 Table of Contents

1. [Prerequisites](#prerequisites)
2. [API Keys Setup](#api-keys-setup)
3. [Installation - Ubuntu/Linux](#installation---ubuntulinux)
4. [Installation - Windows](#installation---windows)
5. [Database Setup](#database-setup)
6. [Environment Configuration](#environment-configuration)
7. [Running the Application](#running-the-application)
8. [Troubleshooting](#troubleshooting)

---

## Prerequisites

### Required Software

| Software | Version | Purpose |
|----------|---------|---------|
| **Python** | 3.11 (Recommended) | Backend API & PySpark |
| **Java (OpenJDK)** | 17 (Required for local PySpark 3.5) | Apache Spark JVM runtime |
| **Node.js** | 18+ | Frontend |
| **PostgreSQL** | 15+ | Relational Database |
| **Neo4j** | 5.15+ | Graph Database |
| **Redis** | 7+ | Cache & Task Queue |
| **Hadoop HDFS & Apache Spark** | 3.3.6 / 3.5.3 (included in Docker Compose) | Distributed Parquet storage & MLlib |
| **Docker** (Recommended) | 24+ | Full Stack Container Orchestration |
| **Git** | Latest | Version Control |

---

## 🔑 API Keys Setup

### Required API Keys

#### 1. **Etherscan** (Ethereum Blockchain Data)
- **Website**: https://etherscan.io/apis
- **Steps**:
  1. Create account at https://etherscan.io/register
  2. Go to https://etherscan.io/myapikey
  3. Click "Add" to create new API key
  4. Copy the API key
- **Free Tier**: 5 calls/second, 100,000 calls/day
- **Where to put**: `ETHERSCAN_API_KEY` in `.env` file

#### 2. **BlockCypher** (Multi-Blockchain API)
- **Website**: https://www.blockcypher.com/
- **Steps**:
  1. Go to https://accounts.blockcypher.com/signup
  2. Create free account
  3. Navigate to https://accounts.blockcypher.com/tokens
  4. Create new token
  5. Copy the token
- **Free Tier**: 200 requests/hour, 3 requests/second
- **Supports**: Bitcoin, Ethereum, Litecoin, Dogecoin, Dash
- **Where to put**: `BLOCKCYPHER_API_KEY` in `.env` file

#### 3. **TronGrid** (Tron Blockchain Data)
- **Website**: https://www.trongrid.io/
- **Steps**:
  1. Go to https://www.trongrid.io/dashboard/keys
  2. Sign up/Login with email or Google
  3. Create new API key
  4. Copy the API key
- **Free Tier**: 1000 QPS (Queries Per Second)
- **Where to put**: `TRONGRID_API_KEY` in `.env` file

#### 4. **PolygonScan** (Polygon Network)
- **Website**: https://polygonscan.com/apis
- **Steps**:
  1. Create account at https://polygonscan.com/register
  2. Go to https://polygonscan.com/myapikey
  3. Create new API key
  4. Copy the API key
- **Free Tier**: 5 calls/second
- **Where to put**: `POLYGONSCAN_API_KEY` in `.env` file

#### 5. **BscScan** (Binance Smart Chain)
- **Website**: https://bscscan.com/apis
- **Steps**:
  1. Create account at https://bscscan.com/register
  2. Go to https://bscscan.com/myapikey
  3. Create new API key
  4. Copy the API key
- **Free Tier**: 5 calls/second
- **Where to put**: `BSCSCAN_API_KEY` in `.env` file

### Optional Premium APIs

These are optional but provide enhanced features:

- **Chainalysis**: https://www.chainalysis.com/ (Enterprise only)
- **TRM Labs**: https://www.trmlabs.com/ (Contact sales)
- **Elliptic**: https://www.elliptic.co/ (Contact sales)

---

## 🐧 Installation - Ubuntu/Linux

### Step 1: Update System
```bash
sudo apt update && sudo apt upgrade -y
```

### Step 2: Install Python 3.11+
```bash
# Install Python
sudo apt install python3.11 python3.11-venv python3-pip -y

# Verify installation
python3 --version
```

### Step 3: Install Node.js 18+
```bash
# Using NodeSource repository
curl -fsSL https://deb.nodesource.com/setup_18.x | sudo -E bash -
sudo apt install -y nodejs

# Verify installation
node --version
npm --version
```

### Step 4: Install PostgreSQL 15
```bash
# Add PostgreSQL repository
sudo sh -c 'echo "deb http://apt.postgresql.org/pub/repos/apt $(lsb_release -cs)-pgdg main" > /etc/apt/sources.list.d/pgdg.list'
wget --quiet -O - https://www.postgresql.org/media/keys/ACCC4CF8.asc | sudo apt-key add -
sudo apt update

# Install PostgreSQL
sudo apt install postgresql-15 postgresql-contrib-15 -y

# Start PostgreSQL
sudo systemctl start postgresql
sudo systemctl enable postgresql

# Verify installation
sudo -u postgres psql --version
```

### Step 5: Install Redis
```bash
# Install Redis
sudo apt install redis-server -y

# Start Redis
sudo systemctl start redis-server
sudo systemctl enable redis-server

# Verify installation
redis-cli --version
redis-cli ping  # Should return PONG
```

### Step 6: Install Neo4j
```bash
# Add Neo4j repository
wget -O - https://debian.neo4j.com/neotechnology.gpg.key | sudo apt-key add -
echo 'deb https://debian.neo4j.com stable latest' | sudo tee /etc/apt/sources.list.d/neo4j.list
sudo apt update

# Install Neo4j
sudo apt install neo4j -y

# Start Neo4j
sudo systemctl start neo4j
sudo systemctl enable neo4j

# Verify installation
neo4j --version
```

### Step 7: Install Docker (Optional)
```bash
# Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# Add user to docker group
sudo usermod -aG docker $USER

# Install Docker Compose
sudo apt install docker-compose -y

# Verify installation
docker --version
docker-compose --version
```

### Step 8: Clone Repository
```bash
cd ~/Projects
git clone <your-repo-url> SIH
cd SIH
```

### Step 9: Setup Backend
```bash
cd backend

# Create virtual environment
python3 -m venv venv

# Activate virtual environment
source venv/bin/activate

# Install dependencies
pip install --upgrade pip
pip install -r requirements.txt
```

### Step 10: Setup Frontend
```bash
cd ../frontend

# Install dependencies
npm install
```

---

## 🪟 Installation - Windows

### Step 1: Install Python 3.11+
1. Download from https://www.python.org/downloads/
2. Run installer and **check "Add Python to PATH"**
3. Verify in Command Prompt:
   ```cmd
   python --version
   pip --version
   ```

### Step 2: Install Node.js 18+
1. Download from https://nodejs.org/ (LTS version)
2. Run installer with default settings
3. Verify in Command Prompt:
   ```cmd
   node --version
   npm --version
   ```

### Step 3: Install PostgreSQL 15
1. Download from https://www.postgresql.org/download/windows/
2. Run installer
3. Set password for `postgres` user (remember this!)
4. Default port: 5432
5. Add to PATH during installation
6. Verify:
   ```cmd
   psql --version
   ```

### Step 4: Install Redis
**Option A: Using WSL2 (Recommended)**
```powershell
# Enable WSL2
wsl --install

# Install Redis in WSL
wsl
sudo apt update
sudo apt install redis-server -y
sudo service redis-server start
```

**Option B: Using Windows Port**
1. Download from https://github.com/microsoftarchive/redis/releases
2. Extract to `C:\Redis`
3. Run `redis-server.exe`

**Option C: Using Docker**
```cmd
docker run -d -p 6379:6379 --name redis redis:7-alpine
```

### Step 5: Install Neo4j
1. Download from https://neo4j.com/download-center/#community
2. Extract to `C:\Neo4j`
3. Run `bin\neo4j.bat console`
4. Access http://localhost:7474
5. Default credentials: neo4j/neo4j (change on first login)

### Step 6: Install Git
1. Download from https://git-scm.com/download/win
2. Run installer with default settings
3. Verify:
   ```cmd
   git --version
   ```

### Step 7: Install Docker Desktop (Optional)
1. Download from https://www.docker.com/products/docker-desktop
2. Install and restart computer
3. Verify:
   ```cmd
   docker --version
   docker-compose --version
   ```

### Step 8: Clone Repository
```cmd
cd C:\Projects
git clone <your-repo-url> SIH
cd SIH
```

### Step 9: Setup Backend
```cmd
cd backend

REM Create virtual environment
python -m venv venv

REM Activate virtual environment
venv\Scripts\activate

REM Install dependencies
pip install --upgrade pip
pip install -r requirements.txt
```

### Step 10: Setup Frontend
```cmd
cd ..\frontend

REM Install dependencies
npm install
```

---

## 🗄️ Database Setup

### PostgreSQL Configuration

#### Ubuntu/Linux
```bash
# Switch to postgres user
sudo -u postgres psql

# In PostgreSQL shell:
CREATE DATABASE blockchain_intelligence;
CREATE USER postgres WITH PASSWORD 'postgres';
GRANT ALL PRIVILEGES ON DATABASE blockchain_intelligence TO postgres;
\q
```

#### Windows
```cmd
REM Open Command Prompt as Administrator
psql -U postgres

REM In PostgreSQL shell:
CREATE DATABASE blockchain_intelligence;
\q
```

### Neo4j Configuration

#### Ubuntu/Linux
```bash
# Edit Neo4j configuration
sudo nano /etc/neo4j/neo4j.conf

# Uncomment and modify:
# dbms.default_listen_address=0.0.0.0
# dbms.connector.bolt.listen_address=:7687
# dbms.connector.http.listen_address=:7474

# Restart Neo4j
sudo systemctl restart neo4j

# Set initial password
neo4j-admin set-initial-password neo4j_password
```

#### Windows
1. Open Neo4j browser: http://localhost:7474
2. Login with neo4j/neo4j
3. Set new password: `neo4j_password`

#### Both Platforms
```cypher
# Create indexes for better performance
CREATE CONSTRAINT wallet_address IF NOT EXISTS FOR (w:Wallet) REQUIRE w.address IS UNIQUE;
CREATE CONSTRAINT transaction_hash IF NOT EXISTS FOR (t:Transaction) REQUIRE t.hash IS UNIQUE;
CREATE INDEX wallet_balance IF NOT EXISTS FOR (w:Wallet) ON (w.balance);
CREATE INDEX transaction_timestamp IF NOT EXISTS FOR (t:Transaction) ON (t.timestamp);
```

### Redis Configuration

Redis works out-of-the-box with default settings. To verify:

```bash
# Ubuntu/Linux
redis-cli ping

# Windows (if using WSL)
wsl redis-cli ping

# Should return: PONG
```

---

## ⚙️ Environment Configuration

### Backend Configuration

1. **Copy example environment file:**

```bash
# Ubuntu/Linux
cd backend
cp .env.example .env

# Windows
cd backend
copy .env.example .env
```

2. **Edit `.env` file** with your settings:

```env
# Environment
ENV=development

# API Configuration
API_HOST=0.0.0.0
API_PORT=8000
SECRET_KEY=your-super-secret-key-change-this-in-production-min-32-chars
ALGORITHM=HS256

# Database - PostgreSQL
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/blockchain_intelligence

# Neo4j Graph Database
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=neo4j_password
NEO4J_DATABASE=neo4j

# Redis
REDIS_URL=redis://localhost:6379/0

# Celery
CELERY_BROKER_URL=redis://localhost:6379/1
CELERY_RESULT_BACKEND=redis://localhost:6379/2

# ⭐ BLOCKCHAIN API KEYS - ADD YOUR KEYS HERE ⭐
BLOCKCYPHER_API_KEY=your_blockcypher_api_key_here
ETHERSCAN_API_KEY=your_etherscan_api_key_here
POLYGONSCAN_API_KEY=your_polygonscan_api_key_here
BSCSCAN_API_KEY=your_bscscan_api_key_here
TRONGRID_API_KEY=your_trongrid_api_key_here

# Optional Commercial APIs (leave empty if not using)
CHAINALYSIS_API_KEY=
TRM_LABS_API_KEY=
ELLIPTIC_API_KEY=

# CORS
CORS_ORIGINS=["http://localhost:3000"]

# Logging
LOG_LEVEL=INFO
```

3. **Generate secure SECRET_KEY:**

```bash
# Ubuntu/Linux
python3 -c "import secrets; print(secrets.token_urlsafe(32))"

# Windows
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### Frontend Configuration

1. **Create `.env.local` file:**

```bash
# Ubuntu/Linux
cd frontend
nano .env.local

# Windows
cd frontend
notepad .env.local
```

2. **Add configuration:**

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_WS_URL=ws://localhost:8000
```

---

## 🚀 Running the Application

### Option 1: Using Docker (Recommended)

**Ubuntu/Linux:**
```bash
# Start all services
docker-compose up -d

# View logs
docker-compose logs -f

# Stop all services
docker-compose down
```

**Windows:**
```cmd
REM Start all services
docker-compose up -d

REM View logs
docker-compose logs -f

REM Stop all services
docker-compose down
```

**Access Points:**
- Frontend: http://localhost:3000
- Backend API: http://localhost:8000
- API Docs: http://localhost:8000/docs
- Neo4j Browser: http://localhost:7474
- Flower (Celery Monitor): http://localhost:5555

### Option 2: Manual Setup

#### Ubuntu/Linux

**Terminal 1 - PostgreSQL** (should already be running)
```bash
sudo systemctl status postgresql
```

**Terminal 2 - Neo4j**
```bash
sudo systemctl start neo4j
# Or: neo4j console
```

**Terminal 3 - Redis**
```bash
sudo systemctl start redis-server
# Or: redis-server
```

**Terminal 4 - Backend**
```bash
cd backend
source venv/bin/activate
uvicorn src.api.main:app --reload --host 0.0.0.0 --port 8000
```

**Terminal 5 - Celery Worker**
```bash
cd backend
source venv/bin/activate
celery -A src.utils.celery_app worker --loglevel=info
```

**Terminal 6 - Celery Flower (Optional)**
```bash
cd backend
source venv/bin/activate
celery -A src.utils.celery_app flower --port=5555
```

**Terminal 7 - Frontend**
```bash
cd frontend
npm run dev
```

#### Windows

**Command Prompt 1 - PostgreSQL** (should be running as service)
```cmd
REM Check status
sc query postgresql-x64-15
```

**Command Prompt 2 - Neo4j**
```cmd
cd C:\Neo4j\bin
neo4j.bat console
```

**Command Prompt 3 - Redis**
```cmd
REM If using WSL
wsl sudo service redis-server start

REM If using Windows port
cd C:\Redis
redis-server.exe

REM If using Docker
docker start redis
```

**Command Prompt 4 - Backend**
```cmd
cd backend
venv\Scripts\activate
uvicorn src.api.main:app --reload --host 0.0.0.0 --port 8000
```

**Command Prompt 5 - Celery Worker**
```cmd
cd backend
venv\Scripts\activate
celery -A src.utils.celery_app worker --loglevel=info --pool=solo
```

**Command Prompt 6 - Celery Flower (Optional)**
```cmd
cd backend
venv\Scripts\activate
celery -A src.utils.celery_app flower --port=5555
```

**Command Prompt 7 - Frontend**
```cmd
cd frontend
npm run dev
```

### Database Migrations with Alembic

Alembic is used to manage database schema changes and versioning.

#### Initial Setup (First Time)

**Ubuntu/Linux:**
```bash
cd backend
source venv/bin/activate

# Run migrations to create all tables
alembic upgrade head

# Verify tables were created
python -c "from src.database.session import engine; from sqlalchemy import inspect; print(inspect(engine).get_table_names())"
```

**Windows:**
```cmd
cd backend
venv\Scripts\activate

REM Run migrations to create all tables
alembic upgrade head

REM Verify tables were created
python -c "from src.database.session import engine; from sqlalchemy import inspect; print(inspect(engine).get_table_names())"
```

#### Common Alembic Commands

**Check current migration version:**
```bash
alembic current
```

**View migration history:**
```bash
alembic history --verbose
```

**Create a new migration (after modifying models):**
```bash
# Auto-generate migration from model changes
alembic revision --autogenerate -m "Description of changes"

# Example: Added new column to User model
alembic revision --autogenerate -m "Add phone_number to users"
```

**Upgrade to latest migration:**
```bash
alembic upgrade head
```

**Upgrade to specific revision:**
```bash
alembic upgrade <revision_id>
```

**Downgrade one revision:**
```bash
alembic downgrade -1
```

**Downgrade to specific revision:**
```bash
alembic downgrade <revision_id>
```

**Downgrade all (drop all tables):**
```bash
alembic downgrade base
```

#### Migration Workflow

When you modify SQLAlchemy models in `src/models/__init__.py`:

1. **Make changes to your models:**
   ```python
   # Example: Add new field to User model
   class User(Base):
       # ... existing fields
       phone_number = Column(String(20), nullable=True)
   ```

2. **Generate migration:**
   ```bash
   alembic revision --autogenerate -m "Add phone_number to User"
   ```

3. **Review the generated migration** in `alembic/versions/` directory

4. **Apply migration:**
   ```bash
   alembic upgrade head
   ```

5. **Commit migration file to git:**
   ```bash
   git add alembic/versions/*.py
   git commit -m "Add phone_number migration"
   ```

#### Troubleshooting Alembic

**Issue: "Can't locate revision identified by"**
```bash
# Check current state
alembic current

# Stamp database with current version
alembic stamp head
```

**Issue: "Target database is not up to date"**
```bash
# Upgrade to latest
alembic upgrade head
```

**Issue: Tables already exist**
```bash
# If tables were created manually, stamp the database
alembic stamp head
```

**Issue: Need to reset database completely**
```bash
# Ubuntu/Linux
psql -U postgres -d blockchain_intelligence -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"

# Then run migrations
alembic upgrade head

# Windows
psql -U postgres -d blockchain_intelligence
DROP SCHEMA public CASCADE;
CREATE SCHEMA public;
\q

alembic upgrade head
```

---

## 🔍 Verification

### Check All Services

```bash
# PostgreSQL
psql -U postgres -d blockchain_intelligence -c "SELECT version();"

# Neo4j
curl http://localhost:7474

# Redis
redis-cli ping

# Backend API
curl http://localhost:8000/health

# Big Data & ML Status (HDFS, Spark, Registered Models)
curl http://localhost:8000/api/v1/bigdata/status

# Hadoop NameNode WebHDFS (when running via Docker)
curl http://localhost:9870/webhdfs/v1/?op=LISTSTATUS

# Apache Spark Master UI (when running via Docker)
curl -I http://localhost:8080

# Frontend & Big Data Dashboard
curl http://localhost:3000
curl http://localhost:3000/bigdata
```

### Test API Endpoints

1. Open browser: http://localhost:8000/docs
2. Try the `/health` endpoint
3. Test blockchain analysis endpoints

---

## 🐛 Troubleshooting

### Common Issues

#### Port Already in Use

**Ubuntu/Linux:**
```bash
# Find process using port
sudo lsof -i :8000

# Kill process
sudo kill -9 <PID>
```

**Windows:**
```cmd
REM Find process
netstat -ano | findstr :8000

REM Kill process
taskkill /PID <PID> /F
```

#### PostgreSQL Connection Issues

```bash
# Ubuntu: Check status
sudo systemctl status postgresql

# Ubuntu: Restart
sudo systemctl restart postgresql

# Windows: Check service
sc query postgresql-x64-15

# Windows: Restart service
net stop postgresql-x64-15
net start postgresql-x64-15
```

#### Neo4j Authentication Failed

```bash
# Reset Neo4j password
neo4j-admin set-initial-password neo4j_password

# Or delete data and restart
rm -rf /var/lib/neo4j/data/dbms/auth
sudo systemctl restart neo4j
```

#### Redis Connection Issues

```bash
# Ubuntu: Check if running
sudo systemctl status redis-server

# Test connection
redis-cli -h localhost -p 6379 ping

# Check config
sudo nano /etc/redis/redis.conf
```

#### Python Package Installation Errors

```bash
# Ubuntu: Install build tools
sudo apt install build-essential python3-dev libpq-dev -y

# Windows: Install Microsoft C++ Build Tools
# Download from: https://visualstudio.microsoft.com/visual-cpp-build-tools/
```

#### Node.js / npm Issues

```bash
# Clear cache and reinstall
rm -rf node_modules package-lock.json
npm cache clean --force
npm install

# Windows
rmdir /s /q node_modules
del package-lock.json
npm cache clean --force
npm install
```

#### Docker Issues

```bash
# Reset Docker
docker compose down -v
docker system prune -a
docker compose up -d --build

# Check logs
docker compose logs <service-name>
```

#### PySpark & Hadoop HDFS Issues

- **Java version error (`UnsupportedOperationException: getSubject is not supported`):** PySpark 3.5.3 requires Java 8, 11, or 17 (not JDK 22+). Install `openjdk-17-jre-headless` on Ubuntu (`sudo apt install openjdk-17-jre-headless -y`) or set `JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64`. `backend/src/bigdata/spark_session.py` automatically detects an installed JDK 17 when present.
- **HDFS reports `local_fallback`:** Expected when running locally without `hadoop-namenode` started. Start `docker compose up -d hadoop-namenode hadoop-datanode spark-master spark-worker` for distributed HDFS & standalone Spark execution.
- See **[docs/BIGDATA_ML_ARCHITECTURE.md](docs/BIGDATA_ML_ARCHITECTURE.md)** for full Hadoop/Spark configuration, scaling, and dataset details.

### Getting Help

1. Check logs:
   - Backend: `backend/logs/app.log`
   - Docker: `docker-compose logs`
2. Enable debug mode: Set `LOG_LEVEL=DEBUG` in `.env`
3. Check API docs: http://localhost:8000/docs
4. Review Neo4j browser: http://localhost:7474

---

## 🎉 Next Steps

After successful setup:

1. ✅ Verify all services are running
2. ✅ Check API documentation at http://localhost:8000/docs
3. ✅ Access frontend at http://localhost:3000
4. ✅ Test with sample blockchain addresses
5. ✅ Monitor tasks at http://localhost:5555 (Flower)
6. ✅ Explore graph visualization in Neo4j browser

---

## 📚 Additional Resources

- **FastAPI Documentation**: https://fastapi.tiangolo.com/
- **Next.js Documentation**: https://nextjs.org/docs
- **Apache Spark Documentation**: https://spark.apache.org/docs/3.5.3/
- **Apache Hadoop HDFS Documentation**: https://hadoop.apache.org/docs/r3.3.6/
- **Big Data & ML Architecture Guide**: [docs/BIGDATA_ML_ARCHITECTURE.md](docs/BIGDATA_ML_ARCHITECTURE.md)
- **Neo4j Documentation**: https://neo4j.com/docs/
- **PostgreSQL Documentation**: https://www.postgresql.org/docs/
- **Redis Documentation**: https://redis.io/documentation
- **Celery Documentation**: https://docs.celeryproject.org/

---

## 🔐 Security Notes

1. **Never commit `.env` files** - They're in `.gitignore` for a reason
2. **Change default passwords** in production
3. **Use strong SECRET_KEY** (minimum 32 characters)
4. **Rotate API keys** regularly
5. **Enable HTTPS** in production
6. **Implement rate limiting** for API endpoints
7. **Regular database backups**

---

**Happy Analyzing! 🚀**
