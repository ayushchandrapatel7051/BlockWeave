"""
Model registry for Spark MLlib pipelines, anomaly detectors, and evaluation metadata.

Persists versioned Spark `PipelineModel` directories on disk (and mirrors
metadata manifests to HDFS / fallback storage) so inference services and API
endpoints always report exact model provenance and metrics.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from src.utils.time_utils import utc_iso_now, utc_now
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.bigdata.hdfs_client import HDFSClient, get_hdfs_client
from src.utils.config import settings
from src.utils.logger import logger

REGISTRY_MANIFEST_HDFS_PATH = "models/registry_manifest.json"


class ModelRegistry:
    """Versioned registry for Spark MLlib models and evaluation artifacts."""

    def __init__(
        self,
        model_dir: Optional[str] = None,
        hdfs_client: Optional[HDFSClient] = None,
    ):
        self.root = Path(model_dir or settings.BIGDATA_ML_MODEL_DIR).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.hdfs = hdfs_client or get_hdfs_client()
        self.manifest_path = self.root / "registry_manifest.json"

    def _load_manifest(self) -> Dict[str, Any]:
        if self.manifest_path.exists():
            try:
                return json.loads(self.manifest_path.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.warning(f"Failed to read local model registry manifest: {exc}")
        return {"models": {}, "updated_at": None}

    def _save_manifest(self, manifest: Dict[str, Any]) -> None:
        manifest["updated_at"] = utc_iso_now()
        text = json.dumps(manifest, indent=2, default=str)
        self.manifest_path.write_text(text, encoding="utf-8")
        try:
            self.hdfs.write_json(REGISTRY_MANIFEST_HDFS_PATH, manifest, overwrite=True)
        except Exception as exc:
            logger.debug(f"Could not mirror registry manifest to HDFS: {exc}")

    def register_spark_model(
        self,
        model_type: str,
        pipeline_model,
        algorithm: str,
        feature_columns: List[str],
        metrics: Optional[Dict[str, Any]] = None,
        extra_metadata: Optional[Dict[str, Any]] = None,
        version: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Save a fitted Spark MLlib `PipelineModel` and register its metadata."""
        ver = version or utc_now().strftime("v%Y%m%d_%H%M%S")
        model_path = self.root / model_type / ver / "spark_pipeline"
        model_path.parent.mkdir(parents=True, exist_ok=True)

        pipeline_model.write().overwrite().save(str(model_path))

        entry = {
            "model_type": model_type,
            "version": ver,
            "algorithm": algorithm,
            "artifact_path": str(model_path),
            "feature_columns": list(feature_columns),
            "metrics": metrics or {},
            "extra_metadata": extra_metadata or {},
            "registered_at": utc_iso_now(),
        }

        meta_file = model_path.parent / "metadata.json"
        meta_file.write_text(json.dumps(entry, indent=2, default=str), encoding="utf-8")

        manifest = self._load_manifest()
        type_section = manifest.setdefault("models", {}).setdefault(
            model_type, {"latest": None, "versions": {}}
        )
        type_section["latest"] = ver
        type_section["versions"][ver] = entry
        self._save_manifest(manifest)

        logger.info(
            f"Registered Spark ML model type={model_type} version={ver} algorithm={algorithm}"
        )
        return entry

    def get_latest_metadata(self, model_type: str) -> Optional[Dict[str, Any]]:
        manifest = self._load_manifest()
        type_section = manifest.get("models", {}).get(model_type)
        if not type_section or not type_section.get("latest"):
            return None
        latest_ver = type_section["latest"]
        return type_section.get("versions", {}).get(latest_ver)

    def load_spark_model(self, model_type: str, version: Optional[str] = None):
        """Load a registered Spark MLlib `PipelineModel` along with its metadata."""
        from pyspark.ml import PipelineModel

        manifest = self._load_manifest()
        type_section = manifest.get("models", {}).get(model_type)
        if not type_section:
            return None, None
        target_ver = version or type_section.get("latest")
        if not target_ver:
            return None, None
        entry = type_section.get("versions", {}).get(target_ver)
        if not entry:
            return None, None

        artifact_path = Path(entry["artifact_path"])
        if not artifact_path.exists():
            logger.warning(f"Registered model path missing on disk: {artifact_path}")
            return None, entry

        model = PipelineModel.load(str(artifact_path))
        return model, entry

    def list_models(self) -> Dict[str, Any]:
        return self._load_manifest()
