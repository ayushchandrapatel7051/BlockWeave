# BlockWeave Big Data & Machine Learning Architecture

This document describes the **Hadoop HDFS**, **Apache Spark (PySpark)**, and **Spark MLlib** extension to the **Blockchain Intelligence & VASP Attribution System (BlockWeave)**.

---

## 1. System Architecture

The Big Data & ML layer extends the existing FastAPI + PostgreSQL + Neo4j + Redis + Next.js architecture modularly without rewriting existing blockchain connectors, transaction tracing, or VASP attribution engines:

```
Blockchain Clients (BTC / ETH / TRX / BNB / Polygon) & Dataset Loaders
        │
        ▼
[TransactionProcessor]  ── Schema validation, address checks, incremental left_anti dedup
        │
        ▼
[Hadoop HDFS (Parquet)] ── /blockweave/raw/transactions_parquet (partitioned by network, Snappy)
        │                  (explicit local_fallback when NameNode is offline in dev/test)
        ▼
[Apache Spark Jobs]     ── Transaction Analytics + Distributed Wallet Feature Extraction
        │                  (/blockweave/processed/wallet_features_parquet)
        ▼
[Spark MLlib Pipeline]  ── 1. Distributed K-Means Centroid-Distance Anomaly Detection
        │                  2. Supervised Wallet Classification (RF vs GBT vs Logistic Regression)
        │                  3. K-Means Behavioural Wallet Clustering (Silhouette evaluated)
        │                  (/blockweave/processed/wallet_predictions_parquet + ModelRegistry)
        ▼
[AttributionService + Neo4j]
        │  • VASP attribution confidence = derived ONLY from traced graph paths & VASP DB
        │  • ML anomaly / classification / cluster = kept strictly separate investigative metrics
        │  • Neo4j Wallet nodes annotated additively (never altering VASP ownership edges)
        ▼
[FastAPI /api/v1/bigdata/*] ── Async SparkJobManager + JWT AuthContext
        │
        ▼
[Next.js Dashboard (/bigdata & /graph RightPanel)]
```

---

## 2. Hadoop HDFS & Apache Spark Infrastructure (Docker Compose)

`docker-compose.yml` adds four distributed services alongside PostgreSQL, Neo4j, Redis, FastAPI, and Next.js:

| Service | Image | Ports | Purpose |
| :--- | :--- | :--- | :--- |
| `hadoop-namenode` | `apache/hadoop:3.3.6` | `9870` (WebHDFS UI/REST), `9000` (HDFS RPC) | HDFS metadata & WebHDFS gateway |
| `hadoop-datanode` | `apache/hadoop:3.3.6` | `9864` (DataNode HTTP) | Distributed HDFS block storage |
| `spark-master` | `backend/Dockerfile` Spark target (PySpark 3.5.3) | `7077` (Spark RPC), `8080` (Master Web UI) | Standalone Spark cluster coordinator |
| `spark-worker` | `backend/Dockerfile` Spark target (PySpark 3.5.3) | `8081-8089:8081` (scalable range) | Distributed Spark executor worker |

Compose sets Hadoop configuration through the NameNode and DataNode environment. The Spark services mount `infra/spark/spark-defaults.conf`. The Uvicorn container and Spark executors use the same Python 3.11 and PySpark 3.5.3 dependencies.

### Startup & Scaling Commands

```bash
# Start full stack (Postgres, Neo4j, Redis, Hadoop HDFS, Spark, Backend, Frontend)
docker compose up -d --build

# Scale Spark workers horizontally (standalone cluster supports N workers)
docker compose up -d --scale spark-worker=3

# Verify service health
curl http://localhost:9870/webhdfs/v1/?op=LISTSTATUS   # Hadoop WebHDFS
curl http://localhost:8000/api/v1/bigdata/status       # BlockWeave Big Data status
```

### Environment Variables

Defined in `backend/.env.example` and `backend/src/utils/config.py`:

