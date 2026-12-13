"""Automatic Matplotlib chart generator producing report PNGs and structured Recharts specs."""

import asyncio
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from pydantic import BaseModel, Field

from services.storage import get_output_root, resolve_safe_path


class ChartGeneratorInput(BaseModel):
    task_id: str
    objective: str = ""
    analysis_data: Dict[str, Any]
    preferred_types: List[str] = Field(default_factory=list)


class ChartSpec(BaseModel):
    id: str
    chart_type: str  # bar | line | pie | histogram | scatter | heatmap
    title: str
    subtitle: str
    image_file: str
    image_url: str
    x_key: str
    y_key: str
    series_data: List[Dict[str, Any]] = Field(default_factory=list)


class ChartGeneratorOutput(BaseModel):
    ok: bool
    charts: List[ChartSpec] = Field(default_factory=list)
    error: Optional[str] = None


PALETTE = ["#8B5CF6", "#38BDF8", "#10B981", "#F59E0B", "#EC4899", "#6366F1", "#14B8A6"]


def _get_charts_dir() -> Path:
    charts_dir = (get_output_root() / "charts").resolve()
    charts_dir.mkdir(parents=True, exist_ok=True)
    return charts_dir


def _style_ax(ax: Any, title: str) -> None:
    ax.set_facecolor("#0F172A")
    ax.tick_params(colors="#CBD5E1", labelsize=8)
    for spine in ax.spines.values():
        spine.set_color("#334155")
    ax.grid(axis="y", linestyle="--", alpha=0.25, color="#64748B")
    ax.set_title(title, color="#F8FAFC", fontsize=11, fontweight="bold", pad=10)


