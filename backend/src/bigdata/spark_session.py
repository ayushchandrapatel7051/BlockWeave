"""
Managed Apache SparkSession factory for BlockWeave.

Supports both standalone Spark clusters (`spark://spark-master:7077`) and local
embedded execution (`local[*]`), with automatic Java 17 compatibility resolution
and HDFS integration.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from src.utils.config import settings
from src.utils.logger import logger


def _parse_java_major(java_bin: str) -> Optional[int]:
    """Return the major JDK version for a given `java` executable."""
    try:
        proc = subprocess.run(
            [java_bin, "-version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        output = (proc.stderr or "") + "\n" + (proc.stdout or "")
        match = re.search(r'version\s+"(\d+)(?:\.(\d+))?', output)
        if not match:
            return None
        major = int(match.group(1))
        if major == 1 and match.group(2):
            return int(match.group(2))
        return major
    except Exception:
        return None


def ensure_compatible_java_home() -> Optional[str]:
    """Ensure JAVA_HOME points to a PySpark 3.5 compatible JDK (8, 11, or 17).

    Spark 3.5 fails on JDK 22+ due to removed Subject/SecurityManager APIs.
    If the active Java is incompatible and an installed JDK 17/11 exists on the
    host (e.g. `/usr/lib/jvm/java-17-openjdk-amd64`), select it automatically.
    """
    current_home = os.environ.get("JAVA_HOME")
    current_java = (
        str(Path(current_home) / "bin" / "java") if current_home else "java"
    )
    current_major = _parse_java_major(current_java)
    if current_major is not None and 8 <= current_major <= 21:
        return current_home

    candidate_roots = [
        Path("/usr/lib/jvm/java-17-openjdk-amd64"),
        Path("/usr/lib/jvm/java-17-openjdk-arm64"),
        Path("/usr/lib/jvm/openjdk-17"),
        Path("/usr/lib/jvm/java-11-openjdk-amd64"),
        Path("/usr/lib/jvm/java-11-openjdk-arm64"),
    ]
    jvm_dir = Path("/usr/lib/jvm")
    if jvm_dir.exists():
        for entry in sorted(jvm_dir.iterdir()):
            if "17" in entry.name or "11" in entry.name:
                if entry not in candidate_roots:
                    candidate_roots.append(entry)

    for candidate in candidate_roots:
        java_bin = candidate / "bin" / "java"
        if java_bin.exists():
            major = _parse_java_major(str(java_bin))
            if major is not None and 8 <= major <= 21:
                os.environ["JAVA_HOME"] = str(candidate)
                os.environ["PATH"] = f"{candidate / 'bin'}:{os.environ.get('PATH', '')}"
                logger.info(
                    f"Selected Spark-compatible JAVA_HOME={candidate} (Java {major}, "
                    f"default Java was {current_major})"
                )
                return str(candidate)

    return current_home


class SparkSessionManager:
    """Thread-safe lifecycle manager for a single SparkSession."""

    _lock = threading.Lock()
    _session = None
    _active_master: Optional[str] = None
    _fallback_reason: Optional[str] = None

    @classmethod
    def get_session(
        cls,
        app_name: Optional[str] = None,
        master: Optional[str] = None,
        extra_conf: Optional[Dict[str, str]] = None,
    ):
        """Return an active SparkSession, initializing it lazily if needed."""
        with cls._lock:
            if cls._session is not None:
                try:
                    # Verify SparkContext is still alive
                    sc = cls._session.sparkContext
                    if not sc._jsc.sc().isStopped():
                        return cls._session
                except Exception:
                    cls._session = None

            ensure_compatible_java_home()
            os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
            os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)

            from pyspark.sql import SparkSession

            target_app = app_name or settings.SPARK_APP_NAME
            target_master = master or settings.SPARK_MASTER_URL
            cls._fallback_reason = None

            def _build(master_url: str):
                builder = (
                    SparkSession.builder.appName(target_app)
                    .master(master_url)
                    .config("spark.driver.memory", settings.SPARK_DRIVER_MEMORY)
                    .config("spark.executor.memory", settings.SPARK_EXECUTOR_MEMORY)
                    .config(
                        "spark.sql.shuffle.partitions",
                        str(settings.SPARK_SHUFFLE_PARTITIONS),
                    )
                    .config("spark.sql.adaptive.enabled", "true")
                    .config("spark.sql.parquet.compression.codec", "snappy")
                    .config("spark.sql.session.timeZone", "UTC")
                    .config("spark.ui.showConsoleProgress", "false")
                    .config(
                        "spark.hadoop.dfs.client.use.datanode.hostname", "true"
                    )
                )
                # Only bind fs.defaultFS to HDFS when HDFS is actually reachable
                from src.bigdata.hdfs_client import get_hdfs_client

                if get_hdfs_client().is_hdfs_available():
                    builder = builder.config(
                        "spark.hadoop.fs.defaultFS", settings.HDFS_NAMENODE_URL
                    )
                if extra_conf:
                    for key, value in extra_conf.items():
                        builder = builder.config(key, value)
                return builder.getOrCreate()

            try:
                session = _build(target_master)
                cls._active_master = target_master
            except Exception as exc:
                if (
                    target_master.startswith("spark://")
                    and settings.BIGDATA_ALLOW_LOCAL_FALLBACK
                ):
                    logger.warning(
                        f"Spark cluster master {target_master} unreachable ({exc}); "
                        f"falling back to local[*]"
                    )
                    cls._fallback_reason = str(exc)
                    session = _build("local[*]")
                    cls._active_master = "local[*]"
                else:
                    raise

            session.sparkContext.setLogLevel("WARN")
            cls._session = session
            logger.info(
                f"SparkSession ready: app={target_app}, master={cls._active_master}, "
                f"version={session.version}"
            )
            return cls._session

    @classmethod
    def stop(cls) -> None:
        """Stop the active SparkSession cleanly."""
        with cls._lock:
            if cls._session is not None:
                try:
                    cls._session.stop()
                except Exception as exc:
                    logger.warning(f"Error stopping SparkSession: {exc}")
                finally:
                    cls._session = None
                    cls._active_master = None

    @classmethod
    def get_status(cls, initialize: bool = False) -> Dict[str, Any]:
        """Report current Spark runtime status without fabricating cluster state."""
        if initialize and cls._session is None:
            try:
                cls.get_session()
            except Exception as exc:
                return {
                    "spark_available": False,
                    "error": str(exc),
                    "configured_master": settings.SPARK_MASTER_URL,
                }

        if cls._session is None:
            return {
                "spark_available": True,
                "session_active": False,
                "configured_master": settings.SPARK_MASTER_URL,
                "active_master": None,
                "app_name": settings.SPARK_APP_NAME,
                "java_home": os.environ.get("JAVA_HOME"),
            }

        sc = cls._session.sparkContext
        return {
            "spark_available": True,
            "session_active": True,
            "spark_version": cls._session.version,
            "configured_master": settings.SPARK_MASTER_URL,
            "active_master": sc.master,
            "app_id": sc.applicationId,
            "app_name": sc.appName,
            "default_parallelism": sc.defaultParallelism,
            "fallback_reason": cls._fallback_reason,
            "java_home": os.environ.get("JAVA_HOME"),
        }


def get_spark_session(
    app_name: Optional[str] = None,
    master: Optional[str] = None,
    extra_conf: Optional[Dict[str, str]] = None,
):
    """Convenience wrapper around SparkSessionManager.get_session."""
    return SparkSessionManager.get_session(
        app_name=app_name, master=master, extra_conf=extra_conf
    )


def get_spark_status(initialize: bool = False) -> Dict[str, Any]:
    """Convenience wrapper around SparkSessionManager.get_status."""
    return SparkSessionManager.get_status(initialize=initialize)
