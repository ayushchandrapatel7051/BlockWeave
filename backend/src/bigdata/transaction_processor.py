"""
Distributed blockchain transaction ingestion, validation, and Parquet storage.

Converts transactions from existing BlockWeave blockchain clients (Bitcoin,
Ethereum, Tron, BNB Chain, Polygon) or external datasets into a standardized
Spark schema, validates addresses and fields, performs incremental deduplicated
ingestion into HDFS Parquet partitions, and runs distributed analytics without
collecting large datasets into driver memory.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from src.bigdata.hdfs_client import HDFSClient, get_hdfs_client
from src.bigdata.spark_session import get_spark_session
from src.blockchain.base import Transaction
from src.utils.logger import logger

SUPPORTED_NETWORKS = frozenset({"ethereum", "bitcoin", "tron", "bnb", "polygon"})

_EVM_ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
_BTC_LEGACY_RE = re.compile(r"^[13][a-km-zA-HJ-NP-Z1-9]{25,34}$")
_BTC_BECH32_RE = re.compile(r"^(bc1|tb1)[a-zA-HJ-NP-Z0-9]{25,87}$")
_TRON_ADDRESS_RE = re.compile(r"^T[1-9A-HJ-NP-Za-km-z]{33}$")

RAW_TRANSACTIONS_PARQUET_PATH = "raw/transactions_parquet"
RAW_BATCHES_DIR = "raw/batches"
INGESTION_STATE_PATH = "metadata/ingestion_state.json"


def validate_blockchain_address(address: Optional[str], network: str) -> bool:
    """Validate an address format for the given blockchain network."""
    if not address or not isinstance(address, str):
        return False
    addr = address.strip()
    net = (network or "").strip().lower()
    if net in ("ethereum", "bnb", "polygon"):
        return bool(_EVM_ADDRESS_RE.match(addr))
    if net == "bitcoin":
        return bool(_BTC_LEGACY_RE.match(addr) or _BTC_BECH32_RE.match(addr))
    if net == "tron":
        return bool(_TRON_ADDRESS_RE.match(addr))
    return False


def normalize_address(address: str, network: str) -> str:
    """Normalize address casing while preserving case-sensitive Base58 chains."""
    addr = address.strip()
    net = (network or "").strip().lower()
    if net in ("ethereum", "bnb", "polygon"):
        return addr.lower()
    if net == "bitcoin" and addr.lower().startswith(("bc1", "tb1")):
        return addr.lower()
    return addr


def _parse_timestamp(value: Any) -> Optional[datetime]:
    """Parse datetime, unix epoch (s or ms), or ISO-8601 string into UTC datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts < 0:
            return None
        # Convert milliseconds to seconds when needed
        if ts > 1e12:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OSError, OverflowError, ValueError):
            return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.isdigit():
            return _parse_timestamp(int(text))
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                return dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            return None
    return None


