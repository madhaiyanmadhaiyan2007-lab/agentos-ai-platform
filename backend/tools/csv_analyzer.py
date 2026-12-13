"""Deterministic Pandas & NumPy CSV data analysis tool (no AI-generated code execution)."""

import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from services.storage import get_upload_root, resolve_safe_path

MAX_ANALYZED_ROWS = 50_000


class CSVAnalysisInput(BaseModel):
    stored_filename: str = Field(..., min_length=1, max_length=255)
    objective: str = Field(default="")
    group_by_hint: Optional[str] = None
    metric_hint: Optional[str] = None


class ColumnProfile(BaseModel):
    name: str
    dtype: str
    inferred_kind: str
    missing_count: int
    missing_pct: float
    unique_count: int


class NumericSummary(BaseModel):
    column: str
    count: int
    mean: float
    std: float
    min: float
    q25: float
    median: float
    q75: float
    max: float
    sum: float
    outlier_count: int


class CategoryDistribution(BaseModel):
    column: str
    top_values: List[Dict[str, Any]]


class GroupedAggregation(BaseModel):
    group_column: str
    metric_column: str
    rows: List[Dict[str, Any]]


class CorrelationPair(BaseModel):
    col_a: str
    col_b: str
    correlation: float


class CSVAnalysisOutput(BaseModel):
    ok: bool
    file_name: str
    row_count: int = 0
    column_count: int = 0
    duplicate_rows: int = 0
    truncated: bool = False
    columns: List[ColumnProfile] = Field(default_factory=list)
    preview_rows: List[Dict[str, Any]] = Field(default_factory=list)
    numeric_summaries: List[NumericSummary] = Field(default_factory=list)
    categorical_distributions: List[CategoryDistribution] = Field(default_factory=list)
    grouped_aggregations: List[GroupedAggregation] = Field(default_factory=list)
    correlation_pairs: List[CorrelationPair] = Field(default_factory=list)
    correlation_matrix: Dict[str, Dict[str, float]] = Field(default_factory=dict)
    trend_series: Optional[Dict[str, Any]] = None
    business_metrics: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None


def _safe_float(val: Any) -> float:
    try:
        f = float(val)
        if np.isnan(f) or np.isinf(f):
            return 0.0
        return round(f, 4)
    except Exception:
        return 0.0


def _read_csv_with_fallback(path: Path) -> pd.DataFrame:
    last_exc: Optional[Exception] = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return pd.read_csv(path, encoding=enc, nrows=MAX_ANALYZED_ROWS + 1)
        except UnicodeDecodeError as exc:
            last_exc = exc
        except pd.errors.EmptyDataError as exc:
            raise ValueError("CSV file contains no readable rows or headers.") from exc
        except pd.errors.ParserError as exc:
            raise ValueError(f"Malformed CSV format: {exc}") from exc
    raise ValueError(f"Unable to decode CSV file: {last_exc}")


def _sanitize_cell_value(val: Any) -> Any:
    if pd.isna(val):
        return None
    if isinstance(val, (np.integer,)):
        return int(val)
    if isinstance(val, (np.floating, float)):
        return _safe_float(val)
    if isinstance(val, pd.Timestamp):
        return val.isoformat()[:19]
    return str(val)[:200]


