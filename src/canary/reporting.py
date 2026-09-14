from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .chart_metadata import build_metric_chart_metadata
from .db import Database
from .presentation import metric_context, metric_label, metric_order, status_label
from .utils import format_beijing_time, parse_timestamp


class ReportRenderer:
    def __init__(self, templates_dir: Path) -> None:
        self.environment = Environment(
            loader=FileSystemLoader(str(templates_dir)),
            autoescape=select_autoescape(["html", "xml"]),
        )
        self.echarts_runtime_path = Path(__file__).resolve().parent / "report_assets" / "echarts.min.js"

    @staticmethod
    def _decimal_places_for_step(step: float) -> int:
        if not math.isfinite(step) or step <= 0:
            return 2
        if step >= 100:
            return 0
        if step >= 10:
            return 0
        if step >= 1:
            return 1
        if step >= 0.1:
            return 2
        return min(4, max(0, math.ceil(-math.log10(step))))

    @classmethod
    def _format_number(cls, value: float | None, step: float = 1.0) -> str:
        if value is None or not math.isfinite(value):
            return "-"
        digits = cls._decimal_places_for_step(step)
        normalized = 0.0 if abs(value) < 10 ** -(digits + 1) else value
        return f"{normalized:,.{digits}f}"

    @classmethod
    def _format_metric_value(cls, value: float | None, unit: str, step: float = 1.0) -> str:
        return f"{cls._format_number(value, step)}{unit}" if value is not None else "-"

    @staticmethod
    def _nice_step(range_value: float, target_tick_count: int = 5) -> float:
        if not math.isfinite(range_value) or range_value <= 0:
            return 1.0
        rough_step = range_value / max(target_tick_count - 1, 1)
        magnitude = 10 ** math.floor(math.log10(rough_step))
        residual = rough_step / magnitude
        if residual <= 1:
            return magnitude
        if residual <= 2:
            return 2 * magnitude
        if residual <= 5:
            return 5 * magnitude
        return 10 * magnitude

    @classmethod
    def _build_y_axis(cls, values: list[float], target_tick_count: int = 5) -> dict[str, Any]:
        min_value = min(values)
        max_value = max(values)
        if min_value == max_value:
            padding = max(abs(max_value) * 0.12, 1.0)
            next_min = max(0.0, min_value - padding) if min_value >= 0 else min_value - padding
            next_max = max_value + padding
        else:
            padding = (max_value - min_value) * 0.08
            next_min = max(0.0, min_value - padding) if min_value >= 0 else min_value - padding
            next_max = max_value + padding
        step = cls._nice_step(next_max - next_min, target_tick_count)
        axis_min = math.floor(next_min / step) * step
        axis_max = math.ceil(next_max / step) * step
        ticks: list[float] = []
        value = axis_min
        while value <= axis_max + step * 0.5:
            ticks.append(round(value, 6))
            value += step
        return {"min": axis_min, "max": axis_max, "ticks": ticks, "step": step}

    @staticmethod
    def _build_time_axis(total_duration_sec: float, target_tick_count: int = 5) -> dict[str, Any]:
        safe_duration = max(float(total_duration_sec or 0.0), 1.0)
        step = safe_duration / max(target_tick_count - 1, 1)
        ticks = [(safe_duration * index) / max(target_tick_count - 1, 1) for index in range(target_tick_count)]
        return {"min": 0.0, "max": safe_duration, "ticks": ticks, "step": step}

    @staticmethod
    def _format_duration(seconds: float, step: float = 1.0) -> str:
        if not math.isfinite(seconds):
            return "-"
        safe_seconds = max(0.0, float(seconds))
        if safe_seconds >= 3600:
            total_minutes = round(safe_seconds / 60)
            hours = total_minutes // 60
            minutes = total_minutes % 60
            return f"{hours}小时{minutes}分"
        if safe_seconds >= 60:
            total_seconds = round(safe_seconds)
            minutes = total_seconds // 60
            remain_seconds = total_seconds % 60
            return f"{minutes}分{remain_seconds}秒"
        digits = 0 if step >= 10 else 1 if step >= 1 else 2
        return f"{safe_seconds:.{digits}f}秒"

    @staticmethod
    def _pad_leading_zero_gap(points: list[dict[str, float]]) -> list[dict[str, float]]:
        if not points:
            return points
        first_point = points[0]
        if not math.isfinite(first_point["time_sec"]) or first_point["time_sec"] <= 0:
            return points
        padded = [{"time_sec": 0.0, "value": 0.0}]
        if first_point["value"] != 0:
            padded.append({"time_sec": first_point["time_sec"], "value": 0.0})
        return [*padded, *points]

    @staticmethod
    def _pad_trailing_value_gap(
        points: list[dict[str, float]], total_duration_sec: float, fill_value: float = 0.0
    ) -> list[dict[str, float]]:
        if not points:
            return points
        last_point = points[-1]
        if not math.isfinite(last_point["time_sec"]) or last_point["time_sec"] >= total_duration_sec:
            return points
        if last_point["value"] != fill_value:
            return [
                *points,
                {"time_sec": last_point["time_sec"], "value": fill_value},
                {"time_sec": total_duration_sec, "value": fill_value},
            ]
        return [*points, {"time_sec": total_duration_sec, "value": fill_value}]

    @classmethod
    def _chart(
        cls,
        points: list[dict[str, Any]],
        session: dict[str, Any],
        unit: str,
        *,
        pad_trailing_zero_gap: bool = False,
        width: int = 860,
        height: int = 260,
    ) -> dict[str, Any]:
        started_at = parse_timestamp(session.get("started_at"))
        ended_at = parse_timestamp(session.get("ended_at"))
        normalized: list[dict[str, float]] = []

        for point in points:
            raw_value = point.get("value")
            if raw_value is None:
                continue
            value = float(raw_value)
            if not math.isfinite(value):
                continue
            normalized.append({"value": value, "elapsed_sec": float(point["elapsed_sec"])})

        if not normalized:
            return {
                "has_data": False,
                "width": width,
                "height": height,
                "summary_text": "",
                "min_text": "-",
                "max_text": "-",
                "y_step": 1.0,
            }

        max_elapsed = max(point["elapsed_sec"] for point in normalized)
        total_duration_sec = 0.0
        if started_at and ended_at:
            total_duration_sec = max(0.0, (ended_at - started_at).total_seconds())
        total_duration_sec = max(total_duration_sec, max_elapsed)
        if total_duration_sec <= 0:
            total_duration_sec = 1.0

        chart_points = [
            {
                "value": point["value"],
                "time_sec": point["elapsed_sec"],
            }
            for point in normalized
        ]

        actual_values = [point["value"] for point in chart_points]
        if pad_trailing_zero_gap:
            chart_points = cls._pad_trailing_value_gap(chart_points, total_duration_sec, 0.0)
        axis_values = [point["value"] for point in chart_points]
        min_value = min(actual_values)
        max_value = max(actual_values)
        padding = {"top": 24, "right": 24, "bottom": 44, "left": 72}
        plot_width = width - padding["left"] - padding["right"]
        plot_height = height - padding["top"] - padding["bottom"]
        y_axis = cls._build_y_axis(axis_values)
        x_axis = cls._build_time_axis(total_duration_sec)

        coords = []
        for point in chart_points:
            x = padding["left"] + (point["time_sec"] / max(x_axis["max"], 1.0)) * plot_width
            y = padding["top"] + (1 - (point["value"] - y_axis["min"]) / max(y_axis["max"] - y_axis["min"], 1.0)) * plot_height
            coords.append({"x": x, "y": y, "value": point["value"]})

        return {
            "has_data": True,
            "width": width,
            "height": height,
            "padding": padding,
            "plot_width": plot_width,
            "plot_height": plot_height,
            "polyline": " ".join(f"{point['x']:.2f},{point['y']:.2f}" for point in coords),
            "last_point": coords[-1],
            "x_ticks": [
                {
                    "x": padding["left"] + (tick / max(x_axis["max"], 1.0)) * plot_width,
                    "label": cls._format_duration(tick, x_axis["step"]),
                }
                for tick in x_axis["ticks"]
            ],
            "y_ticks": [
                {
                    "y": padding["top"] + (1 - (tick - y_axis["min"]) / max(y_axis["max"] - y_axis["min"], 1.0)) * plot_height,
                    "label": cls._format_number(tick, y_axis["step"]),
                }
                for tick in y_axis["ticks"]
            ],
            "x_axis_label": "运行时间",
            "y_axis_label": f"数值 ({unit})" if unit else "数值",
            "summary_text": f"Min {cls._format_metric_value(min_value, unit, y_axis['step'])} · Max {cls._format_metric_value(max_value, unit, y_axis['step'])}",
            "min_text": cls._format_metric_value(min_value, unit, y_axis["step"]),
            "max_text": cls._format_metric_value(max_value, unit, y_axis["step"]),
            "y_step": y_axis["step"],
        }

    def build_session_report_context(self, db: Database, session_id: str) -> dict[str, Any]:
        session = db.get_session(session_id)
        if not session:
            raise ValueError(f"Unknown session {session_id}")
        definitions = {d.metric_id: d for d in db.get_metric_definitions(session_id)}
        summary = db.metric_summary(session_id)
        metric_series = db.metric_series(session_id, slim=True)
        metric_gaps, metric_states = build_metric_chart_metadata(
            session,
            metric_series,
            db.list_metric_stream_events(session_id),
            definitions=list(definitions.values()),
        )
        ordered_metrics = [
            d.metric_id
            for d in sorted(definitions.values(), key=lambda d: metric_order(d.metric_id, d.order))
            if d.metric_id not in {"android_uid_rx_kibps", "android_uid_tx_kibps"}
        ]
        report_metrics = []
        for metric_name in ordered_metrics:
            definition = definitions[metric_name]
            unit = definition.unit
            stats = summary.get(metric_name, {"count": 0, "min": None, "max": None, "avg": None})
            chart = self._chart(
                metric_series.get(metric_name, []),
                session,
                unit,
                pad_trailing_zero_gap=False,
            )
            step = float(chart.get("y_step", 1.0))
            report_metrics.append(
                {
                    "metric_name": metric_name,
                    "label": metric_label(metric_name, definition.label),
                    "context": metric_context(metric_name, definition.scope),
                    "source": definition.source,
                    "source_label": (
                        {
                            "android.proc.stat": "proc CPU",
                            "android.proc.status": "proc RSS",
                            "android.meminfo": "MemoryInfo",
                            "android.netstats.uid": "UID 计数",
                            "android.uid_counters": "UID 计数",
                            "android.connectivity.uid": "UID 计数",
                            "android.netd.uid": "UID 计数",
                            "instruments.sysmon": "Instruments",
                            "instruments.sysmon.cpu_time": "Instruments",
                            "instruments.graphics": "Graphics",
                            "instruments.energy": "Energy",
                            "pcapd": "pcapd",
                        }.get(definition.source, definition.source)
                    ),
                    "scope": definition.scope,
                    "unit": unit,
                    "scope_label": (
                        {
                            "main_process": "主进程",
                            "selected_process": "指定进程",
                            "app_uid": "应用 UID",
                            "shared_uid": "共享 UID（包含其他应用）",
                            "device": "设备级",
                        }.get(definition.scope, definition.scope)
                    ),
                    "source_note": None,
                    "network_directions": (
                        [
                            {"label": label, "text": self._format_metric_value(summary.get(name, {}).get("avg"), unit, step)}
                            for name, label in [("android_uid_rx_kibps", "接收均值"), ("android_uid_tx_kibps", "发送均值")]
                        ]
                        if metric_name == "android_uid_total_kibps"
                        else []
                    ),
                    "stats": stats,
                    "chart": chart,
                    "chart_payload": {
                        "points": metric_series.get(metric_name, []),
                        "directions": (
                            {
                                key: metric_series.get(name, [])
                                for key, name in [("rx", "android_uid_rx_kibps"), ("tx", "android_uid_tx_kibps")]
                            }
                            if metric_name == "android_uid_total_kibps"
                            else {}
                        ),
                        "gaps": metric_gaps.get(metric_name, []),
                        "state": metric_states.get(metric_name),
                        "unit": unit,
                        "started_at": session.get("started_at"),
                        "ended_at": session.get("ended_at"),
                    },
                    "headline_number": self._format_number(
                        stats.get("max") if metric_name == "app_energy_impact" else stats.get("avg"), step
                    ),
                    "headline_value": self._format_metric_value(
                        stats.get("max") if metric_name == "app_energy_impact" else stats.get("avg"),
                        unit,
                        step,
                    ),
                    "headline_caption": "累计总量" if metric_name == "app_energy_impact" else "平均值",
                    "avg_text": self._format_metric_value(stats.get("avg"), unit, step),
                    "min_text": self._format_metric_value(stats.get("min"), unit, step),
                    "max_text": self._format_metric_value(stats.get("max"), unit, step),
                }
            )
        report_alerts = [
            {
                **alert,
                "metric_label": (
                    metric_label(
                        alert["metric_name"], definitions[alert["metric_name"]].label if alert["metric_name"] in definitions else None
                    )
                ),
            }
            for alert in db.list_alerts(session_id)
        ]
        logs = db.list_logs(session_id, limit=200)
        platform_issues = [log for log in logs if log.get("source") == "platform" and log.get("level") in {"WARNING", "ERROR"}]
        latest_pss = db.metric_series(session_id, limit_per_metric=1).get("android_pss_mib", [])
        memory_breakdown = latest_pss[-1]["payload"].get("breakdown_mib") if latest_pss else None
        memory_labels = {
            "java": "Java Heap",
            "native": "Native Heap",
            "graphics": "Graphics",
            "code": "Code",
            "stack": "Stack",
            "private_other": "Private Other",
            "system": "System",
        }
        return {
            "memory_breakdown": [
                {
                    "label": memory_labels.get(key, key),
                    "pss": self._format_metric_value(value.get("pss_mib"), "MiB"),
                    "rss": self._format_metric_value(value.get("rss_mib"), "MiB"),
                }
                for key, value in (memory_breakdown or {}).items()
            ],
            "memory_breakdown_ts": format_beijing_time(latest_pss[-1]["ts"]) if latest_pss else None,
            "session": {
                **session,
                "started_at": format_beijing_time(session.get("started_at")),
                "ended_at": format_beijing_time(session.get("ended_at")),
            },
            "definitions": list(definitions.values()),
            "report_metrics": report_metrics,
            "logs": logs,
            "alerts": report_alerts,
            "status_label": status_label(session.get("status", "")),
            "platform_issues": platform_issues,
            "has_metric_data": bool(report_metrics),
        }

    def render_session_report_html(self, db: Database, session_id: str) -> str:
        template = self.environment.get_template("report.html")
        context = self.build_session_report_context(db, session_id)
        context["echarts_runtime"] = self.echarts_runtime_path.read_text(encoding="utf-8")
        return template.render(**context)

    def render_session_report(self, db: Database, session_id: str, output_path: Path) -> Path:
        html = self.render_session_report_html(db, session_id)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(html, encoding="utf-8")
        return output_path
