from __future__ import annotations

from typing import Any


BATTERY_TEMPERATURE_UNAVAILABLE_MESSAGE = "当前设备未提供实时电池温度，无法采集此指标。"


PROCESS_STREAM_METRICS = {
    "sysmon": ("cpu_usage", "phys_footprint_mb", "resident_size_mb"),
    "network": ("app_network_kbps",),
    "graphics": ("app_fps",),
    "energy": ("app_energy_impact",),
}

STREAM_METRICS = {**PROCESS_STREAM_METRICS, "battery": ("battery_temp_c",)}

REQUEST_STREAMS = {
    "cpu": ("sysmon",),
    "memory": ("sysmon",),
    "network": ("network",),
    "fps": ("graphics",),
    "battery": ("energy", "battery"),
    "energy": ("energy",),
}


def chart_metrics_for_session(session: dict[str, Any], metrics: dict[str, list[dict[str, Any]]]) -> dict[str, str]:
    selected_streams = {
        stream_name
        for selected_metric in session.get("metrics") or []
        for stream_name in REQUEST_STREAMS.get(selected_metric, ())
    }
    owners = {
        metric_name: stream_name
        for stream_name, stream_metrics in STREAM_METRICS.items()
        if stream_name in selected_streams
        for metric_name in stream_metrics
    }
    owners.update(
        {
            metric_name: stream_name
            for stream_name, stream_metrics in STREAM_METRICS.items()
            for metric_name in stream_metrics
            if metric_name in metrics
        }
    )
    return owners


def stream_event_message(event: dict[str, Any] | None) -> str | None:
    payload = (event or {}).get("payload") or {}
    message = payload.get("message")
    return str(message) if message else None


def build_metric_chart_metadata(
    session: dict[str, Any],
    metrics: dict[str, list[dict[str, Any]]],
    stream_events: list[dict[str, Any]],
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, Any]]]:
    owners = chart_metrics_for_session(session, metrics)
    events_by_stream: dict[str, list[dict[str, Any]]] = {}
    for event in stream_events:
        events_by_stream.setdefault(str(event["stream_name"]), []).append(event)

    terminal = session.get("status") in {"finished", "error"}
    session_end = session.get("ended_at")
    metric_gaps: dict[str, list[dict[str, Any]]] = {}
    metric_states: dict[str, dict[str, Any]] = {}

    for metric_name, stream_name in owners.items():
        points = metrics.get(metric_name) or []
        # Older collectors persisted a NULL row even when diagnostics omitted Temperature.
        missing_temperature = stream_name == "battery" and bool(points) and all(point.get("value") is None for point in points)
        if stream_name == "battery":
            points = [point for point in points if point.get("value") is not None]
        first_sample_ts = points[0].get("ts") if points else None
        last_sample_ts = points[-1].get("ts") if points else None
        events = events_by_stream.get(stream_name, [])
        last_event = events[-1] if events else None
        open_gap: dict[str, Any] | None = None
        gaps: list[dict[str, Any]] = []

        if first_sample_ts:
            for event in events:
                event_type = event["event_type"]
                if event_type in {"interrupted", "unavailable"} or (stream_name == "battery" and event_type == "failed"):
                    if open_gap is None:
                        reason = {
                            "unavailable": "temperature-unavailable",
                            "failed": "diagnostics-error",
                        }.get(event_type, "stream-interrupted")
                        open_gap = {
                            "start_ts": event["ts"],
                            "end_ts": None,
                            "stream_name": stream_name,
                            "reason": reason,
                            "message": stream_event_message(event),
                        }
                    continue
                if event_type == "pid-lost":
                    if open_gap is not None:
                        open_gap["end_ts"] = event["ts"]
                        gaps.append(open_gap)
                    open_gap = {
                        "start_ts": event["ts"],
                        "end_ts": None,
                        "stream_name": stream_name,
                        "reason": "pid-lost",
                        "message": stream_event_message(event),
                    }
                    continue
                if event_type in {"recovered", "failed", "stopped"} and open_gap is not None:
                    open_gap["end_ts"] = event["ts"]
                    gaps.append(open_gap)
                    open_gap = None

        if open_gap is not None:
            if terminal and session_end:
                open_gap["end_ts"] = session_end
            gaps.append(open_gap)

        latest_event_type = last_event["event_type"] if last_event else None
        state = "waiting"
        if latest_event_type == "unavailable":
            state = "unavailable"
        elif latest_event_type == "failed":
            state = "failed"
        elif missing_temperature:
            state = "unavailable"
        elif gaps and gaps[-1]["end_ts"] is None:
            state = "interrupted"
        elif first_sample_ts:
            state = "finished" if terminal else "collecting"
        elif terminal:
            state = "finished"

        metric_gaps[metric_name] = gaps
        metric_states[metric_name] = {
            "state": state,
            "stream_name": stream_name,
            "first_sample_ts": first_sample_ts,
            "last_sample_ts": last_sample_ts,
            "last_event_ts": last_event.get("ts") if last_event else None,
            "message": (
                BATTERY_TEMPERATURE_UNAVAILABLE_MESSAGE
                if state == "unavailable" and not stream_event_message(last_event)
                else stream_event_message(last_event)
            ),
        }

    return metric_gaps, metric_states