def _analyze_csv_sync(input_data: CSVAnalysisInput) -> CSVAnalysisOutput:
    path = resolve_safe_path(get_upload_root(), input_data.stored_filename)
    if not path.exists() or not path.is_file():
        return CSVAnalysisOutput(ok=False, file_name=input_data.stored_filename, error="Uploaded CSV file not found.")

    try:
        df = _read_csv_with_fallback(path)
    except Exception as exc:
        return CSVAnalysisOutput(ok=False, file_name=input_data.stored_filename, error=str(exc))

    if df.empty or len(df.columns) == 0:
        return CSVAnalysisOutput(ok=False, file_name=input_data.stored_filename, error="Dataset is empty.")

    truncated = False
    if len(df) > MAX_ANALYZED_ROWS:
        df = df.iloc[:MAX_ANALYZED_ROWS].copy()
        truncated = True

    df.columns = [str(c).strip() or f"column_{i}" for i, c in enumerate(df.columns)]
    row_count = int(len(df))
    col_count = int(len(df.columns))
    duplicate_rows = int(df.duplicated().sum())

    # Detect datetime columns safely
    datetime_cols: List[str] = []
    for col in df.columns:
        if df[col].dtype == object:
            sample = df[col].dropna().astype(str).head(25)
            if len(sample) >= 3 and any(c in s for s in sample for c in ("-", "/")):
                parsed = pd.to_datetime(df[col], errors="coerce", format="mixed")
                if parsed.notna().sum() >= max(2, int(0.7 * len(df[col].dropna()))):
                    df[col] = parsed
                    datetime_cols.append(col)
        elif pd.api.types.is_datetime64_any_dtype(df[col]):
            datetime_cols.append(col)

    numeric_cols = [c for c in df.select_dtypes(include=[np.number]).columns if c not in datetime_cols]
    categorical_cols = [
        c
        for c in df.columns
        if c not in numeric_cols and c not in datetime_cols
    ]

    columns: List[ColumnProfile] = []
    for col in df.columns:
        missing = int(df[col].isna().sum())
        kind = (
            "datetime"
            if col in datetime_cols
            else "numeric"
            if col in numeric_cols
            else "categorical"
        )
        columns.append(
            ColumnProfile(
                name=col,
                dtype=str(df[col].dtype),
                inferred_kind=kind,
                missing_count=missing,
                missing_pct=round((missing / row_count) * 100, 2) if row_count else 0.0,
                unique_count=int(df[col].nunique(dropna=True)),
            )
        )

    preview_rows = [
        {col: _sanitize_cell_value(row[col]) for col in df.columns}
        for _, row in df.head(10).iterrows()
    ]

    # Numeric summaries & IQR outlier detection
    numeric_summaries: List[NumericSummary] = []
    for col in numeric_cols:
        series = df[col].dropna().astype(float)
        if series.empty:
            continue
        q25 = float(series.quantile(0.25))
        q50 = float(series.quantile(0.50))
        q75 = float(series.quantile(0.75))
        iqr = q75 - q25
        if iqr > 0:
            outliers = int(((series < (q25 - 1.5 * iqr)) | (series > (q75 + 1.5 * iqr))).sum())
        else:
            outliers = 0
        numeric_summaries.append(
            NumericSummary(
                column=col,
                count=int(series.count()),
                mean=_safe_float(series.mean()),
                std=_safe_float(series.std(ddof=1)) if len(series) > 1 else 0.0,
                min=_safe_float(series.min()),
                q25=_safe_float(q25),
                median=_safe_float(q50),
                q75=_safe_float(q75),
                max=_safe_float(series.max()),
                sum=_safe_float(series.sum()),
                outlier_count=outliers,
            )
        )

    # Categorical distributions
    categorical_distributions: List[CategoryDistribution] = []
    for col in categorical_cols[:6]:
        vc = df[col].fillna("Missing").astype(str).value_counts().head(8)
        categorical_distributions.append(
            CategoryDistribution(
                column=col,
                top_values=[
                    {
                        "label": str(idx)[:80],
                        "count": int(cnt),
                        "share_pct": round((int(cnt) / row_count) * 100, 2),
                    }
                    for idx, cnt in vc.items()
                ],
            )
        )

    # Correlation analysis
    correlation_pairs: List[CorrelationPair] = []
    correlation_matrix: Dict[str, Dict[str, float]] = {}
    if len(numeric_cols) >= 2:
        corr_df = df[numeric_cols[:8]].corr(numeric_only=True).fillna(0.0)
        for r_col in corr_df.columns:
            correlation_matrix[r_col] = {c_col: _safe_float(corr_df.loc[r_col, c_col]) for c_col in corr_df.columns}
        cols_list = list(corr_df.columns)
        for i in range(len(cols_list)):
            for j in range(i + 1, len(cols_list)):
                val = _safe_float(corr_df.iloc[i, j])
                correlation_pairs.append(
                    CorrelationPair(col_a=cols_list[i], col_b=cols_list[j], correlation=val)
                )
        correlation_pairs.sort(key=lambda p: abs(p.correlation), reverse=True)

    # Pick primary metric column (revenue/sales/amount/total/price preferred)
    def _pick_metric_col() -> Optional[str]:
        if input_data.metric_hint and input_data.metric_hint in numeric_cols:
            return input_data.metric_hint
        priority = ("revenue", "sales", "amount", "total", "profit", "price", "value", "units", "quantity")
        for kw in priority:
            for col in numeric_cols:
                if kw in col.lower():
                    return col
        return numeric_cols[0] if numeric_cols else None

    primary_metric = _pick_metric_col()
    grouped_aggregations: List[GroupedAggregation] = []
    if primary_metric and categorical_cols:
        # Group by up to 2 informative categorical columns (e.g., category & product)
        candidate_groups = [c for c in categorical_cols if 1 < df[c].nunique(dropna=True) <= 40]
        if not candidate_groups:
            candidate_groups = categorical_cols[:1]
        for grp_col in candidate_groups[:3]:
            grouped = (
                df.groupby(grp_col, dropna=False)[primary_metric]
                .agg(["count", "sum", "mean", "max"])
                .reset_index()
                .sort_values(by="sum", ascending=False)
                .head(10)
            )
            grouped_aggregations.append(
                GroupedAggregation(
                    group_column=grp_col,
                    metric_column=primary_metric,
                    rows=[
                        {
                            "group": str(r[grp_col])[:80],
                            "count": int(r["count"]),
                            "sum": _safe_float(r["sum"]),
                            "mean": _safe_float(r["mean"]),
                            "max": _safe_float(r["max"]),
                        }
                        for _, r in grouped.iterrows()
                    ],
                )
            )

    # Trend series if datetime column + primary numeric metric exist
    trend_series: Optional[Dict[str, Any]] = None
    if datetime_cols and primary_metric:
        d_col = datetime_cols[0]
        trend_df = df[[d_col, primary_metric]].dropna().sort_values(d_col)
        if not trend_df.empty:
            trend_df = trend_df.assign(_period=trend_df[d_col].dt.strftime("%Y-%m-%d"))
            agg = trend_df.groupby("_period")[primary_metric].sum().reset_index().tail(30)
            values = [float(v) for v in agg[primary_metric].tolist()]
            direction = "flat"
            if len(values) >= 2:
                direction = "upward" if values[-1] > values[0] else "downward" if values[-1] < values[0] else "flat"
            trend_series = {
                "date_column": d_col,
                "metric_column": primary_metric,
                "direction": direction,
                "points": [
                    {"period": str(r["_period"]), "value": _safe_float(r[primary_metric])}
                    for _, r in agg.iterrows()
                ],
            }

    # Exact business metrics summary (deterministic)
    business_metrics: Dict[str, Any] = {
        "row_count": row_count,
        "column_count": col_count,
        "duplicate_rows": duplicate_rows,
        "primary_metric": primary_metric,
    }
    if primary_metric:
        metric_series = df[primary_metric].dropna().astype(float)
        if not metric_series.empty:
            business_metrics["primary_metric_total"] = _safe_float(metric_series.sum())
            business_metrics["primary_metric_average"] = _safe_float(metric_series.mean())
            business_metrics["primary_metric_max"] = _safe_float(metric_series.max())
            business_metrics["primary_metric_min"] = _safe_float(metric_series.min())
    if grouped_aggregations:
        top_grp = grouped_aggregations[0]
        if top_grp.rows:
            business_metrics[f"top_{top_grp.group_column}"] = top_grp.rows[0]
        for grp in grouped_aggregations:
            if "product" in grp.group_column.lower() and grp.rows:
                business_metrics["top_products"] = grp.rows[:5]
            if "category" in grp.group_column.lower() and grp.rows:
                business_metrics["category_breakdown"] = grp.rows

    return CSVAnalysisOutput(
        ok=True,
        file_name=input_data.stored_filename,
        row_count=row_count,
        column_count=col_count,
        duplicate_rows=duplicate_rows,
        truncated=truncated,
        columns=columns,
        preview_rows=preview_rows,
        numeric_summaries=numeric_summaries,
        categorical_distributions=categorical_distributions,
        grouped_aggregations=grouped_aggregations,
        correlation_pairs=correlation_pairs[:10],
        correlation_matrix=correlation_matrix,
        trend_series=trend_series,
        business_metrics=business_metrics,
    )


async def run_csv_analysis(input_data: CSVAnalysisInput) -> CSVAnalysisOutput:
    """Run deterministic Pandas CSV analysis asynchronously."""
    return await asyncio.to_thread(_analyze_csv_sync, input_data)
