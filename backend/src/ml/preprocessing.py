"""
Spark MLlib feature preprocessing utilities for wallet behavioural data.

Handles missing values, heavy-tailed volume/amount log scaling, vector assembly,
and standardization strictly using distributed Spark DataFrame transformations.
"""
from __future__ import annotations

from typing import List, Optional, Sequence

from src.bigdata.feature_extractor import BEHAVIOURAL_FEATURE_COLUMNS

HEAVY_TAILED_COLUMNS = frozenset(
    {
        "total_incoming_tx",
        "total_outgoing_tx",
        "total_tx_count",
        "total_incoming_volume",
        "total_outgoing_volume",
        "total_volume",
        "avg_tx_amount",
        "max_tx_amount",
        "std_tx_amount",
        "unique_counterparties",
        "tx_frequency_per_day",
        "incoming_to_outgoing_volume_ratio",
        "avg_time_between_tx_sec",
        "avg_fee",
        "active_span_days",
    }
)


def sanitize_feature_dataframe(
    df,
    feature_columns: Optional[Sequence[str]] = None,
    apply_log1p: bool = True,
):
    """Ensure all required feature columns exist, are finite doubles, and optionally log1p-scaled.

    Returns `(prepared_df, processed_feature_columns)`.
    """
    from pyspark.sql import functions as F
    from pyspark.sql.types import DoubleType

    cols = list(feature_columns or BEHAVIOURAL_FEATURE_COLUMNS)
    out_df = df
    processed_cols: List[str] = []

    for col_name in cols:
        if col_name not in out_df.columns:
            out_df = out_df.withColumn(col_name, F.lit(0.0))

        # Cast to double and replace NaN / Infinity with null so Spark Imputer handles them cleanly
        raw_expr = F.col(col_name).cast(DoubleType())
        clean_expr = F.when(
            raw_expr.isNull()
            | F.isnan(raw_expr)
            | (raw_expr == F.lit(float("inf")))
            | (raw_expr == F.lit(float("-inf"))),
            F.lit(None).cast(DoubleType()),
        ).otherwise(raw_expr)

        clean_col = f"_clean_{col_name}"
        if apply_log1p and col_name in HEAVY_TAILED_COLUMNS:
            out_df = out_df.withColumn(
                clean_col,
                F.when(
                    clean_expr.isNotNull(),
                    F.log1p(F.greatest(F.lit(0.0), clean_expr)),
                ).otherwise(F.lit(None).cast(DoubleType())),
            )
        else:
            out_df = out_df.withColumn(clean_col, clean_expr)
        processed_cols.append(clean_col)

    return out_df, processed_cols


def build_spark_preprocessing_stages(
    input_cols: Sequence[str],
    output_features_col: str = "scaled_features",
    impute_strategy: str = "median",
):
    """Create Spark MLlib preprocessing stages: Imputer -> VectorAssembler -> StandardScaler."""
    from pyspark.ml.feature import Imputer, StandardScaler, VectorAssembler

    imputed_cols = [f"{c}_imp" for c in input_cols]
    imputer = Imputer(
        inputCols=list(input_cols),
        outputCols=imputed_cols,
        strategy=impute_strategy,
    )
    assembler = VectorAssembler(
        inputCols=imputed_cols,
        outputCol="raw_feature_vec",
        handleInvalid="keep",
    )
    scaler = StandardScaler(
        inputCol="raw_feature_vec",
        outputCol=output_features_col,
        withMean=True,
        withStd=True,
    )
    return [imputer, assembler, scaler]


def select_informative_columns(df, feature_columns: Sequence[str]) -> List[str]:
    """Filter out constant (zero-variance) columns from a training DataFrame.

    Prevents unscaled zero-variance training columns from distorting distances
    or linear weights when scoring wallets that carry non-zero values for them.
    """
    stats = compute_population_stats(df, feature_columns)
    active = [c for c in feature_columns if stats.get(c, {}).get("std", 0.0) > 1e-12]
    return active if active else list(feature_columns)


def compute_population_stats(df, feature_columns: Sequence[str]) -> dict:
    """Compute distributed mean and stddev per feature for interpretable anomaly explanations."""
    from pyspark.sql import functions as F

    agg_exprs = []
    for c in feature_columns:
        agg_exprs.append(F.coalesce(F.avg(F.col(c).cast("double")), F.lit(0.0)).alias(f"{c}__mean"))
        agg_exprs.append(
            F.coalesce(F.stddev_pop(F.col(c).cast("double")), F.lit(0.0)).alias(f"{c}__std")
        )
    row = df.agg(*agg_exprs).collect()[0].asDict()
    stats = {}
    for c in feature_columns:
        stats[c] = {
            "mean": float(row.get(f"{c}__mean") or 0.0),
            "std": float(row.get(f"{c}__std") or 0.0),
        }
    return stats