- `HDFS_NAMENODE_URL` (default `hdfs://localhost:9000`, Docker: `hdfs://hadoop-namenode:9000`)
- `HDFS_WEBHDFS_URL` (default `http://localhost:9870`, Docker: `http://hadoop-namenode:9870`)
- `HDFS_USER` (default `hadoop`)
- `HDFS_BASE_PATH` (default `/blockweave`)
- `BIGDATA_ALLOW_LOCAL_FALLBACK` (default `true` — falls back cleanly to `BIGDATA_LOCAL_FALLBACK_DIR` when HDFS is not running, always reporting `hdfs_connected: false` and `storage_backend: "local_fallback"`)
- `SPARK_MASTER_URL` (default `local[*]`, Docker: `spark://spark-master:7077`)
- `SPARK_DRIVER_MEMORY`, `SPARK_EXECUTOR_MEMORY`, `SPARK_SHUFFLE_PARTITIONS`
- `BIGDATA_ML_MODEL_DIR` (default `models/spark_ml`)
- `BIGDATA_REPORTS_DIR` (default `docs/bigdata_reports`)
- `AUTH_REQUIRED` (default `false` to preserve unauthenticated MVP routes; set `true` to require Bearer JWT tokens)

### Local Development & Troubleshooting

1. **Java Compatibility (JDK 17 vs JDK 22+):** PySpark 3.5.3 requires Java 8, 11, or 17 and fails on JDK 22+ (`Subject.getSubject` removal). `backend/src/bigdata/spark_session.py` automatically detects an installed JDK 17 (`/usr/lib/jvm/java-17-openjdk-amd64`) and sets `JAVA_HOME` if the default system JDK is > 21. In Docker, `backend/Dockerfile` installs `openjdk-17-jre-headless`.
2. **HDFS Safe Mode on First Boot:** Newly formatted NameNodes may remain in safe mode for ~15–20 seconds while DataNodes register. Check `docker compose logs hadoop-namenode`.
3. **Spark Worker Memory Limits:** Adjust `SPARK_WORKER_CORES` and `SPARK_WORKER_MEMORY` in `docker-compose.yml` to match host RAM before scaling workers.
4. **Database Migrations:** On a native install, run `python -m scripts.alembic_preflight` followed by `python -m alembic upgrade head` inside `backend/`. Docker runs both before starting Uvicorn.

---

## 3. Datasets & Licensing Assessment

| Dataset | Source & License | Role in BlockWeave |
| :--- | :--- | :--- |
| **BlockWeave Harvested Ethereum Dataset (`backend/data/risk_training_dataset_eth_v4.json`)** | Harvested directly from Ethereum mainnet via Etherscan V2 + public OFAC/exploit registries (`333` real wallets: `160` confirmed sanctioned/exploit, `173` ambient mainnet) | **Primary genuine labelled dataset** used for Spark MLlib supervised training, holdout evaluation, and anomaly evaluation |
| **Elliptic Bitcoin Transaction Dataset** | Kaggle (`ellipticco/elliptic-data-set`, 203,769 Bitcoin transactions, 166 features, licit/illicit/unknown labels). License: **Elliptic academic/non-commercial research terms** (requires Kaggle account acceptance; not redistributed in git) | Supported via external Parquet/CSV ingestion (`TransactionProcessor.ingest_from_parquet_or_json_file`) once downloaded by the operator |
| **Google BigQuery Public Crypto Datasets (`bigquery-public-data.crypto_ethereum`, `crypto_bitcoin`)** | Public on-chain ledger data (Apache 2.0 / public domain chain state; BigQuery query quotas apply) | Exportable to Parquet and directly ingestible into `/blockweave/raw/transactions_parquet` |
| **Local Sample Multi-Chain Fixture (`backend/data/sample_transactions.jsonl`)** | Generated deterministically by `backend/scripts/generate_sample_transactions.py` (`503` standardized tx across ETH, BTC, TRX, BNB, Polygon) | **Local pipeline testing & UI ingestion fixture ONLY** — never used to report supervised accuracy |

---

## 4. Machine Learning Algorithms & Analytical Boundaries

### A. Anomaly Detection (`backend/src/ml/anomaly_detection.py`)
- **Algorithm Implemented:** **Distributed Spark MLlib K-Means Centroid-Distance Anomaly Detection (`spark_mllib_kmeans_distance`)**.
- **Why:** Apache Spark MLlib 3.5 does not include a built-in `IsolationForest` estimator. Using a Spark MLlib `Pipeline` (`Imputer` → `VectorAssembler` → `StandardScaler` → `KMeans`), every wallet's Euclidean distance to its nearest cluster centroid is computed in distributed Spark transformations and calibrated against empirical distance quantiles (`approxQuantile`) into a `0–100` anomaly score.
- **Comparison:** `scikit-learn`'s `IsolationForest` (`sklearn_isolation_forest`) is run alongside on the same genuine labelled holdout set in `model_evaluation.py` for transparent comparison.

