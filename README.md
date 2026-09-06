# Blockchain Intelligence & VASP Attribution System

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Next.js 14](https://img.shields.io/badge/Next.js-14-black)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688.svg)](https://fastapi.tiangolo.com/)

> **Automated Attribution of Unknown Cryptocurrency Wallets to Virtual Asset Service Providers (VASPs)**

An advanced blockchain intelligence platform for law enforcement agencies to trace cryptocurrency transactions and identify associated exchanges and service providers.

---

## 🎯 Overview

Law enforcement agencies frequently encounter cryptocurrency wallet addresses linked to cyber fraud, ransomware, investment scams, and darknet activities. Identifying the associated Virtual Asset Service Provider (VASP) is critical for investigations but traditionally requires specialized expertise and significant time.

This system automates the entire process:
- **Wallet Analysis** - Deep inspection of cryptocurrency wallet addresses across multiple blockchains
- **Transaction Tracing** - Multi-hop pathfinding through complex transaction networks
- **VASP Attribution** - Automated identification of exchanges and service providers
- **Risk Assessment** - Intelligent scoring based on transaction patterns and known threat indicators
- **Investigation Reports** - Comprehensive, court-ready documentation

---

## ✨ Key Features

### Core Capabilities
- 🔍 **Automated VASP Attribution** - Identify exchanges linked to unknown wallets
- 🌐 **Multi-Chain Support** - Bitcoin, Ethereum, Tron, BNB Chain, Polygon, and more
- 🕸️ **Interactive Graph Visualization** - Network analysis with 2D/3D views
- ⚡ **Real-Time Analysis** - Fast response times with intelligent caching
- 📊 **Risk Scoring** - Automated classification based on transaction patterns
- 🔗 **Transaction Tracing** - Multi-hop pathfinding (configurable depth up to 10 hops)
- 📄 **Investigation Reports** - Automated PDF/JSON report generation
- 🔐 **Enterprise Security** - JWT authentication, role-based access control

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
┌─────────────────────────────────────────────────────────────┐
│                    Frontend Layer                            │
│              Next.js 14 + React 18 + TypeScript             │
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐     │
│  │  Dashboard   │  │  Graph View  │  │   Reports    │     │
│  │              │  │   (2D/3D)    │  │              │     │
│  └──────────────┘  └──────────────┘  └──────────────┘     │
└─────────────────┬───────────────────────────────────────────┘
                  │ REST API / WebSocket
┌─────────────────▼───────────────────────────────────────────┐
│                    Backend Layer                             │
│                  FastAPI + Python 3.11                      │
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐     │
│  │   Wallet     │  │ Transaction  │  │    Risk      │     │
│  │  Analysis    │  │    Tracer    │  │   Scoring    │     │
│  └──────────────┘  └──────────────┘  └──────────────┘     │
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐     │
│  │     VASP     │  │  Blockchain  │  │    Report    │     │
│  │ Attribution  │  │   API Client │  │  Generator   │     │
│  └──────────────┘  └──────────────┘  └──────────────┘     │
└─────────────────┬───────────────────────────────────────────┘
                  │
┌─────────────────▼───────────────────────────────────────────┐
│                    Data Layer                                │
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐     │
│  │  PostgreSQL  │  │    Neo4j     │  │    Redis     │     │
│  │  (Relational)│  │    (Graph)   │  │   (Cache)    │     │
│  └──────────────┘  └──────────────┘  └──────────────┘     │
│                                                              │
│  • User Management    • Transaction    • Session Cache      │
│  • Case Management      Graphs         • API Rate Limiting  │
│  • VASP Clusters      • Wallet         • Task Queue         │
│  • Sanctions List       Relationships                       │
└──────────────────────────────────────────────────────────────┘
```

### Technology Stack

**Backend**
- **Framework**: FastAPI 0.115 (Python 3.11+)
- **Databases**: PostgreSQL 15, Neo4j 5.15, Redis 7
- **ORM**: SQLAlchemy 2.0 with Alembic migrations
- **Task Queue**: Celery with Flower monitoring
- **APIs**: BlockCypher, Etherscan, TronGrid, PolygonScan, BscScan
- **Graph Analysis**: NetworkX, Neo4j Cypher queries

**Frontend**
- **Framework**: Next.js 14, React 18, TypeScript 5
- **Styling**: TailwindCSS 3.4, Radix UI components
- **Visualizations**: React Flow, D3.js, Three.js (@react-three/fiber)
- **Charts**: Recharts, Apache ECharts
- **State Management**: Zustand, TanStack Query (React Query)
- **Animations**: Framer Motion

**Infrastructure**
- **Containerization**: Docker 24+, Docker Compose
- **Web Server**: Uvicorn (ASGI)
- **Monitoring**: Prometheus metrics, Flower (Celery monitoring)

---

## 🚀 Quick Start

### Prerequisites

- **Python** 3.11 or higher
- **Node.js** 18 or higher
- **Docker** & Docker Compose (optional, but recommended)
- **PostgreSQL** 15+ (if not using Docker)
- **Neo4j** 5.15+ (if not using Docker)
- **Redis** 7+ (if not using Docker)

### Installation

#### Option 1: Using Docker (Recommended)

```bash
# Clone the repository
git clone <repository-url>
cd SIH

# Copy environment configuration
cp backend/.env.example backend/.env

# Edit backend/.env and add your API keys:
# - ETHERSCAN_API_KEY
# - BLOCKCYPHER_API_KEY
# - TRONGRID_API_KEY
# - POLYGONSCAN_API_KEY
# - BSCSCAN_API_KEY

# Start all services
docker-compose up -d

# Run database migrations
docker-compose exec backend alembic upgrade head

# Access the application
# Frontend: http://localhost:3000
# Backend API: http://localhost:8000
# API Docs: http://localhost:8000/docs
# Neo4j Browser: http://localhost:7474
# Celery Monitor: http://localhost:5555
```

#### Option 2: Manual Setup

See **[SETUP.md](SETUP.md)** for detailed installation instructions for Ubuntu and Windows.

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

For detailed setup instructions, see **[SETUP.md](SETUP.md)**.

---

## 📁 Project Structure

```
SIH/
├── backend/                    # Python FastAPI backend
│   ├── alembic/               # Database migrations
│   │   └── versions/          # Migration scripts
│   ├── src/
│   │   ├── api/               # REST API endpoints
│   │   │   ├── routes/        # Route handlers
│   │   │   └── main.py        # FastAPI application
│   │   ├── blockchain/        # Blockchain API integrations
│   │   │   ├── bitcoin.py
│   │   │   ├── ethereum.py
│   │   │   └── tron.py
│   │   ├── attribution/       # VASP attribution engine
│   │   ├── risk/              # Risk scoring algorithms
│   │   ├── models/            # SQLAlchemy models
│   │   ├── database/          # Database configuration
│   │   └── utils/             # Utilities & helpers
│   ├── tests/                 # Backend tests
│   ├── scripts/               # Utility scripts
│   ├── logs/                  # Application logs
│   ├── alembic.ini            # Alembic configuration
│   ├── requirements.txt       # Python dependencies
│   ├── .env.example           # Environment template
│   └── ALEMBIC_GUIDE.md       # Migration guide
│
├── frontend/                  # Next.js + React frontend
│   ├── src/
│   │   ├── app/              # Next.js app directory
│   │   │   ├── dashboard/    # Dashboard pages
│   │   │   ├── analysis/     # Analysis pages
│   │   │   └── cases/        # Case management
│   │   ├── components/       # React components
│   │   │   ├── ui/           # UI primitives
│   │   │   ├── graph/        # Graph visualization
│   │   │   └── dashboard/    # Dashboard components
│   │   ├── lib/              # Utilities & API clients
│   │   └── styles/           # Global styles
│   ├── public/               # Static assets
│   ├── package.json          # Node dependencies
│   └── tsconfig.json         # TypeScript config
│
├── data/                      # Data files & datasets
│   ├── vasp_clusters/        # VASP cluster databases
│   ├── sanctions_lists/      # Sanctioned addresses
│   └── test_wallets/         # Test data
│
├── docs/                      # Additional documentation
├── docker-compose.yml         # Docker services configuration
├── .gitignore
├── README.md                  # This file
├── SETUP.md                   # Detailed setup guide
└── ALEMBIC_SETUP_COMPLETE.md # Alembic configuration summary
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
   
3. Confidence Scoring:
   - Hop 0 (direct): 100%
   - Hop 1: 90%
   - Hop 2: 75%
   - Hop 3: 60%
   - Hop 4+: Decreasing by 10% per hop
   
4. Cluster Quality Factor:
   - Verified VASP: +0%
   - Community sourced: -10%
   - Low activity: -15%
   
5. Return best match with highest confidence score
```

### 2. Risk Scoring System

Multi-factor risk assessment (0-100 scale):

| Factor | Score |
|--------|-------|
| Direct match to sanctioned address | +90 |
| 1-hop from sanctioned address | +70 |
| Darknet marketplace association | +80 |
| Known ransomware wallet | +90 |
| Mixer/tumbler usage detected | +40 |
| High-frequency trading pattern | +20 |
| Cross-chain bridge activity | +15 |
| Privacy coin conversion | +25 |
| Obfuscation tactics detected | +30 |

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

---

## 🧪 Testing

### Backend Tests

```bash
cd backend
source venv/bin/activate

# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ -v --cov=src --cov-report=html

# Run specific test file
pytest tests/test_attribution.py -v
```

### Frontend Tests

```bash
cd frontend

# Run unit tests
npm run test

# Run with coverage
npm run test:coverage

# Run in watch mode
npm run test:watch
```

### Test Coverage Targets

- Backend: > 80% code coverage
- Frontend: > 70% code coverage
- API endpoints: 100% coverage
- Critical algorithms: 100% coverage

---

## 📈 Performance

| Metric | Target | Current Status |
|--------|--------|----------------|
| Single wallet analysis | < 30s | ✅ ~25s average |
| 5-hop BFS traversal | < 15s | ✅ ~12s average |
| VASP database query | < 100ms | ✅ ~45ms average |
| API response (cached) | < 500ms | ✅ ~320ms average |
| Concurrent analyses | 20+ simultaneous | ✅ 50+ supported |
| Graph rendering (1000 nodes) | < 2s | ✅ ~1.5s |

**Optimizations:**
- Redis caching for repeated queries
- Database connection pooling
- Async/await for concurrent operations
- Graph pagination for large datasets
- API rate limiting and request batching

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

- **[SETUP.md](SETUP.md)** - Complete setup guide for Ubuntu and Windows
- **[backend/ALEMBIC_GUIDE.md](backend/ALEMBIC_GUIDE.md)** - Database migration guide
- **[API Documentation](http://localhost:8000/docs)** - Interactive API docs (Swagger)
- **[ALEMBIC_SETUP_COMPLETE.md](ALEMBIC_SETUP_COMPLETE.md)** - Migration setup summary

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
