from __future__ import annotations

from typing import Any


def stream_event_message(event: dict[str, Any] | None) -> str | None:
    payload = (event or {}).get("payload") or {}
    message = payload.get("message")
    return str(message) if message else None


def build_metric_chart_metadata(session, metrics, events, *, definitions):
    gaps_by_metric, states = {}, {}
    terminal = session.get("status") in {"finished", "error"}
    for definition in definitions:
        name = definition.metric_id
        points = metrics.get(name, [])
        relevant = [e for e in events if e["stream_name"] == name]
        gaps = []
        opened = None
        state = "waiting"
        last_message = None
        for event in relevant:
            kind = event["event_type"]
            message = stream_event_message(event)
            if kind in {"switching", "gap", "waiting_target", "unsupported"}:
                if opened is not None and opened["reason"] != kind:
                    opened["end_ts"] = event["ts"]
                    gaps.append(opened)
                    opened = None
                if opened is None:
                    opened = {"start_ts": event["ts"], "end_ts": None, "stream_name": name, "reason": kind, "message": message}
                state = {"unsupported": "failed", "gap": "interrupted"}.get(kind, kind)
                last_message = message
            elif kind == "collecting":
                if opened is not None:
                    opened["end_ts"] = event["ts"]
                    gaps.append(opened)
                    opened = None
                state = "collecting"
                last_message = None
            elif kind == "starting" and opened is None:
                state = "waiting"
                last_message = message
        if opened:
            if terminal:
                opened["end_ts"] = session.get("ended_at")
            gaps.append(opened)
        if terminal and state != "failed":
            state = "finished"
        gaps_by_metric[name] = gaps
        states[name] = {
            "state": state,
            "stream_name": name,
            "first_sample_ts": points[0]["ts"] if points else None,
            "last_sample_ts": points[-1]["ts"] if points else None,
            "last_event_ts": relevant[-1]["ts"] if relevant else None,
            "message": last_message,
        }
    return gaps_by_metric, states
