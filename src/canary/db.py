from __future__ import annotations

import logging
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .schemas import DeviceInfo, SessionCreateRequest
from .utils import beijing_now_text, dumps_json, format_beijing_time, format_session_display_name, loads_json, utc_now_iso

logger = logging.getLogger(__name__)

_SAFE_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _validate_identifier(name: str, kind: str = "identifier") -> str:
    """校验 SQL 标识符（表名/列名），防止 SQL 注入。"""
    if not _SAFE_IDENTIFIER_RE.match(name):
        raise ValueError(f"不安全的 SQL {kind}: {name!r}")
    return name


class Database:
    # 批量写入阈值：累积 N 条或超过 T 秒后自动 commit
    _FLUSH_COUNT_THRESHOLD = 20
    _FLUSH_TIME_THRESHOLD = 0.5  # seconds

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._pending_count = 0
        self._last_flush_at = time.monotonic()
        self.init_schema()

    def init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS devices (
                    udid TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    product_type TEXT,
                    product_version TEXT,
                    build_version TEXT,
                    connection_type TEXT,
                    device_class TEXT,
                    cpu_core_count INTEGER,
                    last_seen_at TEXT,
                    raw_json TEXT
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    session_name TEXT NOT NULL,
                    device_udid TEXT NOT NULL,
                    bundle_id TEXT,
                    pid INTEGER,
                    status TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    thresholds_json TEXT NOT NULL,
                    duration_sec INTEGER,
                    started_at TEXT,
                    ended_at TEXT,
                    error_message TEXT
                );

                CREATE TABLE IF NOT EXISTS collector_nodes (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    host_name TEXT,
                    role TEXT,
                    adapter_mode TEXT,
                    status TEXT,
                    device_count INTEGER,
                    running_session_count INTEGER,
                    last_seen_at TEXT,
                    raw_json TEXT
                );

                CREATE TABLE IF NOT EXISTS metric_samples (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    metric_name TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    value REAL,
                    unit TEXT,
                    payload_json TEXT
                );

                CREATE TABLE IF NOT EXISTS metric_stream_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    stream_name TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS log_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    source TEXT NOT NULL,
                    level TEXT NOT NULL,
                    message TEXT NOT NULL,
                    payload_json TEXT
                );

                CREATE TABLE IF NOT EXISTS alert_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    level TEXT NOT NULL,
                    metric_name TEXT NOT NULL,
                    message TEXT NOT NULL,
                    payload_json TEXT
                );

                CREATE TABLE IF NOT EXISTS artifacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    path TEXT NOT NULL,
                    metadata_json TEXT
                );
                """
            )
            self._conn.commit()
        self._ensure_column("devices", "cpu_core_count", "INTEGER")
        self._ensure_column("sessions", "node_id", "TEXT")
        self._ensure_column("sessions", "node_name", "TEXT")
        self._ensure_column("sessions", "source_type", "TEXT DEFAULT 'local'")
        self._ensure_column("sessions", "report_html_path", "TEXT")
        self._ensure_column("sessions", "sample_count_cached", "INTEGER")
        self._ensure_column("sessions", "summary_json", "TEXT")
        self._ensure_column("sessions", "metrics_snapshot_json", "TEXT")
        self._ensure_column("sessions", "metric_gaps_snapshot_json", "TEXT")
        self._ensure_column("sessions", "metric_states_snapshot_json", "TEXT")
        self._ensure_column("sessions", "logs_snapshot_json", "TEXT")
        self._ensure_column("sessions", "alerts_snapshot_json", "TEXT")
        self._ensure_column("sessions", "shared_report_synced_at", "TEXT")
        # 索引：加速按 session_id 查询指标、日志、告警、产物
        with self._lock:
            self._conn.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_metric_samples_session_id ON metric_samples(session_id);
                CREATE INDEX IF NOT EXISTS idx_metric_stream_events_session_stream ON metric_stream_events(session_id, stream_name, id);
                CREATE INDEX IF NOT EXISTS idx_log_events_session_id ON log_events(session_id);
                CREATE INDEX IF NOT EXISTS idx_alert_events_session_id ON alert_events(session_id);
                CREATE INDEX IF NOT EXISTS idx_artifacts_session_id ON artifacts(session_id);
                """
            )
            self._conn.commit()

    def flush(self) -> None:
        """将所有未提交的写入刷盘。在读操作前或 session 结束时调用。"""
        with self._lock:
            if self._pending_count > 0:
                self._conn.commit()
                self._pending_count = 0
                self._last_flush_at = time.monotonic()

    def _auto_flush(self) -> None:
        """在持有 _lock 的上下文中调用：根据阈值决定是否自动 commit。"""
        self._pending_count += 1
        if (
            self._pending_count >= self._FLUSH_COUNT_THRESHOLD
            or (time.monotonic() - self._last_flush_at) >= self._FLUSH_TIME_THRESHOLD
        ):
            self._conn.commit()
            self._pending_count = 0
            self._last_flush_at = time.monotonic()

    def _ensure_column(self, table_name: str, column_name: str, definition: str) -> None:
        _validate_identifier(table_name, "table name")
        _validate_identifier(column_name, "column name")
        # definition 只允许类型关键字和简单默认值（如 "TEXT DEFAULT 'local'"）
        if not re.match(r"^[A-Za-z]+(\s+DEFAULT\s+'[A-Za-z0-9_]*')?$", definition):
            raise ValueError(f"不安全的列定义: {definition!r}")
        with self._lock:
            columns = {
                row["name"]
                for row in self._conn.execute(f"PRAGMA table_info({table_name})").fetchall()
            }
            if column_name in columns:
                return
            self._conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")
            self._conn.commit()

    def _record_exists(self, table_name: str, key_column: str, key_value: Any) -> bool:
        _validate_identifier(table_name, "table name")
        _validate_identifier(key_column, "column name")
        row = self._conn.execute(
            f"SELECT 1 FROM {table_name} WHERE {key_column}=? LIMIT 1",
            (key_value,),
        ).fetchone()
        return row is not None

    @staticmethod
    def _session_query() -> str:
        return """
            SELECT
                s.*,
                CASE
                    WHEN s.status IN ('queued', 'starting', 'running', 'stopping')
                        THEN COALESCE(mc.live_count, 0)
                    ELSE COALESCE(s.sample_count_cached, 0)
                END AS sample_count
            FROM sessions s
            LEFT JOIN (
                SELECT session_id, COUNT(*) AS live_count
                FROM metric_samples
                GROUP BY session_id
            ) mc ON mc.session_id = s.id
        """

    def upsert_devices(self, devices: list[DeviceInfo]) -> None:
        with self._lock:
            for device in devices:
                last_seen_at = device.last_seen_at.isoformat() if device.last_seen_at else utc_now_iso()
                raw_json = dumps_json(device.raw)
                self._conn.execute(
                    """
                    INSERT INTO devices (
                        udid, name, product_type, product_version, build_version,
                        connection_type, device_class, cpu_core_count, last_seen_at, raw_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(udid) DO UPDATE SET
                        name=excluded.name,
                        product_type=excluded.product_type,
                        product_version=excluded.product_version,
                        build_version=excluded.build_version,
                        connection_type=excluded.connection_type,
                        device_class=excluded.device_class,
                        cpu_core_count=COALESCE(excluded.cpu_core_count, devices.cpu_core_count),
                        last_seen_at=excluded.last_seen_at,
                        raw_json=excluded.raw_json
                    """,
                    (
                        device.udid,
                        device.name,
                        device.product_type,
                        device.product_version,
                        device.build_version,
                        device.connection_type,
                        device.device_class,
                        device.cpu_core_count,
                        last_seen_at,
                        raw_json,
                    ),
                )
                # 回填：当内存对象缺少 cpu_core_count 时，从数据库读取 COALESCE 后的实际值
                if device.cpu_core_count is None:
                    row = self._conn.execute(
                        "SELECT cpu_core_count FROM devices WHERE udid=?",
                        (device.udid,),
                    ).fetchone()
                    if row and row["cpu_core_count"] is not None:
                        device.cpu_core_count = row["cpu_core_count"]
            self._conn.commit()

    def list_known_devices(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT udid, name, product_type, product_version, build_version, connection_type, device_class, cpu_core_count, last_seen_at
                FROM devices
                ORDER BY COALESCE(last_seen_at, '') DESC, name ASC
                """
            ).fetchall()
        return [
            {
                "udid": row["udid"],
                "name": row["name"],
                "product_type": row["product_type"],
                "product_version": row["product_version"],
                "build_version": row["build_version"],
                "connection_type": row["connection_type"],
                "device_class": row["device_class"],
                "cpu_core_count": row["cpu_core_count"],
                "last_seen_at": format_beijing_time(row["last_seen_at"]),
            }
            for row in rows
        ]

    def upsert_collector_node(self, payload: dict[str, Any]) -> None:
        node_id = str(payload.get("node_id") or payload.get("id") or "").strip()
        if not node_id:
            raise ValueError("node_id is required")
        node_name = str(payload.get("node_name") or payload.get("name") or node_id).strip() or node_id
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO collector_nodes (
                    id, name, host_name, role, adapter_mode, status,
                    device_count, running_session_count, last_seen_at, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    host_name=excluded.host_name,
                    role=excluded.role,
                    adapter_mode=excluded.adapter_mode,
                    status=excluded.status,
                    device_count=excluded.device_count,
                    running_session_count=excluded.running_session_count,
                    last_seen_at=excluded.last_seen_at,
                    raw_json=excluded.raw_json
                """,
                (
                    node_id,
                    node_name,
                    payload.get("host_name"),
                    payload.get("role"),
                    payload.get("adapter_mode"),
                    payload.get("status") or "online",
                    int(payload.get("device_count") or 0),
                    int(payload.get("running_session_count") or 0),
                    payload.get("last_seen_at") or utc_now_iso(),
                    dumps_json(payload),
                ),
            )
            self._conn.commit()

    def list_collector_nodes(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, name, host_name, role, adapter_mode, status, device_count, running_session_count, last_seen_at
                FROM collector_nodes
                ORDER BY COALESCE(last_seen_at, '') DESC, name ASC
                """
            ).fetchall()
        return [
            {
                "node_id": row["id"],
                "node_name": row["name"],
                "host_name": row["host_name"],
                "role": row["role"],
                "adapter_mode": row["adapter_mode"],
                "status": row["status"] or "online",
                "device_count": int(row["device_count"] or 0),
                "running_session_count": int(row["running_session_count"] or 0),
                "last_seen_at": format_beijing_time(row["last_seen_at"]),
            }
            for row in rows
        ]

    def count_active_sessions(self) -> int:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT COUNT(*)
                FROM sessions
                WHERE status IN ('queued', 'starting', 'running', 'stopping')
                """
            ).fetchone()
        return int(row[0] if row else 0)

    def create_session(
        self,
        payload: SessionCreateRequest,
        *,
        node_id: str | None = None,
        node_name: str | None = None,
        source_type: str = "local",
    ) -> dict[str, Any]:
        session_id = uuid.uuid4().hex
        session_label = payload.bundle_id or payload.device_udid
        record = {
            "id": session_id,
            "session_name": payload.session_name or f"{session_label} @ {beijing_now_text()}",
            "device_udid": payload.device_udid,
            "bundle_id": payload.bundle_id,
            "pid": None,
            "status": "queued",
            "metrics": payload.metrics,
            "thresholds": payload.thresholds,
            "duration_sec": payload.duration_sec,
            "started_at": None,
            "ended_at": None,
            "error_message": None,
            "node_id": node_id,
            "node_name": node_name,
            "source_type": source_type,
            "report_html_path": None,
            "sample_count_cached": 0,
        }
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO sessions (
                    id, session_name, device_udid, bundle_id, pid, status,
                    metrics_json, thresholds_json, duration_sec, started_at, ended_at, error_message,
                    node_id, node_name, source_type, report_html_path, sample_count_cached
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["id"],
                    record["session_name"],
                    record["device_udid"],
                    record["bundle_id"],
                    record["pid"],
                    record["status"],
                    dumps_json(record["metrics"]),
                    dumps_json(record["thresholds"]),
                    record["duration_sec"],
                    record["started_at"],
                    record["ended_at"],
                    record["error_message"],
                    record["node_id"],
                    record["node_name"],
                    record["source_type"],
                    record["report_html_path"],
                    record["sample_count_cached"],
                ),
            )
            self._conn.commit()
        return record

    # 状态只允许向前转换，防止竞态导致状态回退
    _STATUS_ORDER: dict[str, int] = {
        "queued": 0,
        "starting": 1,
        "running": 2,
        "stopping": 3,
        "finished": 4,
        "error": 4,  # error 与 finished 同级，都是终态
    }

    def update_session_status(
        self,
        session_id: str,
        *,
        status: str,
        started_at: str | None = None,
        ended_at: str | None = None,
        error_message: str | None = None,
    ) -> None:
        with self._lock:
            row = self._conn.execute(
                "SELECT status FROM sessions WHERE id=?", (session_id,)
            ).fetchone()
            if row:
                current = row[0] if isinstance(row, tuple) else row["status"]
                current_order = self._STATUS_ORDER.get(current, -1)
                new_order = self._STATUS_ORDER.get(status, -1)
                if new_order < current_order:
                    return  # 拒绝状态回退
            self._conn.execute(
                """
                UPDATE sessions
                SET status=?,
                    started_at=COALESCE(?, started_at),
                    ended_at=COALESCE(?, ended_at),
                    error_message=?
                WHERE id=?
                """,
                (status, started_at, ended_at, error_message, session_id),
            )
            self._conn.commit()

    def update_session_pid(self, session_id: str, pid: int | None) -> None:
        with self._lock:
            self._conn.execute("UPDATE sessions SET pid=? WHERE id=?", (pid, session_id))
            self._conn.commit()

    def mark_session_report_ready(self, session_id: str, report_html_path: str, *, sample_count: int | None = None) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE sessions
                SET report_html_path=?,
                    sample_count_cached=COALESCE(?, sample_count_cached)
                WHERE id=?
                """,
                (report_html_path, sample_count, session_id),
            )
            self._conn.commit()

    def mark_session_shared_synced(self, session_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET shared_report_synced_at=? WHERE id=?",
                (utc_now_iso(), session_id),
            )
            self._conn.commit()

    def list_pending_shared_report_ids(self, limit: int = 20) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id
                FROM sessions
                WHERE status IN ('finished', 'error')
                  AND report_html_path IS NOT NULL
                  AND TRIM(report_html_path) <> ''
                  AND shared_report_synced_at IS NULL
                ORDER BY COALESCE(ended_at, started_at, id) ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [str(row["id"]) for row in rows]

    def import_shared_session(self, payload: dict[str, Any], report_html_path: str) -> None:
        session = payload.get("session") or {}
        detail = payload.get("detail") or {}
        node = payload.get("node") or {}
        session_id = str(session.get("id") or "").strip()
        if not session_id:
            raise ValueError("session.id is required")

        with self._lock:
            self._conn.execute(
                """
                INSERT INTO sessions (
                    id, session_name, device_udid, bundle_id, pid, status,
                    metrics_json, thresholds_json, duration_sec, started_at, ended_at, error_message,
                    node_id, node_name, source_type, report_html_path, sample_count_cached,
                    summary_json, metrics_snapshot_json, metric_gaps_snapshot_json, metric_states_snapshot_json,
                    logs_snapshot_json, alerts_snapshot_json,
                    shared_report_synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    session_name=excluded.session_name,
                    device_udid=excluded.device_udid,
                    bundle_id=excluded.bundle_id,
                    pid=excluded.pid,
                    status=excluded.status,
                    metrics_json=excluded.metrics_json,
                    thresholds_json=excluded.thresholds_json,
                    duration_sec=excluded.duration_sec,
                    started_at=excluded.started_at,
                    ended_at=excluded.ended_at,
                    error_message=excluded.error_message,
                    node_id=excluded.node_id,
                    node_name=excluded.node_name,
                    source_type=excluded.source_type,
                    report_html_path=excluded.report_html_path,
                    sample_count_cached=excluded.sample_count_cached,
                    summary_json=excluded.summary_json,
                    metrics_snapshot_json=excluded.metrics_snapshot_json,
                    metric_gaps_snapshot_json=excluded.metric_gaps_snapshot_json,
                    metric_states_snapshot_json=excluded.metric_states_snapshot_json,
                    logs_snapshot_json=excluded.logs_snapshot_json,
                    alerts_snapshot_json=excluded.alerts_snapshot_json,
                    shared_report_synced_at=excluded.shared_report_synced_at
                """,
                (
                    session_id,
                    session.get("session_name") or session_id,
                    session.get("device_udid") or "-",
                    session.get("bundle_id"),
                    session.get("pid"),
                    session.get("status") or "finished",
                    dumps_json(session.get("metrics") or []),
                    dumps_json(session.get("thresholds") or {}),
                    session.get("duration_sec"),
                    session.get("started_at"),
                    session.get("ended_at"),
                    session.get("error_message"),
                    session.get("node_id") or node.get("node_id") or node.get("id"),
                    session.get("node_name") or node.get("node_name") or node.get("name"),
                    "uploaded",
                    report_html_path,
                    int(session.get("sample_count") or 0),
                    dumps_json(detail.get("summary") or {}),
                    dumps_json(detail.get("metrics") or {}),
                    dumps_json(detail.get("metric_gaps") or {}),
                    dumps_json(detail.get("metric_states") or {}),
                    dumps_json(detail.get("logs") or []),
                    dumps_json(detail.get("alerts") or []),
                    utc_now_iso(),
                ),
            )
            self._conn.commit()

    def add_metric(
        self,
        session_id: str,
        metric_name: str,
        scope: str,
        value: float | None,
        unit: str | None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO metric_samples (session_id, ts, metric_name, scope, value, unit, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, utc_now_iso(), metric_name, scope, value, unit, dumps_json(payload or {})),
            )
            self._auto_flush()

    def add_log(
        self,
        session_id: str,
        source: str,
        level: str,
        message: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO log_events (session_id, ts, source, level, message, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (session_id, utc_now_iso(), source, level, message, dumps_json(payload or {})),
            )
            self._auto_flush()

    def add_metric_stream_event(
        self,
        session_id: str,
        stream_name: str,
        event_type: str,
        payload: dict[str, Any] | None = None,
        *,
        ts: str | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO metric_stream_events (session_id, ts, stream_name, event_type, payload_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, ts or utc_now_iso(), stream_name, event_type, dumps_json(payload or {})),
            )
            self._auto_flush()

    def add_alert(
        self,
        session_id: str,
        level: str,
        metric_name: str,
        message: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO alert_events (session_id, ts, level, metric_name, message, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (session_id, utc_now_iso(), level, metric_name, message, dumps_json(payload or {})),
            )
            self._auto_flush()

    def add_artifact(self, session_id: str, kind: str, path: str, metadata: dict[str, Any] | None = None) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO artifacts (session_id, ts, kind, path, metadata_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, utc_now_iso(), kind, path, dumps_json(metadata or {})),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def _session_row_to_dict(self, row: sqlite3.Row, *, raw_timestamps: bool = False) -> dict[str, Any]:
        raw_name = row["session_name"]
        bundle_id = row["bundle_id"]
        device_udid = row["device_udid"]
        fmt = (lambda v: v) if raw_timestamps else format_beijing_time
        return {
            "id": row["id"],
            "session_name": format_session_display_name(raw_name, bundle_id, device_udid) or raw_name,
            "device_udid": device_udid,
            "bundle_id": bundle_id,
            "pid": row["pid"],
            "status": row["status"],
            "metrics": loads_json(row["metrics_json"], []),
            "thresholds": loads_json(row["thresholds_json"], {}),
            "duration_sec": row["duration_sec"],
            "started_at": fmt(row["started_at"]),
            "ended_at": fmt(row["ended_at"]),
            "error_message": row["error_message"],
            "node_id": row["node_id"] if "node_id" in row.keys() else None,
            "node_name": row["node_name"] if "node_name" in row.keys() else None,
            "source_type": row["source_type"] if "source_type" in row.keys() else "local",
            "report_html_path": row["report_html_path"] if "report_html_path" in row.keys() else None,
            "sample_count": int(row["sample_count"] if "sample_count" in row.keys() and row["sample_count"] is not None else 0),
        }

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                f"""
                {self._session_query()}
                WHERE s.id=?
                LIMIT 1
                """,
                (session_id,),
            ).fetchone()
        return self._session_row_to_dict(row) if row else None

    def get_session_raw(self, session_id: str) -> dict[str, Any] | None:
        """Return session dict with original UTC timestamps (no Beijing formatting)."""
        with self._lock:
            row = self._conn.execute(
                f"""
                {self._session_query()}
                WHERE s.id=?
                LIMIT 1
                """,
                (session_id,),
            ).fetchone()
        return self._session_row_to_dict(row, raw_timestamps=True) if row else None

    def get_session_summary(self, session_id: str) -> dict[str, Any] | None:
        return self.get_session(session_id)

    def delete_session(self, session_id: str) -> bool:
        with self._lock:
            self._conn.execute("DELETE FROM metric_samples WHERE session_id=?", (session_id,))
            self._conn.execute("DELETE FROM metric_stream_events WHERE session_id=?", (session_id,))
            self._conn.execute("DELETE FROM log_events WHERE session_id=?", (session_id,))
            self._conn.execute("DELETE FROM alert_events WHERE session_id=?", (session_id,))
            self._conn.execute("DELETE FROM artifacts WHERE session_id=?", (session_id,))
            cursor = self._conn.execute("DELETE FROM sessions WHERE id=?", (session_id,))
            self._conn.commit()
        return cursor.rowcount > 0

    def list_sessions(self, limit: int | None = 100) -> list[dict[str, Any]]:
        query = f"""
            {self._session_query()}
            ORDER BY COALESCE(s.started_at, s.ended_at, s.id) DESC
        """
        params: tuple[Any, ...] = ()
        if limit is not None:
            query += "\nLIMIT ?"
            params = (limit,)
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        sessions = []
        for row in rows:
            data = self._session_row_to_dict(row)
            sessions.append(data)
        return sessions

    def list_metrics(self, session_id: str, limit: int | None = None, offset: int | None = None) -> list[dict[str, Any]]:
        self.flush()
        query = """
            SELECT session_id, ts, metric_name, scope, value, unit, payload_json
            FROM metric_samples
            WHERE session_id=?
            ORDER BY id ASC
        """
        params: list[Any] = [session_id]
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        elif offset is not None:
            # SQLite requires LIMIT before OFFSET; use -1 for "no limit"
            query += " LIMIT -1"
        if offset is not None:
            query += " OFFSET ?"
            params.append(offset)
        with self._lock:
            rows = self._conn.execute(query, tuple(params)).fetchall()
        return [
            {
                "session_id": row["session_id"],
                "ts": row["ts"],
                "metric_name": row["metric_name"],
                "scope": row["scope"],
                "value": row["value"],
                "unit": row["unit"],
                "payload": loads_json(row["payload_json"], {}),
            }
            for row in rows
        ]

    def count_metrics(self, session_id: str) -> int:
        """返回指定会话的指标样本总数。"""
        self.flush()
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM metric_samples WHERE session_id=?",
                (session_id,),
            ).fetchone()
        return row["cnt"] if row else 0

    def list_logs(self, session_id: str, limit: int = 500) -> list[dict[str, Any]]:
        self.flush()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT session_id, ts, source, level, message, payload_json
                FROM (
                    SELECT session_id, ts, source, level, message, payload_json, id
                    FROM log_events
                    WHERE session_id=?
                    ORDER BY id DESC
                    LIMIT ?
                ) sub
                ORDER BY sub.id ASC
                """,
                (session_id, limit),
            ).fetchall()
            if rows:
                return [
                    {
                        "session_id": row["session_id"],
                        "ts": row["ts"],
                        "source": row["source"],
                        "level": row["level"],
                        "message": row["message"],
                        "payload": loads_json(row["payload_json"], {}),
                    }
                    for row in rows
                ]
            snapshot = self._conn.execute(
                "SELECT logs_snapshot_json FROM sessions WHERE id=?",
                (session_id,),
            ).fetchone()
            return loads_json(snapshot["logs_snapshot_json"], []) if snapshot else []

    def list_metric_stream_events(self, session_id: str) -> list[dict[str, Any]]:
        self.flush()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, session_id, ts, stream_name, event_type, payload_json
                FROM metric_stream_events
                WHERE session_id=?
                ORDER BY id ASC
                """,
                (session_id,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "session_id": row["session_id"],
                "ts": row["ts"],
                "stream_name": row["stream_name"],
                "event_type": row["event_type"],
                "payload": loads_json(row["payload_json"], {}),
            }
            for row in rows
        ]

    def metric_chart_snapshot(self, session_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT metric_gaps_snapshot_json, metric_states_snapshot_json
                FROM sessions
                WHERE id=?
                """,
                (session_id,),
            ).fetchone()
        if not row:
            return {}, {}
        return (
            loads_json(row["metric_gaps_snapshot_json"], {}),
            loads_json(row["metric_states_snapshot_json"], {}),
        )

    def list_alerts(self, session_id: str) -> list[dict[str, Any]]:
        self.flush()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT session_id, ts, level, metric_name, message, payload_json
                FROM alert_events
                WHERE session_id=?
                ORDER BY id ASC
                """,
                (session_id,),
            ).fetchall()
            if rows:
                return [
                    {
                        "session_id": row["session_id"],
                        "ts": row["ts"],
                        "level": row["level"],
                        "metric_name": row["metric_name"],
                        "message": row["message"],
                        "payload": loads_json(row["payload_json"], {}),
                    }
                    for row in rows
                ]
            snapshot = self._conn.execute(
                "SELECT alerts_snapshot_json FROM sessions WHERE id=?",
                (session_id,),
            ).fetchone()
            return loads_json(snapshot["alerts_snapshot_json"], []) if snapshot else []

    def list_artifacts(self, session_id: str) -> list[dict[str, Any]]:
        self.flush()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, session_id, ts, kind, path, metadata_json
                FROM artifacts
                WHERE session_id=?
                ORDER BY id ASC
                """,
                (session_id,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "session_id": row["session_id"],
                "ts": row["ts"],
                "kind": row["kind"],
                "path": row["path"],
                "metadata": loads_json(row["metadata_json"], {}),
            }
            for row in rows
        ]

    def metric_summary(self, session_id: str) -> dict[str, dict[str, float | int | None]]:
        self.flush()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT metric_name, COUNT(*) AS count, MIN(value) AS min_value, MAX(value) AS max_value, AVG(value) AS avg_value
                FROM metric_samples
                WHERE session_id=? AND value IS NOT NULL
                GROUP BY metric_name
                ORDER BY metric_name ASC
                """,
                (session_id,),
            ).fetchall()
            if rows:
                return {
                    row["metric_name"]: {
                        "count": int(row["count"]),
                        "min": row["min_value"],
                        "max": row["max_value"],
                        "avg": row["avg_value"],
                    }
                    for row in rows
                }
            snapshot = self._conn.execute(
                "SELECT summary_json FROM sessions WHERE id=?",
                (session_id,),
            ).fetchone()
        return loads_json(snapshot["summary_json"], {}) if snapshot else {}

    def metric_series(self, session_id: str, limit_per_metric: int | None = None, *, slim: bool = False) -> dict[str, list[dict[str, Any]]]:
        self.flush()
        if slim:
            columns = "ts, metric_name, value"
        else:
            columns = "session_id, ts, metric_name, scope, value, unit, payload_json"
        with self._lock:
            if limit_per_metric is None:
                rows = self._conn.execute(
                    f"""
                    SELECT {columns}
                    FROM metric_samples
                    WHERE session_id=?
                    ORDER BY metric_name, id ASC
                    """,
                    (session_id,),
                ).fetchall()
            else:
                # A limit is an explicit tail preview. Cumulative app energy keeps
                # its full source series for callers that still request previews.
                rows = self._conn.execute(
                    f"""
                    SELECT {columns}
                    FROM (
                        SELECT *,
                               ROW_NUMBER() OVER (
                                   PARTITION BY metric_name ORDER BY id DESC
                               ) AS rn
                        FROM metric_samples
                        WHERE session_id=?
                    ) sub
                    WHERE metric_name = 'app_energy_impact' OR rn <= ?
                    ORDER BY metric_name, rn DESC
                    """,
                    (session_id, limit_per_metric),
                ).fetchall()
        if not rows:
            with self._lock:
                snapshot = self._conn.execute(
                    "SELECT metrics_snapshot_json FROM sessions WHERE id=?",
                    (session_id,),
                ).fetchone()
            return loads_json(snapshot["metrics_snapshot_json"], {}) if snapshot else {}

        grouped: dict[str, list[dict[str, Any]]] = {}
        if slim:
            for row in rows:
                grouped.setdefault(row["metric_name"], []).append(
                    {
                        "ts": row["ts"],
                        "value": row["value"],
                    }
                )
        else:
            for row in rows:
                grouped.setdefault(row["metric_name"], []).append(
                    {
                        "session_id": row["session_id"],
                        "ts": row["ts"],
                        "metric_name": row["metric_name"],
                        "scope": row["scope"],
                        "value": row["value"],
                        "unit": row["unit"],
                        "payload": loads_json(row["payload_json"], {}),
                    }
                )
        return grouped

    _SNAPSHOT_COLUMNS = (
        "summary_json",
        "metrics_snapshot_json",
        "metric_gaps_snapshot_json",
        "metric_states_snapshot_json",
        "logs_snapshot_json",
        "alerts_snapshot_json",
    )

    def has_session_snapshot(self, session_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT summary_json, metrics_snapshot_json, metric_gaps_snapshot_json, metric_states_snapshot_json, logs_snapshot_json, alerts_snapshot_json
                FROM sessions
                WHERE id=?
                """,
                (session_id,),
            ).fetchone()
        if not row:
            return False
        return any(bool(row[col]) for col in self._SNAPSHOT_COLUMNS)

    def get_session_report_path(self, session_id: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT report_html_path FROM sessions WHERE id=?",
                (session_id,),
            ).fetchone()
        if not row:
            return None
        return str(row["report_html_path"]).strip() or None