def standardize_transaction_record(
    raw: Any,
    default_network: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Validate and convert a `Transaction` dataclass or raw dict into standard schema.

    Returns `(record, None)` on success or `(None, reason)` if malformed.
    """
    if isinstance(raw, Transaction):
        network = (default_network or "ethereum").strip().lower()
        tx_hash = raw.tx_hash
        sender = raw.from_address
        receiver = raw.to_address
        amount = raw.value
        ts = raw.timestamp
        fee = raw.fee
        block_number = raw.block_number
        asset = raw.asset
    elif isinstance(raw, dict):
        network = (
            raw.get("network")
            or raw.get("blockchain_network")
            or raw.get("chain")
            or default_network
            or ""
        ).strip().lower()
        tx_hash = raw.get("tx_hash") or raw.get("transaction_hash") or raw.get("hash")
        sender = raw.get("sender_address") or raw.get("from_address") or raw.get("from")
        receiver = raw.get("receiver_address") or raw.get("to_address") or raw.get("to")
        amount = raw.get("amount", raw.get("value", raw.get("transaction_amount")))
        ts = raw.get("timestamp", raw.get("transaction_timestamp"))
        fee = raw.get("fee", raw.get("transaction_fee", 0.0))
        block_number = raw.get("block_number", raw.get("blockNumber", 0))
        asset = raw.get("asset")
    else:
        return None, "unsupported_record_type"

    if network not in SUPPORTED_NETWORKS:
        return None, f"unsupported_network:{network}"
    if not tx_hash or not isinstance(tx_hash, str) or not tx_hash.strip():
        return None, "missing_tx_hash"
    if not validate_blockchain_address(sender, network):
        return None, "invalid_sender_address"
    if not validate_blockchain_address(receiver, network):
        return None, "invalid_receiver_address"

    try:
        amount_f = float(amount)
    except (TypeError, ValueError):
        return None, "invalid_amount"
    if amount_f < 0 or amount_f != amount_f:  # NaN check
        return None, "negative_or_nan_amount"

    try:
        fee_f = float(fee if fee is not None else 0.0)
    except (TypeError, ValueError):
        return None, "invalid_fee"
    if fee_f < 0 or fee_f != fee_f:
        return None, "negative_or_nan_fee"

    try:
        block_i = int(block_number if block_number is not None else 0)
    except (TypeError, ValueError):
        return None, "invalid_block_number"
    if block_i < 0:
        return None, "negative_block_number"

    parsed_ts = _parse_timestamp(ts)
    if parsed_ts is None:
        return None, "invalid_timestamp"

    return (
        {
            "tx_hash": tx_hash.strip(),
            "network": network,
            "sender_address": normalize_address(sender, network),
            "receiver_address": normalize_address(receiver, network),
            "amount": amount_f,
            "timestamp": parsed_ts,  # timezone-aware UTC so PySpark never shifts by host TZ
            "fee": fee_f,
            "block_number": block_i,
            "asset": str(asset).upper() if asset else _default_asset_for_network(network),
        },
        None,
    )


def _default_asset_for_network(network: str) -> str:
    return {
        "ethereum": "ETH",
        "bitcoin": "BTC",
        "tron": "TRX",
        "bnb": "BNB",
        "polygon": "MATIC",
    }.get(network, "UNKNOWN")


def get_transaction_spark_schema():
    """Return the canonical PySpark StructType for blockchain transactions."""
    from pyspark.sql.types import (
        DoubleType,
        LongType,
        StringType,
        StructField,
        StructType,
        TimestampType,
    )

    return StructType(
        [
            StructField("tx_hash", StringType(), nullable=False),
            StructField("network", StringType(), nullable=False),
            StructField("sender_address", StringType(), nullable=False),
            StructField("receiver_address", StringType(), nullable=False),
            StructField("amount", DoubleType(), nullable=False),
            StructField("timestamp", TimestampType(), nullable=False),
            StructField("fee", DoubleType(), nullable=False),
            StructField("block_number", LongType(), nullable=False),
            StructField("asset", StringType(), nullable=True),
        ]
    )


class TransactionProcessor:
    """Distributed blockchain transaction ingestion & Parquet analytics engine."""

    def __init__(
        self,
        hdfs_client: Optional[HDFSClient] = None,
        spark_session=None,
    ):
        self.hdfs = hdfs_client or get_hdfs_client()
        self._spark = spark_session

    @property
    def spark(self):
        if self._spark is None:
            self._spark = get_spark_session()
        return self._spark

    # ------------------------------------------------------------------
    # Ingestion state / watermarks
    # ------------------------------------------------------------------
    def _load_ingestion_state(self) -> Dict[str, Any]:
        if self.hdfs.exists(INGESTION_STATE_PATH):
            try:
                return self.hdfs.read_json(INGESTION_STATE_PATH)
            except Exception as exc:
                logger.warning(f"Failed to read ingestion state: {exc}")
        return {
            "total_ingested_records": 0,
            "batches": [],
            "watermarks": {},  # network -> {"max_block_number": int, "last_ingested_at": iso}
        }

    def _save_ingestion_state(self, state: Dict[str, Any]) -> None:
        self.hdfs.write_json(INGESTION_STATE_PATH, state, overwrite=True)

    def get_ingestion_state(self) -> Dict[str, Any]:
        return self._load_ingestion_state()

    # ------------------------------------------------------------------
    # Standardized ingestion (incremental & deduplicated)
    # ------------------------------------------------------------------
    def ingest_transactions(
        self,
        records: Sequence[Any],
        default_network: Optional[str] = None,
        source_label: str = "api_ingestion",
        archive_raw_batch: bool = True,
    ) -> Dict[str, Any]:
        """Validate, deduplicate incrementally, and persist transactions as Parquet.

        Previously processed `(network, tx_hash)` pairs are skipped via a
        distributed Spark `left_anti` join against the existing Parquet dataset.
        """
        started = time.perf_counter()
        valid_rows: List[Dict[str, Any]] = []
        rejected_reasons: Dict[str, int] = {}

        for raw in records:
            std, err = standardize_transaction_record(raw, default_network=default_network)
            if err is not None or std is None:
                reason = err or "unknown_error"
                rejected_reasons[reason] = rejected_reasons.get(reason, 0) + 1
            else:
                valid_rows.append(std)

        batch_id = f"{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"

        if not valid_rows:
            return {
                "batch_id": batch_id,
                "source": source_label,
                "input_count": len(records),
                "valid_count": 0,
                "rejected_count": len(records),
                "rejected_reasons": rejected_reasons,
                "new_records_ingested": 0,
                "duplicate_records_skipped": 0,
                "duration_seconds": round(time.perf_counter() - started, 4),
                "storage_backend": self.hdfs.get_status(force_refresh=False)["storage_backend"],
            }

        if archive_raw_batch:
            jsonl_lines = [
                json.dumps(
                    {
                        **row,
                        "timestamp": row["timestamp"].isoformat(),
                    }
                )
                for row in valid_rows
            ]
            self.hdfs.write_bytes(
                f"{RAW_BATCHES_DIR}/{batch_id}.jsonl",
                ("\n".join(jsonl_lines) + "\n").encode("utf-8"),
                overwrite=True,
            )

        schema = get_transaction_spark_schema()
        incoming_df = self.spark.createDataFrame(valid_rows, schema=schema).dropDuplicates(
            ["network", "tx_hash"]
        )
        deduped_in_batch = incoming_df.count()

        parquet_uri = self.hdfs.resolve_spark_path(RAW_TRANSACTIONS_PARQUET_PATH)
        has_existing = self._parquet_exists()

        if has_existing:
            existing_keys = (
                self.spark.read.parquet(parquet_uri)
                .select("network", "tx_hash")
                .dropDuplicates()
            )
            new_df = incoming_df.join(
                existing_keys, on=["network", "tx_hash"], how="left_anti"
            )
        else:
            new_df = incoming_df

        new_df = new_df.cache()
        try:
            from pyspark.sql import functions as F

            new_count = new_df.count()
            skipped_duplicates = len(valid_rows) - new_count

            # Compute per-network watermarks BEFORE appending to parquet_uri so
            # any lineage re-evaluation of the left_anti join never sees newly written rows.
            watermark_rows = (
                new_df.groupBy("network")
                .agg(
                    F.max("block_number").alias("max_block"),
                    F.count("*").alias("count"),
                )
                .collect()
                if new_count > 0
                else []
            )

            if new_count > 0:
                (
                    new_df.write.mode("append")
                    .partitionBy("network")
                    .parquet(parquet_uri)
                )
        finally:
            new_df.unpersist()

        duration = round(time.perf_counter() - started, 4)
        now_iso = datetime.utcnow().isoformat() + "Z"

        state = self._load_ingestion_state()
        watermarks = state.setdefault("watermarks", {})
        for row in watermark_rows:
            net = row["network"]
            prev_max = int(watermarks.get(net, {}).get("max_block_number", 0))
            watermarks[net] = {
                "max_block_number": max(prev_max, int(row["max_block"] or 0)),
                "last_ingested_at": now_iso,
                "records_added_last_batch": int(row["count"]),
            }

        state["total_ingested_records"] = int(state.get("total_ingested_records", 0)) + int(
            new_count
        )
        batches = state.setdefault("batches", [])
        batches.append(
            {
                "batch_id": batch_id,
                "source": source_label,
                "timestamp": now_iso,
                "input_count": len(records),
                "valid_count": len(valid_rows),
                "deduped_in_batch": int(deduped_in_batch),
                "new_records_ingested": int(new_count),
                "duplicate_records_skipped": int(skipped_duplicates),
                "rejected_count": len(records) - len(valid_rows),
                "duration_seconds": duration,
            }
        )
        # Keep the last 100 batch records for growth analytics
        state["batches"] = batches[-100:]
        self._save_ingestion_state(state)

        storage_info = self.hdfs.get_status(force_refresh=False)
        logger.info(
            f"Ingested batch {batch_id}: new={new_count}, skipped_dup={skipped_duplicates}, "
            f"rejected={len(records) - len(valid_rows)}, duration={duration}s "
            f"({storage_info['storage_backend']})"
        )

        return {
            "batch_id": batch_id,
            "source": source_label,
            "input_count": len(records),
            "valid_count": len(valid_rows),
            "rejected_count": len(records) - len(valid_rows),
            "rejected_reasons": rejected_reasons,
            "new_records_ingested": int(new_count),
            "duplicate_records_skipped": int(skipped_duplicates),
            "parquet_path": parquet_uri,
            "duration_seconds": duration,
            "storage_backend": storage_info["storage_backend"],
            "hdfs_connected": storage_info["hdfs_connected"],
        }

    def ingest_parquet_directory(
        self,
        directory_path: str,
        default_network: Optional[str] = None,
        source_label: str = "parquet_directory_ingestion",
    ) -> Dict[str, Any]:
        """Distributed ingestion of a directory of Parquet files without driver collect."""
        df = self.spark.read.parquet(directory_path)
        return self._ingest_spark_dataframe(
            df,
            default_network=default_network,
            source_label=source_label,
        )

    def ingest_from_parquet_or_json_file(
        self,
        file_path: str,
        default_network: Optional[str] = None,
        source_label: str = "file_ingestion",
    ) -> Dict[str, Any]:
        """Ingest transactions from a local or HDFS JSONL/JSON/CSV/Parquet file or Parquet dir."""
        import os

        lower = file_path.lower()
        if lower.endswith(".parquet") or os.path.isdir(file_path):
            return self._ingest_spark_dataframe(
                self.spark.read.parquet(file_path),
                default_network=default_network,
                source_label=source_label,
            )
        if lower.endswith(".csv"):
            df = self.spark.read.option("header", "true").option("inferSchema", "true").csv(file_path)
            return self._ingest_spark_dataframe(
                df, default_network=default_network, source_label=source_label
            )

        with open(file_path, "r", encoding="utf-8") as fh:
            text = fh.read().strip()
        if not text:
            return self.ingest_transactions([], default_network=default_network, source_label=source_label)
        if lower.endswith(".jsonl") or lower.endswith(".ndjson"):
            records = [json.loads(line) for line in text.splitlines() if line.strip()]
        elif text.startswith("["):
            records = json.loads(text)
        else:
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict) and "transactions" in parsed:
                    records = parsed["transactions"]
                else:
                    records = [parsed]
            except json.JSONDecodeError:
                records = [json.loads(line) for line in text.splitlines() if line.strip()]
        return self.ingest_transactions(
            records, default_network=default_network, source_label=source_label
        )

    def _ingest_spark_dataframe(
        self,
        df,
        default_network: Optional[str] = None,
        source_label: str = "spark_df_ingestion",
    ) -> Dict[str, Any]:
        """Distributed ingestion directly from a Spark DataFrame without driver collect."""
        from pyspark.sql import functions as F
        from pyspark.sql.types import DoubleType, LongType, TimestampType

        started = time.perf_counter()
        batch_id = f"{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"

        # Normalize column aliases
        alias_map = {
            "transaction_hash": "tx_hash",
            "hash": "tx_hash",
            "blockchain_network": "network",
            "chain": "network",
            "from_address": "sender_address",
            "from": "sender_address",
            "to_address": "receiver_address",
            "to": "receiver_address",
            "value": "amount",
            "transaction_amount": "amount",
            "transaction_timestamp": "timestamp",
            "transaction_fee": "fee",
            "blockNumber": "block_number",
        }
        for old_name, new_name in alias_map.items():
            if old_name in df.columns and new_name not in df.columns:
                df = df.withColumnRenamed(old_name, new_name)

        if "network" not in df.columns:
            df = df.withColumn("network", F.lit((default_network or "ethereum").lower()))
        if "fee" not in df.columns:
            df = df.withColumn("fee", F.lit(0.0))
        if "block_number" not in df.columns:
            df = df.withColumn("block_number", F.lit(0))
        if "asset" not in df.columns:
            df = df.withColumn("asset", F.lit(None).cast("string"))

        input_count = df.count()

        std_df = (
            df.select(
                F.trim(F.col("tx_hash").cast("string")).alias("tx_hash"),
                F.lower(F.trim(F.col("network").cast("string"))).alias("network"),
                F.trim(F.col("sender_address").cast("string")).alias("sender_address"),
                F.trim(F.col("receiver_address").cast("string")).alias("receiver_address"),
                F.col("amount").cast(DoubleType()).alias("amount"),
                F.col("timestamp").cast(TimestampType()).alias("timestamp"),
                F.coalesce(F.col("fee").cast(DoubleType()), F.lit(0.0)).alias("fee"),
                F.coalesce(F.col("block_number").cast(LongType()), F.lit(0)).alias("block_number"),
                F.col("asset").cast("string").alias("asset"),
            )
            .filter(
                F.col("tx_hash").isNotNull()
                & (F.length("tx_hash") > 0)
                & F.col("network").isin(list(SUPPORTED_NETWORKS))
                & F.col("sender_address").isNotNull()
                & F.col("receiver_address").isNotNull()
                & F.col("amount").isNotNull()
                & (F.col("amount") >= 0.0)
                & (F.col("fee") >= 0.0)
                & (F.col("block_number") >= 0)
                & F.col("timestamp").isNotNull()
            )
            .withColumn(
                "sender_address",
                F.when(
                    F.col("network").isin("ethereum", "bnb", "polygon"),
                    F.lower(F.col("sender_address")),
                ).otherwise(F.col("sender_address")),
            )
            .withColumn(
                "receiver_address",
                F.when(
                    F.col("network").isin("ethereum", "bnb", "polygon"),
                    F.lower(F.col("receiver_address")),
                ).otherwise(F.col("receiver_address")),
            )
            .dropDuplicates(["network", "tx_hash"])
        )

        valid_count = std_df.count()
        parquet_uri = self.hdfs.resolve_spark_path(RAW_TRANSACTIONS_PARQUET_PATH)

        if self._parquet_exists():
            existing_keys = (
                self.spark.read.parquet(parquet_uri)
                .select("network", "tx_hash")
                .dropDuplicates()
            )
            new_df = std_df.join(existing_keys, on=["network", "tx_hash"], how="left_anti")
        else:
            new_df = std_df

        new_df = new_df.cache()
        try:
            new_count = new_df.count()
            watermark_rows = (
                new_df.groupBy("network")
                .agg(
                    F.max("block_number").alias("max_block"),
                    F.count("*").alias("count"),
                )
                .collect()
                if new_count > 0
                else []
            )
            if new_count > 0:
                new_df.write.mode("append").partitionBy("network").parquet(parquet_uri)
        finally:
            new_df.unpersist()

        duration = round(time.perf_counter() - started, 4)
        now_iso = datetime.utcnow().isoformat() + "Z"
        state = self._load_ingestion_state()
        watermarks = state.setdefault("watermarks", {})
        for row in watermark_rows:
            net = row["network"]
            prev_max = int(watermarks.get(net, {}).get("max_block_number", 0))
            watermarks[net] = {
                "max_block_number": max(prev_max, int(row["max_block"] or 0)),
                "last_ingested_at": now_iso,
                "records_added_last_batch": int(row["count"]),
            }

        state["total_ingested_records"] = int(state.get("total_ingested_records", 0)) + int(
            new_count
        )
        state.setdefault("batches", []).append(
            {
                "batch_id": batch_id,
                "source": source_label,
                "timestamp": now_iso,
                "input_count": int(input_count),
                "valid_count": int(valid_count),
                "new_records_ingested": int(new_count),
                "duplicate_records_skipped": int(valid_count - new_count),
                "rejected_count": int(input_count - valid_count),
                "duration_seconds": duration,
            }
        )
        state["batches"] = state["batches"][-100:]
        self._save_ingestion_state(state)

        storage_info = self.hdfs.get_status(force_refresh=False)
        return {
            "batch_id": batch_id,
            "source": source_label,
            "input_count": int(input_count),
            "valid_count": int(valid_count),
            "rejected_count": int(input_count - valid_count),
            "new_records_ingested": int(new_count),
            "duplicate_records_skipped": int(valid_count - new_count),
            "parquet_path": parquet_uri,
            "duration_seconds": duration,
            "storage_backend": storage_info["storage_backend"],
            "hdfs_connected": storage_info["hdfs_connected"],
        }

    # ------------------------------------------------------------------
    # Reading stored Parquet datasets
    # ------------------------------------------------------------------
    def _parquet_exists(self) -> bool:
        if not self.hdfs.exists(RAW_TRANSACTIONS_PARQUET_PATH):
            return False
        entries = self.hdfs.list_status(RAW_TRANSACTIONS_PARQUET_PATH)
        return len(entries) > 0

    def read_transactions_df(self, network: Optional[str] = None):
        """Return a Spark DataFrame over the stored Parquet transactions."""
        if not self._parquet_exists():
            return self.spark.createDataFrame([], schema=get_transaction_spark_schema())
        parquet_uri = self.hdfs.resolve_spark_path(RAW_TRANSACTIONS_PARQUET_PATH)
        df = self.spark.read.parquet(parquet_uri)
        if network:
            from pyspark.sql import functions as F

            df = df.filter(F.col("network") == network.strip().lower())
        return df

    async def collect_from_blockchain_api(
        self,
        wallet_address: str,
        chain: str,
        limit: int = 200,
    ) -> Dict[str, Any]:
        """Fetch transactions via existing BlockchainFactory and ingest into Parquet."""
        from src.blockchain import BlockchainFactory

        api = BlockchainFactory.create(chain)
        if not api.validate_address(wallet_address):
            raise ValueError(f"Invalid {chain} wallet address: {wallet_address}")

        if chain.lower() == "ethereum" and hasattr(api, "get_full_history"):
            txs = await api.get_full_history(
                wallet_address,
                tx_limit=limit,
                internal_limit=min(limit, 200),
                erc20_limit=min(limit, 200),
            )
        else:
            txs = await api.get_transactions(wallet_address, limit=limit)

        return self.ingest_transactions(
            txs,
            default_network=chain.lower(),
            source_label=f"blockchain_api:{chain.lower()}:{wallet_address}",
        )
