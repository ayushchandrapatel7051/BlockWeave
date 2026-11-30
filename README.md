# Blockchain Intelligence & VASP Attribution System

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Next.js](https://img.shields.io/badge/Next.js-React_18-black)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688.svg)](https://fastapi.tiangolo.com/)
[![Apache Spark 3.5](https://img.shields.io/badge/Apache_Spark-3.5.3-E25A1C.svg)](https://spark.apache.org/)
[![Hadoop HDFS 3.3](https://img.shields.io/badge/Hadoop_HDFS-3.3.6-FFCC00.svg)](https://hadoop.apache.org/)

> **Automated Attribution of Unknown Cryptocurrency Wallets to Virtual Asset Service Providers (VASPs)**

An advanced blockchain intelligence platform for law enforcement agencies to trace cryptocurrency transactions and identify associated exchanges and service providers.

---

## 🎯 Overview

Law enforcement agencies frequently encounter cryptocurrency wallet addresses linked to cyber fraud, ransomware, investment scams, and darknet activities. Identifying the associated Virtual Asset Service Provider (VASP) is critical for investigations but traditionally requires specialized expertise and significant time.

This system automates the entire process:
- **Wallet Analysis** - Deep inspection of cryptocurrency wallet addresses across multiple blockchains
- **Transaction Tracing** - Multi-hop pathfinding through complex transaction networks
- **VASP Attribution** - Automated identification of exchanges and service providers
- **Distributed Big Data Analytics** - Hadoop HDFS Parquet storage and Apache Spark transaction processing
- **Machine Learning Wallet Intelligence** - Spark MLlib anomaly detection, supervised classification (`Normal` / `Suspicious` / `High Risk`), and behavioural wallet clustering
- **Risk Assessment** - Intelligent scoring based on transaction patterns and known threat indicators
- **Investigation Reports** - Comprehensive, court-ready documentation

---

## ✨ Key Features

### Core Capabilities
- 🔍 **Automated VASP Attribution** - Identify exchanges linked to unknown wallets
- 🌐 **Multi-Chain Support** - Bitcoin, Ethereum, Tron, BNB Chain, Polygon, and more
- 🕸️ **Interactive Graph Visualization** - Network analysis with 2D/3D views
- ⚡ **Distributed Transaction Processing** - Hadoop HDFS (Parquet) + Apache Spark incremental ingestion and behavioural feature extraction
- 🤖 **Spark MLlib Wallet Intelligence** - Distributed anomaly detection, supervised wallet classification (Random Forest vs GBT vs Logistic Regression), and K-Means behavioural clustering
- 📊 **Risk Scoring** - Automated classification combining deterministic threat intelligence, Neo4j graph evidence, and independent ML signals
- 🔗 **Transaction Tracing** - Multi-hop pathfinding (configurable depth up to 10 hops)
- 📄 **Investigation Reports** - Automated PDF/JSON report generation
- 🔐 **Enterprise Security** - Optional JWT authentication (`AUTH_REQUIRED`), role-based access control

### Technical Highlights
- **High Performance** - Handles 50+ concurrent analyses
- **Scalable Architecture** - Microservices-based design with Docker support
- **Rich Visualizations** - Interactive graphs with React Flow, D3.js, and Three.js
- **API-First Design** - RESTful API with comprehensive documentation
- **Database Flexibility** - PostgreSQL for relational data, Neo4j for graph relationships

---

## 🏗️ Architecture

### System Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                             Frontend Layer                              │
│                    Next.js + React 18 + TypeScript                      │
│                                                                         │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────┐  ┌───────────┐ │
│  │  Dashboard   │  │  Graph View  │  │ Big Data & ML  │  │  Reports  │ │
│  │              │  │   (2D/3D)    │  │  (/bigdata)    │  │  & Cases  │ │
│  └──────────────┘  └──────────────┘  └────────────────┘  └───────────┘ │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ REST API (/api/v1 & /api/v1/bigdata)
┌───────────────────────────────▼─────────────────────────────────────────┐
│                             Backend Layer                               │
│                          FastAPI + Python 3.11                          │
│                                                                         │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────┐ │
│  │   Wallet     │  │ Transaction  │  │    VASP      │  │    Risk     │ │
│  │  Analysis    │  │    Tracer    │  │ Attribution  │  │   Scoring   │ │
│  └──────────────┘  └──────────────┘  └──────────────┘  └─────────────┘ │
│                                                                         │
│  ┌──────────────────────────────┐  ┌──────────────────────────────────┐ │
│  │  Big Data & Async Spark Jobs │  │  Spark MLlib Intelligence Layer  │ │
│  │  (HDFSClient, PySpark ETL)   │  │  (Anomaly, Classifier, K-Means)  │ │
│  └──────────────────────────────┘  └──────────────────────────────────┘ │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │
┌───────────────────────────────▼─────────────────────────────────────────┐
│                       Data & Distributed Compute Layer                  │
│                                                                         │
│  ┌────────────┐  ┌────────────┐  ┌──────────┐  ┌─────────────────────┐ │
│  │ PostgreSQL │  │   Neo4j    │  │  Redis   │  │ Hadoop HDFS + Spark │ │
│  │(Relational)│  │  (Graph)   │  │ (Cache)  │  │ (Parquet + MLlib)   │ │
│  └────────────┘  └────────────┘  └──────────┘  └─────────────────────┘ │
│                                                                         │
│  • Cases/Jobs    • Tx Graphs     • Cache       • Partitioned Parquet   │
│  • VASP DB       • Wallet/VASP   • Task Queue  • Distributed Features  │
│  • Sanctions       Edges + ML                    & Model Registry      │
└─────────────────────────────────────────────────────────────────────────┘
```

### Technology Stack

**Backend**
- **Framework**: FastAPI 0.115 (Python 3.11+)
- **Databases**: PostgreSQL 15, Neo4j 5.15, Redis 7
- **Big Data & Distributed Compute**: Apache Hadoop HDFS 3.3.6 (WebHDFS + Parquet/Snappy), Apache Spark 3.5.3 (PySpark + Spark SQL)
- **Machine Learning**: Spark MLlib (`RandomForestClassifier`, `GBTClassifier`, `LogisticRegression`, `KMeans`), `scikit-learn` (behavioral risk ensemble + Isolation Forest baseline), `matplotlib`
- **ORM**: SQLAlchemy 2.0 with Alembic migrations
- **Task Queue & Async Jobs**: `SparkJobManager` worker pool, Celery with Flower monitoring
- **APIs**: BlockCypher, Etherscan, TronGrid, PolygonScan, BscScan
- **Graph Analysis**: NetworkX, Neo4j Cypher queries

**Frontend**
- **Framework**: Next.js, React 18, TypeScript 5
- **Styling**: TailwindCSS 3.4, Radix UI components
- **Visualizations**: React Flow, Cytoscape, D3.js, Three.js (@react-three/fiber)
- **Charts**: Recharts, Apache ECharts
- **State Management**: Zustand, TanStack Query (React Query)
- **Animations**: Framer Motion

**Infrastructure**
- **Containerization**: Docker 24+, Docker Compose (`postgres`, `neo4j`, `redis`, `hadoop-namenode`, `hadoop-datanode`, `spark-master`, scalable `spark-worker`, `backend`, `frontend`)
- **Web Server**: Uvicorn (ASGI)
- **Monitoring**: Prometheus metrics, Spark Master Web UI (`:8080`), Hadoop NameNode UI (`:9870`)

---

## 🚀 Quick Start

### Prerequisites

- **Python** 3.11 or higher
- **Java** OpenJDK 17 (required for local PySpark 3.5; installed automatically in Docker)
- **Node.js** 18 or higher
- **Docker** & Docker Compose (recommended — includes PostgreSQL, Neo4j, Redis, Hadoop HDFS, and Apache Spark)
- **PostgreSQL** 15+ / **Neo4j** 5.15+ / **Redis** 7+ (if running without Docker)

### Installation

#### Option 1: Using Docker (Recommended)

```bash
# Clone the repository
git clone <repository-url>
cd BlockWeave

# Copy environment configuration
cp backend/.env.example backend/.env

# Edit backend/.env and add your API keys:
# - ETHERSCAN_API_KEY
# - BLOCKCYPHER_API_KEY
# - TRONGRID_API_KEY
# - POLYGONSCAN_API_KEY
# - BSCSCAN_API_KEY

# Start all services (including Hadoop NameNode/DataNode & Spark Master/Worker)
docker compose up -d --build

# Optionally scale Spark workers horizontally
docker compose up -d --scale spark-worker=3

# Run database migrations
docker compose exec backend alembic upgrade head

# Access the application
# Frontend Dashboard:          http://localhost:3000
# Big Data & ML Dashboard:     http://localhost:3000/bigdata
# Backend API & Swagger Docs:  http://localhost:8000/docs
# Neo4j Browser:               http://localhost:7474
# Hadoop NameNode (WebHDFS):   http://localhost:9870
# Apache Spark Master Web UI:  http://localhost:8080
```

#### Option 2: Manual Setup & Local Big Data / ML Pipeline

See **[SETUP.md](SETUP.md)** and **[docs/BIGDATA_ML_ARCHITECTURE.md](docs/BIGDATA_ML_ARCHITECTURE.md)** for detailed instructions.

**Quick steps:**

```bash
# Backend setup
cd backend
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your API keys and database URLs

# Run migrations
alembic upgrade head

# (Optional) Run the end-to-end Spark ETL, MLlib training, evaluation & benchmark script
PYTHONPATH=. python scripts/run_bigdata_ml_pipeline.py

# Start backend
uvicorn src.api.main:app --reload --host 0.0.0.0 --port 8000

# Frontend setup (in new terminal)
cd frontend
npm install
npm run dev
```

### Getting API Keys

All API keys are **free tier** and require simple registration:

- **Etherscan**: https://etherscan.io/myapikey
- **BlockCypher**: https://accounts.blockcypher.com/tokens
- **TronGrid**: https://www.trongrid.io/dashboard/keys
- **PolygonScan**: https://polygonscan.com/myapikey
- **BscScan**: https://bscscan.com/myapikey

> **Note on Etherscan API keys:** Using multiple free-tier Etherscan keys via `backend/eth.env` (see [backend/eth.env.example](backend/eth.env.example)) is for local development and benchmarking only. Production deployments should use a single paid Etherscan API key configured via `ETHERSCAN_API_KEY` in `backend/.env`.

For detailed setup instructions, see **[SETUP.md](SETUP.md)**.

---

## 📁 Project Structure

```
BlockWeave/
├── backend/                    # Python FastAPI backend
│   ├── alembic/               # Database migrations (incl. bigdata_jobs)
│   │   └── versions/          # Migration scripts
│   ├── src/
│   │   ├── api/               # REST API endpoints & JWT auth dependency
│   │   │   ├── routes/        # analysis.py, cases.py, bigdata.py
│   │   │   ├── auth.py        # Optional/enforced Bearer JWT validation
│   │   │   └── main.py        # FastAPI application
│   │   ├── bigdata/           # Hadoop HDFS & Apache Spark processing layer
│   │   │   ├── hdfs_client.py
│   │   │   ├── spark_session.py
│   │   │   ├── transaction_processor.py
│   │   │   ├── feature_extractor.py
│   │   │   ├── job_manager.py
│   │   │   └── jobs/          # transaction_analytics.py, wallet_aggregation.py
│   │   ├── ml/                # Spark MLlib models, registry & evaluation
│   │   │   ├── preprocessing.py
│   │   │   ├── anomaly_detection.py
│   │   │   ├── wallet_classifier.py
│   │   │   ├── wallet_clustering.py
│   │   │   ├── model_evaluation.py
│   │   │   ├── model_registry.py
│   │   │   └── prediction_service.py
│   │   ├── blockchain/        # Blockchain API integrations (BTC, ETH, TRX)
│   │   ├── attribution/       # VASP attribution engine + Spark ML enrichment
│   │   ├── graph/             # Neo4j graph persistence & VASP relationship lookup
│   │   ├── risk/              # Risk scoring algorithms & scikit-learn risk models
│   │   ├── models/            # SQLAlchemy models
│   │   ├── database/          # Database configuration
│   │   └── utils/             # Config, logging & redaction helpers
│   ├── tests/                 # Backend, Big Data, Spark ML & API tests
│   ├── scripts/               # Seeding, harvesting, training & Spark pipeline CLIs
│   ├── docs/bigdata_reports/  # Generated evaluation JSON & Matplotlib PNG charts
│   ├── alembic.ini            # Alembic configuration
│   ├── requirements.txt       # Python dependencies (incl. pyspark, pyarrow, matplotlib)
│   ├── .env.example           # Environment template (incl. Hadoop/Spark settings)
│   └── ALEMBIC_GUIDE.md       # Migration guide
│
├── frontend/                  # Next.js + React frontend
│   ├── src/
│   │   ├── app/              # Next.js app routes
│   │   │   ├── bigdata/      # Big Data & ML Intelligence dashboard (/bigdata)
│   │   │   ├── graph/        # Interactive transaction graph (/graph)
│   │   │   ├── analysis/     # Analysis detail pages
│   │   │   └── cases/        # Case management (/cases)
│   │   ├── components/       # React components (layout, panels, graph, visualizations)
│   │   ├── lib/              # Typed API client (src/lib/api.ts)
│   │   └── styles/           # Global design tokens
│   ├── package.json          # Node dependencies
│   └── tsconfig.json         # TypeScript config
│
├── infra/                     # Big Data infrastructure configs
│   ├── hadoop/               # core-site.xml, hdfs-site.xml
│   └── spark/                # spark-defaults.conf
│
├── docs/                      # Architecture & algorithm documentation
│   ├── BIGDATA_ML_ARCHITECTURE.md
│   └── SCORING_ALGORITHMS.md
├── docker-compose.yml         # Full stack incl. Hadoop HDFS & Apache Spark
├── README.md                  # This file
└── SETUP.md                   # Detailed setup guide
```

---

## 🎨 Features Overview

### Dashboard
- **Real-time Metrics** - Active cases, analyses in progress, system health
- **Quick Analysis** - Fast wallet lookup with instant results
- **Recent Activity** - Timeline of recent investigations and findings
- **Statistics** - Visual analytics of wallet types, risk levels, and trends

### Graph Visualization
- **2D Interactive Network** - Physics-based force-directed graph
- **3D Exploration Mode** - Three.js powered 3D transaction visualization  
- **Timeline View** - Chronological transaction flow
- **Heat Map** - Risk density visualization

**Interactive Features:**
- Node inspection with detailed tooltips
- Path highlighting between wallets
- Filter by amount, date, risk level, entity type
- Zoom, pan, and search capabilities
- Export graph as PNG/SVG

### Analysis Engine
- **Multi-hop Traversal** - BFS algorithm with configurable depth
- **VASP Identification** - Pattern matching against known exchange clusters
- **Risk Assessment** - Multi-factor scoring based on behavior patterns
- **Cross-chain Support** - Unified analysis across different blockchains
- **Sanction Checking** - Automatic flagging of blacklisted addresses

### Reports & Export
- **PDF Reports** - Professional investigation reports with graphs and metrics
- **JSON Export** - Machine-readable data for further analysis
- **CSV Export** - Transaction lists and wallet details
- **Graph Images** - High-resolution visualization exports

---

## 🔬 Core Algorithms

### 1. VASP Attribution Algorithm

Identifies the Virtual Asset Service Provider associated with a cryptocurrency wallet.

```python
Input: wallet_address, blockchain, max_depth
Output: {vasp_name, confidence_score, transaction_path, hop_count}

Algorithm:
1. Direct Lookup: Check if wallet exists in VASP cluster database
   - If found: Return with 100% confidence
   
2. BFS Traversal: Search transaction graph (up to max_depth hops)
   - Extract all outgoing/incoming transactions
   - Follow transaction chain to known VASP deposit addresses
   - Track path and hop distance
   
3. Confidence Scoring (multiplicative base + direction-aware address-type bonus, capped at 100%):
   confidence = base_hop * (cluster_confidence / 100) * amount_factor * time_recency * wallet_age + address_type_bonus

   Base confidence by hop distance:
   - Hop 0 (direct): 100%
   - Hop 1: 90%
   - Hop 2: 75%
   - Hop 3: 60%
   - Hop 4: 45%
   - Hop 5: 35% (decreases 5% per additional hop, floor 20%)

   Multipliers:
   - Cluster quality: cluster_confidence / 100 (e.g. 0.90–0.95 for verified public labels)
   - Amount significance: 1.0 (≥10 ETH), 0.98 (≥1 ETH), 0.95 (≥0.1 ETH), 0.92 (<0.1 ETH)
   - Verification recency: 1.0 (≤30d), 0.98 (≤90d), 0.95 (≤180d or unverified), 0.92 (≤365d), min 0.85
   - Wallet age (when known): 1.0 (≥365d) down to 0.95 (<30d)

   Direction-aware address-type bonus (percentage points on 0–100 scale):
   - Outgoing / direct match: deposit +5.0%, hot_wallet +4.0%, cold_wallet +2.5%
   - Incoming (funding source / withdrawal): hot_wallet +4.0%, cold_wallet +0.0%, deposit +0.0%

4. Return best match with highest confidence score (preferring fewer hops on ties)
```

### 2. Risk Scoring System

Multi-factor risk assessment (0-100 scale):

| Factor | Score |
|--------|-------|
| Direct match to OFAC / exploit / terrorism address | +95 |
| 1-hop exposure to sanctioned / high-risk addresses | +40 to +55 |
| Darknet marketplace / mixer direct sanction | +85 |
| Known ransomware / drainer wallet | +90 |
| Direct privacy mixer contract usage (e.g. Tornado Cash) | +40 to +65 |
| Mixer exposure (2-hop, bounded top-25 outgoing scan) | +20 to +30 |
| Sanctioned exposure (2-hop, bounded top-25 outgoing scan) | +15 to +25 |
| High-risk non-KYC swapper / laundering bridge | +15 to +30 |
| Rapid balance depletion / high-value dispersal | +15 to +25 |
| High-frequency / structuring / rapid movement | +10 to +20 |

**Risk Levels:**
- **Low**: 0-30
- **Medium**: 31-60
- **High**: 61-80
- **Critical**: 81-100

### 3. Transaction Tracing

Breadth-First Search with intelligent pruning:

```python
Features:
- Configurable depth limit (default: 5-10 hops)
- Amount threshold filtering (ignore dust transactions)
- Time-based pruning (focus on recent activity)
- Cross-chain bridge detection
- Mixer identification and flagging
- Circular transaction detection
```

### 4. Big Data & Spark MLlib Pipeline

The distributed analytics and ML layer (`backend/src/bigdata/` and `backend/src/ml/`) processes blockchain transactions stored as partitioned Parquet in Hadoop HDFS (with explicit `local_fallback` when offline) and exposes live intelligence through `/api/v1/bigdata/*` and the `/bigdata` dashboard:

- **Incremental Ingestion (`TransactionProcessor`)**: Validates multi-chain addresses (`ethereum`, `bitcoin`, `tron`, `bnb`, `polygon`) and transaction fields, deduplicates via distributed Spark `left_anti` joins, and persists Snappy-compressed Parquet with per-network block watermarks.
- **Distributed Feature Extraction (`SparkFeatureExtractor`)**: Computes 19 wallet-level behavioural features via Spark SQL aggregations and Window functions (incoming/outgoing counts & volumes, volume ratio, unique counterparties, frequency, mean inter-tx interval, hourly Shannon entropy, night ratio, fees, and known suspicious counterparty interaction counts).
- **Anomaly Detection (`SparkAnomalyDetector`)**: Implements distributed **Spark MLlib K-Means Centroid-Distance Anomaly Detection** (documented alternative since Spark MLlib 3.5 has no native Isolation Forest) calibrated to a 0–100 score, benchmarked alongside `scikit-learn`'s `IsolationForest`.
- **Supervised Wallet Classification (`SparkWalletClassifier`)**: Trains and compares Spark MLlib **Random Forest**, **Gradient-Boosted Trees**, and **Logistic Regression** on BlockWeave's genuinely harvested 333-wallet Ethereum mainnet dataset (`risk_training_dataset_eth_v4.json`, 255 train / 78 stratified test holdout):
  - `random_forest` (selected): Accuracy **0.8205**, Precision **0.8262**, Recall **0.8205**, F1 **0.8212**, ROC-AUC **0.8740**
  - `gradient_boosted_trees`: Accuracy **0.8077**, F1 **0.8085**, ROC-AUC **0.8576**
  - `logistic_regression`: Accuracy **0.7692**, F1 **0.7692**, ROC-AUC **0.8583**
- **Behavioural Wallet Clustering (`SparkWalletClusterer`)**: Spark MLlib K-Means (`k=5` on `303,367` real Ethereum mainnet wallets, Silhouette **0.3896**; `k=4` on 333-wallet labelled benchmark, Silhouette **0.4569**). Cluster similarity is explicitly documented as behavioural only and **never** establishes common ownership.
- **Parallel 1M+ Real Ethereum Mainnet Collector (`eth_parallel_collector.py` / `scripts/fetch_ethereum_100k.py`)**: Uses multi-key Etherscan V2 concurrency (`eth_getBlockByNumber`), per-key adaptive rate limiting (`2.2 req/s` under the `3/sec` free-tier cap), exponential backoff, non-overlapping block chunks, and resumable Snappy Parquet checkpointing. Collected **1,044,184 unique real Ethereum transactions** (`5,100` contiguous blocks, `303,367` unique wallets, `0` duplicates, `0` failed blocks, `115 MB` Parquet) at **2,445.83 tx/s**; at **1,000,000 real transactions**, Spark (`local[*]`) ran **`5.48×` faster** than Python (**`0.3720s` / `2,688,172 tx/s`** vs `2.0370s` / `490,918 tx/s`).
- **VASP Attribution Separation**: `AttributionService.enrich_with_spark_ml()` keeps VASP attribution confidence and ML anomaly/classification metrics strictly separate — an anomaly score alone never establishes VASP ownership.

**Key Big Data & ML API Endpoints** (`/api/v1/bigdata`):
- `GET /status` — Hadoop HDFS connectivity, Spark runtime status, storage metrics, registered models
- `POST /jobs/analyze`, `GET /jobs`, `GET /jobs/{job_id}` — Non-blocking asynchronous Spark job submission and polling
- `POST /ingest`, `GET /analytics` — Incremental Parquet ingestion and distributed transaction analytics
- `GET /wallets/{address}/features`, `GET /wallets/{address}/intelligence` — Behavioural features and combined ML + Neo4j/VASP context
- `GET /anomalies`, `GET /classifications`, `GET /clusters`, `GET /evaluation`, `GET /charts/{chart_name}`

For full measured benchmarks, dataset licensing notes, and troubleshooting, see **[docs/BIGDATA_ML_ARCHITECTURE.md](docs/BIGDATA_ML_ARCHITECTURE.md)**.

---

## 🧪 Testing

### Backend Tests

```bash
cd backend
source venv/bin/activate

# Run all backend tests
PYTHONPATH=. pytest tests/ -v

# Run Big Data, Spark ML, Parallel Collector, API & E2E integration tests
PYTHONPATH=. pytest tests/test_eth_parallel_collector.py tests/test_bigdata_ingestion.py tests/test_bigdata_features.py tests/test_spark_ml.py tests/test_bigdata_api_and_e2e.py -v

# Run with coverage
PYTHONPATH=. pytest tests/ -v --cov=src --cov-report=html
```

### Frontend Verification

```bash
cd frontend

# TypeScript type-check & production build
npm run type-check
npm run build
```

### Test Coverage Targets

- Backend: > 80% code coverage
- Frontend: > 70% code coverage
- API endpoints: 100% coverage
- Critical algorithms: 100% coverage

---

## 📈 Performance

Measured on Ethereum mainnet test wallet `0x098B716B8Aaf21512996dC57EB0615e2383E2f96` (Ronin Bridge exploiter: 247 nodes, 667 txs, 7 Etherscan V2 keys, Redis running, Neo4j stopped):

| Metric | Target | Measured | Notes |
|--------|--------|----------|-------|
| Full wallet analysis (hop-2 OFF, Neo4j stopped) | < 30s | **11.5–17.0s** | Attribution trace `5.7–12.6s` + Risk scoring `3.7–4.4s`; Neo4j offline check cached once (`≤ 1.5s` timeout, 0 per-request retries) |
| Full wallet analysis (hop-2 ON, cold top-25) | < 30s | **19.5–22.8s** | Down from `68–97s` before Neo4j caching & 7-key parallel hop-2 |
| Full wallet analysis (hop-2 ON, warm cache) | < 15s | **10.1–10.9s** | 25/25 hop-2 counterparties served from Redis |
| Hop-2 exposure scan (cold top-25, 7 Etherscan keys) | < 5s | **5.52s** (typical) / **4.15s** (normal EOAs) | Down from `29.14s` single-key (`50` cold calls: `25 eth_getCode` + `25 txlist`; `24/25` Ronin counterparties finish in `3.9s`, while 1 heavy-calldata counterparty `0xb66cd96667` adds `1.9–5.5s` Etherscan tail latency) |
| Hop-2 exposure scan (warm Redis cache) | < 100ms | **5–12ms** | 0 Etherscan API calls (`25/25` cache hits) |
| Spark vs Python feature extraction (1,000,000 real ETH txs) | > 2× speedup | **0.372s** (`2.69M tx/s`, **5.48×** faster) | vs `2.037s` pure Python (`490.9k tx/s`) |
| Parallel ETH block ingestion (7 Etherscan V2 keys) | > 1,000 tx/s | **2,445.83 tx/s** | `1,044,184` unique real txs (`5,100` blocks, `0` duplicates, `0` failed blocks) |

**Optimizations:**
- 7-key parallel Etherscan V2 hop-2 scanning via `KeyRateLimiter` + `AdaptiveThrottleGate` and shared HTTP keep-alive sessions
- Redis caching for hop-2 counterparty scans (24h TTL) and `eth_getCode` contract checks (7d TTL)
- Once-per-process Neo4j connectivity check (`≤ 1.5s` timeout) — offline Neo4j skips graph enrichment with a single warning and zero per-request retries
- Smart contract (`eth_getCode != "0x"`) and high-fan-out (`> 500` unique counterparties) hop-2 expansion filtering
- Hub-aware WebGL graph rendering (`Key entities` default for `> 100` nodes, single `InstancedMesh` arrowheads, 2D screen-space edge picking)

---

## 🔐 Security & Compliance

### Security Features
- **Authentication**: JWT tokens with refresh mechanism
- **Authorization**: Role-Based Access Control (RBAC)
  - Admin: Full system access
  - Investigator: Case management and analysis
  - Analyst: Read-only analysis access
- **Encryption**: 
  - Data at rest: AES-256
  - Data in transit: TLS 1.3
- **API Security**: 
  - Rate limiting per user/IP
  - Input validation and sanitization
  - CORS configuration
  - SQL injection prevention (parameterized queries)
- **Audit Logging**: All critical actions logged with timestamps

### Best Practices
- Environment variables for sensitive configuration
- No hardcoded credentials
- Regular dependency updates
- Secure password hashing (bcrypt)
- Session management with expiration
- HTTPS enforcement in production

---

## 📚 Documentation

- **[docs/BIGDATA_ML_ARCHITECTURE.md](docs/BIGDATA_ML_ARCHITECTURE.md)** - Hadoop HDFS, Apache Spark, Spark MLlib models, benchmarks, dataset licensing & troubleshooting
- **[docs/SCORING_ALGORITHMS.md](docs/SCORING_ALGORITHMS.md)** - Attribution confidence and risk scoring methodology
- **[SETUP.md](SETUP.md)** - Complete setup guide for Ubuntu and Windows
- **[backend/ALEMBIC_GUIDE.md](backend/ALEMBIC_GUIDE.md)** - Database migration guide
- **[API Documentation](http://localhost:8000/docs)** - Interactive API docs (Swagger)

---

## 🔄 Development Workflow

### Adding a New Feature

1. **Create a branch**
   ```bash
   git checkout -b feature/new-feature-name
   ```

2. **Make changes**
   - Update models if needed (`src/models/__init__.py`)
   - Create migration if models changed
     ```bash
     alembic revision --autogenerate -m "Add new feature"
     alembic upgrade head
     ```
   - Implement feature logic
   - Add tests

3. **Test changes**
   ```bash
   pytest tests/ -v
   npm run test
   ```

4. **Commit and push**
   ```bash
   git add .
   git commit -m "Add: Description of new feature"
   git push origin feature/new-feature-name
   ```

5. **Create Pull Request**

### Database Schema Changes

See **[backend/ALEMBIC_GUIDE.md](backend/ALEMBIC_GUIDE.md)** for detailed migration workflow.

---

## 🚀 Deployment

### Production Checklist

- [ ] Update environment variables in `.env`
- [ ] Change `SECRET_KEY` to a strong random value
- [ ] Set `ENV=production`
- [ ] Enable HTTPS/TLS
- [ ] Configure proper CORS origins
- [ ] Set up database backups
- [ ] Configure monitoring and alerting
- [ ] Review and apply rate limits
- [ ] Test database migrations on staging
- [ ] Set up log aggregation

### Docker Deployment

```bash
# Build images
docker-compose build

# Start services
docker-compose up -d

# Check logs
docker-compose logs -f

# Stop services
docker-compose down

# Reset everything (including volumes)
docker-compose down -v
```

---

## 🤝 Contributing

We welcome contributions! Please follow these guidelines:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/AmazingFeature`)
3. Make your changes
4. Add tests for new functionality
5. Ensure all tests pass
6. Commit your changes (`git commit -m 'Add: AmazingFeature'`)
7. Push to the branch (`git push origin feature/AmazingFeature`)
8. Open a Pull Request

### Code Style

- **Python**: Follow PEP 8, use `black` for formatting
- **TypeScript**: Follow project ESLint configuration
- **Commits**: Use conventional commit messages (Add:, Fix:, Update:, etc.)

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

## 🙏 Acknowledgments

- Blockchain intelligence community for VASP cluster data
- Open-source contributors of FastAPI, Next.js, and related frameworks
- Neo4j for graph database technology
- All blockchain API providers (Etherscan, BlockCypher, TronGrid, etc.)

---

## 🚨 Legal Disclaimer

This software is designed for authorized law enforcement investigations and cybercrime research. 

**Prohibited Uses:**
- Unauthorized surveillance or monitoring
- Privacy violations
- Malicious purposes
- Unauthorized access to systems or data

Users must comply with all applicable laws and regulations including data protection laws, computer fraud laws, and cryptocurrency regulations in their jurisdiction.

---

## 📞 Support

For questions, issues, or contributions:

- **Issues**: [GitHub Issues](https://github.com/your-org/SIH/issues)
- **Documentation**: [Project Documentation](./docs/)
- **API Help**: http://localhost:8000/docs

---

**Modern Blockchain Intelligence Platform for Law Enforcement**