### B. Supervised Wallet Classification (`backend/src/ml/wallet_classifier.py`)
- **Algorithms Compared in Spark MLlib:**
  1. `RandomForestClassifier` (60 trees, maxDepth=6)
  2. `GBTClassifier` (Gradient-Boosted Trees, maxIter=30, maxDepth=5; uses `OneVsRest` automatically for 3+ classes)
  3. `LogisticRegression` (L1/L2 ElasticNet regularization)
- **Categories:** Predictions map to `Normal`, `Suspicious`, and `High Risk` via calibrated probability thresholds (or direct 3-class labels when supplied).

### C. Behavioural Wallet Clustering (`backend/src/ml/wallet_clustering.py`)
- **Algorithm:** Spark MLlib `KMeans` (`k=4`) evaluated with Spark `ClusteringEvaluator` (`silhouette`).
- **Non-Ownership Policy:** Behavioural clusters reflect similar transaction statistics only and **never** establish common ownership or shared entity control.

### D. VASP Attribution Integration & Separation Policy (`backend/src/attribution/__init__.py`)
- `AttributionService.enrich_with_spark_ml()` connects transaction extraction, Spark ML scoring, and Neo4j graph context (`Neo4jGraphStore.annotate_wallet_ml()` & `get_wallet_vasp_relationships()`).
- **Strict Separation:** `attribution.confidence_score` is computed exclusively from traced transaction paths and verified VASP cluster records. Spark ML anomaly scores and clusters are returned in a separate `ml_intelligence` block and **never** establish VASP ownership on their own.

---

## 5. Measured Evaluation & Benchmark Results

All metrics below were measured empirically by `backend/scripts/run_bigdata_ml_pipeline.py` on **2026-11-29** (Spark `3.5.3`, `local[*]`, Java 17) and persisted to `backend/docs/bigdata_reports/latest_evaluation.json` alongside Matplotlib PNG charts (`model_comparison.png`, `roc_curves.png`, `confusion_matrix.png`, `spark_vs_python_benchmark.png`).

### Supervised Classification (Genuine 333-Wallet Ethereum Dataset, Stratified 75/25 Holdout: 255 Train / 78 Test)

| Spark MLlib Algorithm | Accuracy | Precision | Recall | F1-Score | ROC-AUC | Train Time |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`random_forest`** (Selected) | **0.8205** | **0.8262** | **0.8205** | **0.8212** | **0.8740** | 3.82s |
| `gradient_boosted_trees` | 0.8077 | 0.8159 | 0.8077 | 0.8085 | 0.8576 | — |
| `logistic_regression` | 0.7692 | 0.7949 | 0.7692 | 0.7692 | 0.8583 | — |

- Best model (`random_forest`) holdout confusion matrix: `[[29, 5], [9, 35]]` (Normal vs High Risk).
- Unsupervised Spark K-Means Distance Anomaly Detection evaluated against the 333 genuine labels: **ROC-AUC = 0.7940**, **PR-AUC = 0.7879**, Precision = 0.8654, Recall = 0.2812, F1 = 0.4245 (at 15% contamination cutoff).
- Comparative `scikit-learn` Isolation Forest on a stratified 25% holdout (`84` wallets, `40` positive): **ROC-AUC = 0.7778**, **PR-AUC = 0.7385**, Precision = 0.8000, Recall = 0.3000, F1 = 0.4364, CM = `[[41, 3], [28, 12]]`.
- Behavioural K-Means Clustering (`k=4`): **Silhouette Score = 0.4569**.

### Measured Benchmark: Single-Threaded Python vs Apache Spark on 1.04M Real Ethereum Mainnet Parquet Transactions (Local Mode)

Measured by `backend/scripts/fetch_ethereum_100k.py` on **1,044,184 unique real Ethereum mainnet transactions** (`5,100` contiguous blocks `26,516,669–26,521,768`, resumed seamlessly from the `124,903`-tx checkpoint to fetch `919,281` additional transactions in `375.86s` at `2,445.83 tx/s` / `12.24 req/s` across all 7 Etherscan V2 keys with `4,597/4,601` calls succeeding, `3` transient rate-limit retries, `0` failed blocks, `0` duplicate hashes, and `3,822` contract deployments excluded):

