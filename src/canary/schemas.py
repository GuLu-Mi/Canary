from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


MetricName = Literal["cpu", "memory", "battery", "network", "fps", "energy"]


class DeviceInfo(BaseModel):
    udid: str
    name: str
    product_type: str | None = None
    product_version: str | None = None
    build_version: str | None = None
    connection_type: str | None = None
    device_class: str | None = None
    cpu_core_count: int | None = None
    last_seen_at: datetime | None = None
    raw: dict[str, Any] = Field(default_factory=dict)

    @property
    def ios_major(self) -> int | None:
        if not self.product_version:
            return None
        first = self.product_version.split(".", 1)[0]
        try:
            return int(first)
        except ValueError:
            return None


class AppInfo(BaseModel):
    bundle_id: str
    name: str
    app_type: str | None = None
    version: str | None = None
    short_version: str | None = None
    executable_name: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class SessionCreateRequest(BaseModel):
    device_udid: str
    bundle_id: str | None = None
    session_name: str | None = None
    metrics: list[MetricName] = Field(default_factory=lambda: ["cpu", "memory", "battery"])
    duration_sec: int | None = Field(default=None, ge=0)
    thresholds: dict[str, float] = Field(default_factory=dict)

    @field_validator("thresholds")
    @classmethod
    def validate_thresholds(cls, value: dict[str, float]) -> dict[str, float]:
        if any(threshold < 0 for threshold in value.values()):
            raise ValueError("thresholds 中不能出现负数")
        cpu_threshold = value.get("cpu_usage")
        if cpu_threshold is not None and cpu_threshold > 100:
            raise ValueError("CPU 告警阈值不能大于 100")
        return value


class SessionSummary(BaseModel):
    id: str
    session_name: str
    device_udid: str
    bundle_id: str | None
    pid: int | None
    status: str
    metrics: list[str]
    thresholds: dict[str, float]
    duration_sec: int | None
    started_at: str | None
    ended_at: str | None
    error_message: str | None = None
    node_id: str | None = None
    node_name: str | None = None
    source_type: str | None = None
    report_html_path: str | None = None
    sample_count: int = 0


class MetricSample(BaseModel):
    session_id: str
    ts: str
    metric_name: str
    scope: str
    value: float | None = None
    unit: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class LogEvent(BaseModel):
    session_id: str
    ts: str
    source: str
    level: str
    message: str
    payload: dict[str, Any] = Field(default_factory=dict)


class AlertEvent(BaseModel):
    session_id: str
    ts: str
    level: str
    metric_name: str
    message: str
    payload: dict[str, Any] = Field(default_factory=dict)


class ArtifactRecord(BaseModel):
    id: int | None = None
    session_id: str
    ts: str
    kind: str
    path: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class DashboardState(BaseModel):
    app_name: str
    role: str
    node_id: str
    node_name: str
    adapter_mode: str
    tunneld_running: bool
    collection_enabled: bool
    show_nodes: bool
    default_metrics: list[str]
    session_heartbeat_interval_sec: int


class HealthResponse(BaseModel):
    ok: bool
    role: str
    node_id: str
    adapter_mode: str
    tunneld_running: bool
    collection_enabled: bool


class TunnelStartResponse(BaseModel):
    started: bool


class DeleteSessionResponse(BaseModel):
    id: str
    deleted: bool


class SessionIdResponse(BaseModel):
    id: str


class SessionHeartbeatResponse(BaseModel):
    id: str
    status: str
    live: bool


class CollectorOkResponse(BaseModel):
    ok: bool


class CollectorReportResponse(BaseModel):
    ok: bool
    session_id: str


class SessionDetailResponse(BaseModel):
    session: SessionSummary
    live: bool
    summary: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    metric_gaps: dict[str, list["MetricGap"]] = Field(default_factory=dict)
    metric_states: dict[str, "MetricCollectionState"] = Field(default_factory=dict)
    logs: list[dict[str, Any]] = Field(default_factory=list)
    alerts: list[dict[str, Any]] = Field(default_factory=list)


class MetricGap(BaseModel):
    start_ts: str
    end_ts: str | None = None
    stream_name: str
    reason: str
    message: str | None = None


class MetricCollectionState(BaseModel):
    state: str
    stream_name: str
    first_sample_ts: str | None = None
    last_sample_ts: str | None = None
    last_event_ts: str | None = None
    message: str | None = None


class CompareSessionResponse(BaseModel):
    left: SessionSummary | None = None
    right: SessionSummary | None = None
    diff: dict[str, dict[str, float | None]] = Field(default_factory=dict)


class CollectorNodeHeartbeat(BaseModel):
    node_id: str
    node_name: str
    host_name: str | None = None
    role: str
    adapter_mode: str
    device_count: int = 0
    running_session_count: int = 0
    status: str = "online"
    last_seen_at: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class SessionSnapshot(BaseModel):
    summary: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    metric_gaps: dict[str, list[MetricGap]] = Field(default_factory=dict)
    metric_states: dict[str, MetricCollectionState] = Field(default_factory=dict)
    logs: list[dict[str, Any]] = Field(default_factory=list)
    alerts: list[dict[str, Any]] = Field(default_factory=list)


class SharedSessionUploadRequest(BaseModel):
    node: CollectorNodeHeartbeat
    session: SessionSummary
    detail: SessionSnapshot
    report_html: str