def _render_charts_sync(input_data: ChartGeneratorInput) -> ChartGeneratorOutput:
    data = input_data.analysis_data or {}
    if not data.get("ok"):
        return ChartGeneratorOutput(ok=False, error="Cannot generate charts from failed dataset analysis.")

    charts_dir = _get_charts_dir()
    generated: List[ChartSpec] = []
    preferred = {t.lower() for t in input_data.preferred_types}
    obj_lower = (input_data.objective or "").lower()

    grouped = data.get("grouped_aggregations") or []
    trend = data.get("trend_series")
    num_summaries = data.get("numeric_summaries") or []
    corr_matrix = data.get("correlation_matrix") or {}
    preview_rows = data.get("preview_rows") or []

    # 1. Grouped Bar Chart (e.g., Category / Product Revenue)
    if grouped:
        grp = grouped[0]
        rows = grp.get("rows") or []
        if rows:
            chart_id = f"cht_{uuid.uuid4().hex[:10]}"
            file_name = f"{chart_id}.png"
            out_path = resolve_safe_path(charts_dir, file_name)

            labels = [str(r["group"])[:18] for r in rows[:8]]
            values = [float(r["sum"]) for r in rows[:8]]

            fig, ax = plt.subplots(figsize=(6.8, 3.8), dpi=150)
            fig.patch.set_facecolor("#0B1020")
            colors = [PALETTE[i % len(PALETTE)] for i in range(len(labels))]
            bars = ax.bar(labels, values, color=colors, width=0.58)
            _style_ax(ax, f"{grp['metric_column']} by {grp['group_column']}")
            ax.set_ylabel(grp["metric_column"], color="#94A3B8", fontsize=9)
            plt.xticks(rotation=22, ha="right")
            for bar in bars:
                h = bar.get_height()
                ax.annotate(
                    f"{h:,.1f}" if abs(h) < 10000 else f"{h:,.0f}",
                    xy=(bar.get_x() + bar.get_width() / 2, h),
                    xytext=(0, 3),
                    textcoords="offset points",
                    ha="center",
                    fontsize=7.5,
                    color="#E2E8F0",
                )
            fig.tight_layout()
            fig.savefig(out_path, dpi=150)
            plt.close(fig)

            generated.append(
                ChartSpec(
                    id=chart_id,
                    chart_type="bar",
                    title=f"{grp['metric_column']} by {grp['group_column']}",
                    subtitle="Aggregated total from dataset",
                    image_file=file_name,
                    image_url=f"/api/reports/charts/{file_name}",
                    x_key="name",
                    y_key="value",
                    series_data=[{"name": str(r["group"]), "value": r["sum"]} for r in rows[:8]],
                )
            )

    # 2. Pie / Donut Chart for secondary or category distribution
    if len(grouped) >= 1:
        grp_pie = grouped[1] if len(grouped) > 1 else grouped[0]
        rows = grp_pie.get("rows") or []
        if 2 <= len(rows) <= 8:
            chart_id = f"cht_{uuid.uuid4().hex[:10]}"
            file_name = f"{chart_id}.png"
            out_path = resolve_safe_path(charts_dir, file_name)

            labels = [str(r["group"])[:18] for r in rows]
            values = [max(0.0, float(r["sum"])) for r in rows]
            if sum(values) > 0:
                fig, ax = plt.subplots(figsize=(6.4, 3.8), dpi=150)
                fig.patch.set_facecolor("#0B1020")
                ax.pie(
                    values,
                    labels=labels,
                    autopct="%1.1f%%",
                    startangle=140,
                    colors=PALETTE[: len(labels)],
                    wedgeprops={"width": 0.48, "edgecolor": "#0B1020", "linewidth": 1.5},
                    textprops={"color": "#E2E8F0", "fontsize": 8},
                )
                ax.set_title(
                    f"{grp_pie['metric_column']} Share by {grp_pie['group_column']}",
                    color="#F8FAFC",
                    fontsize=11,
                    fontweight="bold",
                )
                fig.tight_layout()
                fig.savefig(out_path, dpi=150)
                plt.close(fig)

                generated.append(
                    ChartSpec(
                        id=chart_id,
                        chart_type="pie",
                        title=f"{grp_pie['metric_column']} Share by {grp_pie['group_column']}",
                        subtitle="Proportional distribution",
                        image_file=file_name,
                        image_url=f"/api/reports/charts/{file_name}",
                        x_key="name",
                        y_key="value",
                        series_data=[{"name": str(r["group"]), "value": r["sum"]} for r in rows],
                    )
                )

    # 3. Line Chart when trend_series exists
    if trend and len(trend.get("points") or []) >= 2:
        pts = trend["points"]
        chart_id = f"cht_{uuid.uuid4().hex[:10]}"
        file_name = f"{chart_id}.png"
        out_path = resolve_safe_path(charts_dir, file_name)

        xs = [p["period"] for p in pts]
        ys = [float(p["value"]) for p in pts]

        fig, ax = plt.subplots(figsize=(6.8, 3.6), dpi=150)
        fig.patch.set_facecolor("#0B1020")
        ax.plot(xs, ys, color="#38BDF8", marker="o", linewidth=2.2, markersize=5)
        ax.fill_between(range(len(xs)), ys, color="#8B5CF6", alpha=0.18)
        _style_ax(ax, f"{trend['metric_column']} Trend Over Time ({trend['direction'].title()})")
        plt.xticks(rotation=25, ha="right")
        fig.tight_layout()
        fig.savefig(out_path, dpi=150)
        plt.close(fig)

        generated.append(
            ChartSpec(
                id=chart_id,
                chart_type="line",
                title=f"{trend['metric_column']} Trend",
                subtitle=f"Direction: {trend['direction']}",
                image_file=file_name,
                image_url=f"/api/reports/charts/{file_name}",
                x_key="period",
                y_key="value",
                series_data=pts,
            )
        )

    # 4. Correlation Heatmap if >= 2 numeric columns and requested or useful
    if len(corr_matrix) >= 2 and ("heatmap" in preferred or "correlation" in obj_lower or len(generated) < 2):
        cols = list(corr_matrix.keys())[:6]
        mat = np.array([[corr_matrix[r].get(c, 0.0) for c in cols] for r in cols], dtype=float)
        chart_id = f"cht_{uuid.uuid4().hex[:10]}"
        file_name = f"{chart_id}.png"
        out_path = resolve_safe_path(charts_dir, file_name)

        fig, ax = plt.subplots(figsize=(5.6, 4.2), dpi=150)
        fig.patch.set_facecolor("#0B1020")
        im = ax.imshow(mat, cmap="coolwarm", vmin=-1.0, vmax=1.0)
        ax.set_xticks(range(len(cols)))
        ax.set_yticks(range(len(cols)))
        ax.set_xticklabels([c[:12] for c in cols], rotation=25, ha="right", color="#E2E8F0", fontsize=8)
        ax.set_yticklabels([c[:12] for c in cols], color="#E2E8F0", fontsize=8)
        for i in range(len(cols)):
            for j in range(len(cols)):
                ax.text(j, i, f"{mat[i, j]:.2f}", ha="center", va="center", color="#FFFFFF", fontsize=8)
        ax.set_title("Numeric Correlation Matrix", color="#F8FAFC", fontsize=11, fontweight="bold")
        fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        fig.tight_layout()
        fig.savefig(out_path, dpi=150)
        plt.close(fig)

        generated.append(
            ChartSpec(
                id=chart_id,
                chart_type="heatmap",
                title="Numeric Correlation Matrix",
                subtitle="Pearson correlation across numeric columns",
                image_file=file_name,
                image_url=f"/api/reports/charts/{file_name}",
                x_key="name",
                y_key="value",
                series_data=[
                    {"name": f"{c1} vs {c2}", "value": corr_matrix[c1][c2]}
                    for idx, c1 in enumerate(cols)
                    for c2 in cols[idx + 1 :]
                ],
            )
        )

    # 5. Scatter or Histogram fallback when no grouped/trend charts were generated
    if not generated and num_summaries and preview_rows:
        col_name = num_summaries[0]["column"]
        vals = [float(r[col_name]) for r in preview_rows if r.get(col_name) is not None]
        if vals:
            chart_id = f"cht_{uuid.uuid4().hex[:10]}"
            file_name = f"{chart_id}.png"
            out_path = resolve_safe_path(charts_dir, file_name)

            fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=150)
            fig.patch.set_facecolor("#0B1020")
            ax.hist(vals, bins=min(8, max(3, len(vals))), color="#8B5CF6", edgecolor="#0B1020")
            _style_ax(ax, f"Distribution of {col_name}")
            fig.tight_layout()
            fig.savefig(out_path, dpi=150)
            plt.close(fig)

            generated.append(
                ChartSpec(
                    id=chart_id,
                    chart_type="histogram",
                    title=f"Distribution of {col_name}",
                    subtitle="Sample value frequency",
                    image_file=file_name,
                    image_url=f"/api/reports/charts/{file_name}",
                    x_key="name",
                    y_key="value",
                    series_data=[{"name": f"Row {i+1}", "value": v} for i, v in enumerate(vals)],
                )
            )

    return ChartGeneratorOutput(ok=True, charts=generated)


async def run_chart_generator(input_data: ChartGeneratorInput) -> ChartGeneratorOutput:
    """Generate Matplotlib chart PNGs and structured series metadata asynchronously."""
    return await asyncio.to_thread(_render_charts_sync, input_data)
