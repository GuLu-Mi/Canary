from __future__ import annotations

import ast
import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any


DISPLAY_TZ = timezone(timedelta(hours=8))
# 保留旧名称以兼容外部引用
BEIJING_TZ = DISPLAY_TZ
DISPLAY_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_now_iso() -> str:
    return utc_now().isoformat()


def parse_timestamp(value: str | None, *, default_tz: timezone | None = UTC) -> datetime | None:
    """Parse an ISO-8601 timestamp string into a timezone-aware datetime.

    Returns *None* when *value* is empty or cannot be parsed.  Naive
    timestamps are assumed to be in *default_tz* (UTC by default).
    """
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None and default_tz is not None:
        dt = dt.replace(tzinfo=default_tz)
    return dt


def format_beijing_time(value: str | None) -> str | None:
    if not value:
        return None
    dt = parse_timestamp(value)
    if dt is None:
        # Return the raw text when the timestamp cannot be parsed.
        return str(value).strip() or None
    return dt.astimezone(DISPLAY_TZ).strftime(DISPLAY_TIME_FORMAT)


def beijing_now_text() -> str:
    return utc_now().astimezone(DISPLAY_TZ).strftime(DISPLAY_TIME_FORMAT)


def format_session_display_name(session_name: str | None, bundle_id: str | None, device_udid: str | None) -> str | None:
    if not session_name:
        return session_name
    base = bundle_id or device_udid
    if not base:
        return session_name
    prefix = f"{base} @ "
    if not session_name.startswith(prefix):
        return session_name
    suffix = session_name[len(prefix) :].strip()
    # Only rewrite auto-generated ISO-like names, not user-entered custom names.
    if "T" not in suffix and "Z" not in suffix and "+" not in suffix[10:] and "-" not in suffix[10:]:
        return session_name
    formatted = format_beijing_time(suffix)
    if not formatted:
        return session_name
    return f"{base} @ {formatted}"


def ensure_parent(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def loads_json(value: str | None, default: Any) -> Any:
    if not value:
        return default
    return json.loads(value)


def dumps_json(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False)


def mb_from_bytes(value: int | float | None) -> float | None:
    if value is None:
        return None
    return round(float(value) / (1024 * 1024), 3)


def celsius_from_ios_temperature(value: int | float | None) -> float | None:
    if value is None:
        return None
    raw = float(value)
    if raw > 200:
        return round(raw / 100.0, 2)
    return round(raw, 2)


def try_parse_json_line(line: str) -> Any | None:
    text = line.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def try_parse_python_literal_fragment(line: str) -> Any | None:
    text = line.strip()
    if not text:
        return None
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start < 0 or end < start:
            continue
        fragment = text[start : end + 1]
        try:
            return ast.literal_eval(fragment)
        except (ValueError, SyntaxError):
            continue
    return None


def flatten_numeric(prefix: str, value: Any) -> dict[str, float]:
    flattened: dict[str, float] = {}
    if isinstance(value, bool):
        return flattened
    if isinstance(value, (int, float)):
        flattened[prefix] = float(value)
        return flattened
    if isinstance(value, dict):
        for key, nested in value.items():
            child = f"{prefix}.{key}" if prefix else str(key)
            flattened.update(flatten_numeric(child, nested))
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            child = f"{prefix}.{index}" if prefix else str(index)
            flattened.update(flatten_numeric(child, nested))
    return flattened


def extract_app_energy_metric(payload: Any) -> tuple[float | None, str | None]:
    flattened = flatten_numeric("", payload)
    if not flattened:
        return None, None

    preferred_keys = (
        "energy.cost",
        "energy_impact",
        "energyImpact",
        "app_energy_impact",
    )
    for key in preferred_keys:
        if key in flattened:
            return flattened[key], key

    suffixes = tuple(f".{key}" for key in preferred_keys)
    for key, value in flattened.items():
        if key.endswith(suffixes):
            return value, key
    return None, None


def extract_energy_gauge_key(payload: Any) -> str | None:
    flattened = flatten_numeric("", payload)
    if not flattened:
        return None

    preferred_key = "kIDEGaugeSecondsSinceInitialQueryKey"
    if preferred_key in flattened:
        value = flattened[preferred_key]
        return str(int(value)) if float(value).is_integer() else str(value)

    suffix = f".{preferred_key}"
    for key, value in flattened.items():
        if key.endswith(suffix):
            return str(int(value)) if float(value).is_integer() else str(value)
    return None
