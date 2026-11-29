"""
Hadoop HDFS storage client via WebHDFS REST API with explicit local fallback.

When the Hadoop NameNode is reachable, all operations target HDFS directly and
`resolve_spark_path()` returns `hdfs://...` URIs so Apache Spark reads/writes
distributed Parquet partitions natively on HDFS.

When running in local development or automated tests without a running Hadoop
cluster (and `BIGDATA_ALLOW_LOCAL_FALLBACK=True`), operations fall back to the
configured local directory while explicitly reporting `hdfs_connected=False`
and `storage_backend="local_fallback"`.
"""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import requests

from src.utils.config import settings
from src.utils.logger import logger


class HDFSClientError(RuntimeError):
    """Raised when an HDFS operation fails and local fallback is disabled."""


@dataclass
class StorageStats:
    """Summary of stored objects and total size for a directory."""
    path: str
    storage_backend: str
    hdfs_connected: bool
    file_count: int
    directory_count: int
    total_bytes: int


class HDFSClient:
    """Client for Hadoop HDFS via WebHDFS REST API with local-disk fallback."""

    def __init__(
        self,
        namenode_url: Optional[str] = None,
        webhdfs_url: Optional[str] = None,
        user: Optional[str] = None,
        base_path: Optional[str] = None,
        local_fallback_dir: Optional[str] = None,
        allow_local_fallback: Optional[bool] = None,
        timeout_seconds: Optional[int] = None,
    ):
        self.namenode_url = (namenode_url or settings.HDFS_NAMENODE_URL).rstrip("/")
        self.webhdfs_url = (webhdfs_url or settings.HDFS_WEBHDFS_URL).rstrip("/")
        self.user = user or settings.HDFS_USER
        self.base_path = "/" + (base_path or settings.HDFS_BASE_PATH).strip("/")
        self.allow_local_fallback = (
            settings.BIGDATA_ALLOW_LOCAL_FALLBACK
            if allow_local_fallback is None
            else allow_local_fallback
        )
        self.timeout_seconds = timeout_seconds or settings.HDFS_TIMEOUT_SECONDS

        fallback_raw = local_fallback_dir or settings.BIGDATA_LOCAL_FALLBACK_DIR
        self.local_root = Path(fallback_raw).resolve()
        self.local_root.mkdir(parents=True, exist_ok=True)

        self._session = requests.Session()
        self._hdfs_available_cache: Optional[bool] = None

    # ------------------------------------------------------------------
    # Path normalization
    # ------------------------------------------------------------------
    def _normalize_hdfs_path(self, path: str) -> str:
        cleaned = "/" + path.lstrip("/")
        if cleaned == self.base_path or cleaned.startswith(self.base_path + "/"):
            return cleaned
        return f"{self.base_path}{cleaned}".replace("//", "/")

    def _local_path(self, path: str) -> Path:
        norm = self._normalize_hdfs_path(path)
        rel = norm.removeprefix(self.base_path).lstrip("/")
        resolved = (self.local_root / rel).resolve()
        # Prevent path traversal outside local_root
        if self.local_root not in resolved.parents and resolved != self.local_root:
            raise ValueError(f"Path escapes storage root: {path}")
        return resolved

    def _webhdfs_endpoint(self, hdfs_path: str) -> str:
        norm = self._normalize_hdfs_path(hdfs_path)
        return f"{self.webhdfs_url}/webhdfs/v1{norm}"

    # ------------------------------------------------------------------
    # Health & mode inspection
    # ------------------------------------------------------------------
    def is_hdfs_available(self, force_refresh: bool = False) -> bool:
        """Check whether the Hadoop NameNode WebHDFS endpoint is reachable."""
        if self._hdfs_available_cache is not None and not force_refresh:
            return self._hdfs_available_cache
        try:
            resp = self._session.get(
                f"{self.webhdfs_url}/webhdfs/v1/",
                params={"op": "LISTSTATUS", "user.name": self.user},
                timeout=min(self.timeout_seconds, 3),
            )
            available = resp.status_code == 200
        except requests.RequestException:
            available = False
        self._hdfs_available_cache = available
        return available

    def get_status(self, force_refresh: bool = True) -> Dict[str, Any]:
        """Return honest connectivity and storage backend telemetry."""
        connected = self.is_hdfs_available(force_refresh=force_refresh)
        return {
            "hdfs_connected": connected,
            "storage_backend": "hdfs" if connected else "local_fallback",
            "namenode_url": self.namenode_url,
            "webhdfs_url": self.webhdfs_url,
            "base_path": self.base_path,
            "local_fallback_dir": str(self.local_root),
            "allow_local_fallback": self.allow_local_fallback,
        }

    def resolve_spark_path(self, relative_path: str) -> str:
        """Return a Spark-readable URI (`hdfs://...` or local path)."""
        norm = self._normalize_hdfs_path(relative_path)
        if self.is_hdfs_available():
            return f"{self.namenode_url}{norm}"
        if not self.allow_local_fallback:
            raise HDFSClientError(
                f"Hadoop HDFS is unreachable at {self.webhdfs_url} and local fallback is disabled."
            )
        local = self._local_path(norm)
        local.parent.mkdir(parents=True, exist_ok=True)
        return str(local)

    # ------------------------------------------------------------------
    # Core filesystem operations
    # ------------------------------------------------------------------
    def mkdirs(self, path: str) -> bool:
        norm = self._normalize_hdfs_path(path)
        if self.is_hdfs_available():
            try:
                resp = self._session.put(
                    self._webhdfs_endpoint(norm),
                    params={"op": "MKDIRS", "user.name": self.user},
                    timeout=self.timeout_seconds,
                )
                resp.raise_for_status()
                return bool(resp.json().get("boolean", True))
            except Exception as exc:
                logger.warning(f"HDFS mkdirs failed for {norm}: {exc}")
                self._hdfs_available_cache = False
                if not self.allow_local_fallback:
                    raise HDFSClientError(f"HDFS mkdirs failed: {exc}") from exc

        local = self._local_path(norm)
        local.mkdir(parents=True, exist_ok=True)
        return True

    def exists(self, path: str) -> bool:
        norm = self._normalize_hdfs_path(path)
        if self.is_hdfs_available():
            try:
                resp = self._session.get(
                    self._webhdfs_endpoint(norm),
                    params={"op": "GETFILESTATUS", "user.name": self.user},
                    timeout=self.timeout_seconds,
                )
                return resp.status_code == 200
            except Exception as exc:
                logger.warning(f"HDFS exists check failed for {norm}: {exc}")
                self._hdfs_available_cache = False
                if not self.allow_local_fallback:
                    raise HDFSClientError(f"HDFS exists failed: {exc}") from exc

        return self._local_path(norm).exists()

    def write_bytes(self, path: str, data: bytes, overwrite: bool = True) -> str:
        """Write raw bytes to HDFS (two-step WebHDFS CREATE) or local fallback."""
        norm = self._normalize_hdfs_path(path)
        if self.is_hdfs_available():
            try:
                init_resp = self._session.put(
                    self._webhdfs_endpoint(norm),
                    params={
                        "op": "CREATE",
                        "overwrite": "true" if overwrite else "false",
                        "user.name": self.user,
                    },
                    allow_redirects=False,
                    timeout=self.timeout_seconds,
                )
                if init_resp.status_code in (307, 302) and "Location" in init_resp.headers:
                    upload_url = init_resp.headers["Location"]
                    put_resp = self._session.put(
                        upload_url,
                        data=data,
                        headers={"Content-Type": "application/octet-stream"},
                        timeout=max(self.timeout_seconds, 30),
                    )
                    put_resp.raise_for_status()
                    return f"{self.namenode_url}{norm}"
                init_resp.raise_for_status()
                return f"{self.namenode_url}{norm}"
            except Exception as exc:
                logger.warning(f"HDFS write_bytes failed for {norm}: {exc}")
                self._hdfs_available_cache = False
                if not self.allow_local_fallback:
                    raise HDFSClientError(f"HDFS write_bytes failed: {exc}") from exc

        local = self._local_path(norm)
        local.parent.mkdir(parents=True, exist_ok=True)
        if local.exists() and not overwrite:
            raise FileExistsError(f"File already exists: {local}")
        local.write_bytes(data)
        return str(local)

    def read_bytes(self, path: str) -> bytes:
        norm = self._normalize_hdfs_path(path)
        if self.is_hdfs_available():
            try:
                resp = self._session.get(
                    self._webhdfs_endpoint(norm),
                    params={"op": "OPEN", "user.name": self.user},
                    allow_redirects=True,
                    timeout=max(self.timeout_seconds, 30),
                )
                resp.raise_for_status()
                return resp.content
            except Exception as exc:
                logger.warning(f"HDFS read_bytes failed for {norm}: {exc}")
                self._hdfs_available_cache = False
                if not self.allow_local_fallback:
                    raise HDFSClientError(f"HDFS read_bytes failed: {exc}") from exc

        local = self._local_path(norm)
        if not local.exists():
            raise FileNotFoundError(f"Stored file not found: {norm}")
        return local.read_bytes()

    def write_json(self, path: str, payload: Any, overwrite: bool = True) -> str:
        encoded = json.dumps(payload, indent=2, default=str).encode("utf-8")
        return self.write_bytes(path, encoded, overwrite=overwrite)

    def read_json(self, path: str) -> Any:
        raw = self.read_bytes(path)
        return json.loads(raw.decode("utf-8"))

    def upload_file(self, local_file_path: str, dest_path: str, overwrite: bool = True) -> str:
        src = Path(local_file_path)
        if not src.exists():
            raise FileNotFoundError(f"Source file does not exist: {local_file_path}")
        return self.write_bytes(dest_path, src.read_bytes(), overwrite=overwrite)

    def list_status(self, path: str = "/") -> List[Dict[str, Any]]:
        norm = self._normalize_hdfs_path(path)
        if self.is_hdfs_available():
            try:
                resp = self._session.get(
                    self._webhdfs_endpoint(norm),
                    params={"op": "LISTSTATUS", "user.name": self.user},
                    timeout=self.timeout_seconds,
                )
                if resp.status_code == 404:
                    return []
                resp.raise_for_status()
                statuses = resp.json().get("FileStatuses", {}).get("FileStatus", [])
                return [
                    {
                        "name": item.get("pathSuffix", ""),
                        "type": item.get("type", "FILE"),
                        "length": int(item.get("length", 0)),
                        "modification_time": item.get("modificationTime"),
                    }
                    for item in statuses
                ]
            except Exception as exc:
                logger.warning(f"HDFS list_status failed for {norm}: {exc}")
                self._hdfs_available_cache = False
                if not self.allow_local_fallback:
                    raise HDFSClientError(f"HDFS list_status failed: {exc}") from exc

        local = self._local_path(norm)
        if not local.exists() or not local.is_dir():
            return []
        entries: List[Dict[str, Any]] = []
        for entry in sorted(local.iterdir()):
            stat = entry.stat()
            entries.append(
                {
                    "name": entry.name,
                    "type": "DIRECTORY" if entry.is_dir() else "FILE",
                    "length": 0 if entry.is_dir() else stat.st_size,
                    "modification_time": int(stat.st_mtime * 1000),
                }
            )
        return entries

    def delete(self, path: str, recursive: bool = True) -> bool:
        norm = self._normalize_hdfs_path(path)
        if self.is_hdfs_available():
            try:
                resp = self._session.delete(
                    self._webhdfs_endpoint(norm),
                    params={
                        "op": "DELETE",
                        "recursive": "true" if recursive else "false",
                        "user.name": self.user,
                    },
                    timeout=self.timeout_seconds,
                )
                resp.raise_for_status()
                return bool(resp.json().get("boolean", False))
            except Exception as exc:
                logger.warning(f"HDFS delete failed for {norm}: {exc}")
                self._hdfs_available_cache = False
                if not self.allow_local_fallback:
                    raise HDFSClientError(f"HDFS delete failed: {exc}") from exc

        local = self._local_path(norm)
        if not local.exists():
            return False
        if local.is_dir():
            if recursive:
                shutil.rmtree(local)
            else:
                local.rmdir()
        else:
            local.unlink()
        return True

    def get_directory_stats(self, path: str = "/") -> StorageStats:
        """Compute total files, subdirectories, and byte size under a path."""
        norm = self._normalize_hdfs_path(path)
        if self.is_hdfs_available():
            try:
                resp = self._session.get(
                    self._webhdfs_endpoint(norm),
                    params={"op": "GETCONTENTSUMMARY", "user.name": self.user},
                    timeout=self.timeout_seconds,
                )
                if resp.status_code == 200:
                    summary = resp.json().get("ContentSummary", {})
                    return StorageStats(
                        path=norm,
                        storage_backend="hdfs",
                        hdfs_connected=True,
                        file_count=int(summary.get("fileCount", 0)),
                        directory_count=int(summary.get("directoryCount", 0)),
                        total_bytes=int(summary.get("length", 0)),
                    )
            except Exception as exc:
                logger.warning(f"HDFS content summary failed for {norm}: {exc}")
                self._hdfs_available_cache = False

        local = self._local_path(norm)
        file_count = 0
        dir_count = 0
        total_bytes = 0
        if local.exists():
            for root, dirs, files in os.walk(local):
                dir_count += len(dirs)
                for fname in files:
                    file_count += 1
                    try:
                        total_bytes += (Path(root) / fname).stat().st_size
                    except OSError:
                        pass
        return StorageStats(
            path=norm,
            storage_backend="local_fallback",
            hdfs_connected=False,
            file_count=file_count,
            directory_count=dir_count,
            total_bytes=total_bytes,
        )


_default_client: Optional[HDFSClient] = None


def get_hdfs_client() -> HDFSClient:
    """Return a shared HDFSClient instance."""
    global _default_client
    if _default_client is None:
        _default_client = HDFSClient()
    return _default_client