| Dataset Size (Real ETH Txs) | Python Time | Python Throughput | Spark Time (`local[*]`, 4g heap) | Spark Throughput | Spark Speedup |
| :---: | :---: | :---: | :---: | :---: | :---: |
| 1,000 | 0.0017s | 588,235 tx/s | 0.1037s | 9,643 tx/s | 0.02× |
| 10,000 | 0.1510s | 66,225 tx/s | **0.0818s** | **122,249 tx/s** | **1.85×** |
| 100,000 | 0.2674s | 373,972 tx/s | **0.1214s** | **823,723 tx/s** | **2.20×** |
| 500,000 | 1.1586s | 431,555 tx/s | **0.2072s** | **2,413,127 tx/s** | **5.59×** |
| **1,000,000** | 2.0370s | 490,918 tx/s | **0.3720s** | **2,688,172 tx/s** | **5.48×** |

- **Live 1.04M-Tx Corpus Analytics & Unsupervised Spark MLlib Fit (303,367 Real Ethereum Wallets):**
  - Incremental `left_anti` Parquet ingestion (`919,281` new, `124,903` duplicates skipped): **`7.90s`** (`115 MB` Snappy Parquet).
  - Spark SQL data quality validation (`1,044,512` Ethereum rows, `0` duplicates, `0` null/format/range violations, `580,814.88 ETH` total volume): **`all_checks_passed: true`**.
  - Distributed Spark SQL analytics over `1,044,687` stored transactions (`303,411` total unique wallets): **`2.85s`** (**`366,634 tx/s`**).
  - Distributed 19-feature wallet extraction with `160` real sanctions/exploit addresses in the broadcast watchlist: **`6.68s`** (**`156,325 tx/s`**, `28 MB` Parquet).
  - Unsupervised Spark K-Means Centroid-Distance Anomaly Detector (`k=6`, `contamination=0.05`) calibrated directly on `303,367` real Ethereum mainnet wallets: threshold `4.2159`, **`18,108 / 303,411`** (~5.97%) wallets flagged anomalous; full batch scoring completed in **`9.62s`** (`31 MB` Parquet).
  - Unsupervised Spark K-Means Behavioural Clusterer (`k=5`) on `303,367` real Ethereum wallets: **Silhouette Score = `0.3896`**, separating high-activity multi-counterparty hubs (`Cluster 2`: `3,080` wallets, avg `95.2` tx / `363.2 ETH`; `Cluster 3`: `17,260` wallets, avg `72.9` tx) from standard activity wallets (`Clusters 0, 1, 4`: `283,027` wallets, avg `1.1–3.2` tx).
  - **Domain Transparency:** The supervised classifier remains strictly trained on the `333` genuinely labelled full-history Ethereum wallets (`risk_training_dataset_eth_v4.json`, zero fabricated labels); short-window block-slice wallets exhibit natural covariate shift on lifetime features compared to full-history wallet investigations.
- **Measured Observation:** Above 10k rows, Spark's JVM task-scheduling overhead is completely amortized; at **`N=1,000,000` real Ethereum transactions**, Spark (`local[*]`) runs **`5.48×` faster** than single-process Python (`0.3720s` vs `2.0370s`, **2.69M tx/s**).
- **Theoretical Expectation (Not Measured Locally):** On multi-worker standalone/YARN clusters processing 10M+ transactions exceeding single-machine RAM, pure Python hits OOM limits while Spark scales horizontally across workers reading partitioned HDFS Parquet files out-of-core.

---

## 6. Known Limitations & Items Not Executed Locally

- **Live Docker Hadoop/Spark Cluster Execution:** `docker-compose.yml` was validated via `docker compose config`, and WebHDFS REST paths were unit-tested with mocked NameNode responses, while local pipeline runs used Spark `local[*]` and explicit `local_fallback` Parquet storage because Docker containers were not started during this session.
- **Public Multi-Million-Row Dataset Ingestion:** External datasets such as the Elliptic Bitcoin Dataset require manual Kaggle license acceptance and download before ingestion.
- **Authentication Enforcement:** `AUTH_REQUIRED` defaults to `false` to preserve compatibility with existing unauthenticated MVP endpoints (`/api/v1/analyze`, `/api/v1/cases`); operators deploying to production should enable `AUTH_REQUIRED=true` and provision JWT-issuing login endpoints for the frontend.
