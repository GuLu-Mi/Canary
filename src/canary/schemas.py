from __future__ import annotations

import math
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Platform = Literal["ios", "android"]
MetricGroup = Literal["cpu", "memory", "fps", "network", "energy"]
CapabilityState = Literal["available", "needs_action", "experimental", "unsupported"]


class DeviceInfo(BaseModel):
    device_id: str
    platform: Platform = "ios"
    name: str
    os_version: str | None = None
    api_level: int | None = None
    model: str | None = None
    build_version: str | None = None
    connection_type: str | None = None
    state: Literal["ready", "unauthorized", "offline"] = "ready"
    device_class: str | None = None
    cpu_core_count: int | None = None
    last_seen_at: datetime | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class AppInfo(BaseModel):
    app_id: str
    name: str
    name_source: Literal["system", "apk", "override", "package_fallback"] = "system"
    version: str | None = None
    user_id: int | None = None
    uid: int | None = None
    app_type: str | None = None
    short_version: str | None = None
    executable_name: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class ProcessTarget(BaseModel):
    # Zero means the selected application has not started yet, never a /proc target.
    pid: int = Field(ge=0)
    starttime: int | None = None
    uid: int | None = None
    process_name: str
    is_main: bool = True


class MetricDefinition(BaseModel):
    metric_id: str
    group: MetricGroup
    label: str
    unit: str
    scope: Literal["main_process", "selected_process", "app_uid", "shared_uid", "device"]
    source: str
    semantics_version: int = 1
    normalization: str
    aggregation: Literal["gauge", "rate", "cumulative"]
    order: int


class CaptureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    device_id: str = Field(min_length=1)
    app_id: str = Field(min_length=1)
    user_id: int | None = Field(default=None, ge=0)
    app_name_override: str | None = Field(default=None, min_length=1, max_length=80)
    session_name: str | None = Field(default=None, max_length=160)
    groups: list[MetricGroup] = Field(min_length=1)
    experimental_metrics: list[str] = Field(default_factory=list)
    process_pid: int | None = Field(default=None, gt=0)
    duration_sec: int | None = Field(default=None, ge=0)
    thresholds: dict[str, float] = Field(default_factory=dict)

    @field_validator("thresholds")
    @classmethod
    def validate_thresholds(cls, value: dict[str, float]) -> dict[str, float]:
        for name, threshold in value.items():
            if not math.isfinite(threshold) or threshold < 0:
                raise ValueError("告警阈值必须为有限的非负数")
            if name in {"cpu_usage", "android_cpu_usage"} and threshold > 100:
                raise ValueError("CPU 告警阈值不能大于 100")
        return value


class CapturePlan(BaseModel):
    device: DeviceInfo
    app: AppInfo
    target: ProcessTarget
    definitions: list[MetricDefinition]
    intervals_ms: dict[str, int] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    unavailable_metrics: dict[str, str] = Field(default_factory=dict)


class CollectionSample(BaseModel):
    kind: Literal["sample"] = "sample"
    metric_id: str
    ts: str
    elapsed_sec: float = Field(ge=0, allow_inf_nan=False)
    window_sec: float = Field(ge=0, allow_inf_nan=False)
    value: float = Field(allow_inf_nan=False)
    quality: Literal["valid", "partial"] = "valid"
    source_epoch: int = Field(default=0, ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CollectionStateEvent(BaseModel):
    kind: Literal["state"] = "state"
    metric_ids: list[str]
    ts: str
    elapsed_sec: float = Field(ge=0, allow_inf_nan=False)
    state: Literal["starting", "collecting", "switching", "waiting_target", "gap", "unsupported", "stopped"]
    reason: str | None = None
    source_epoch: int = Field(default=0, ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)


CollectionEvent = Annotated[CollectionSample | CollectionStateEvent, Field(discriminator="kind")]


class MetricCapability(BaseModel):
    group: MetricGroup
    state: CapabilityState
    definitions: list[MetricDefinition] = Field(default_factory=list)
    reason_code: str | None = None
    message: str | None = None
    action: str | None = None


class CapabilityResponse(BaseModel):
    device_id: str
    app_id: str
    user_id: int | None = None
    capabilities: list[MetricCapability]
    processes: list[ProcessTarget] = Field(default_factory=list)
    checked_at: str
    app: AppInfo | None = None


class ProviderStatus(BaseModel):
    platform: Platform
    state: Literal["ready", "missing_dependency", "error"]
    message: str | None = None
    command: str | None = None
    tunnel_running: bool | None = None


class DiscoveryResult(BaseModel):
    devices: list[DeviceInfo]
    providers: list[ProviderStatus]


class AppListResponse(BaseModel):
    names_loading: bool = False
    apps: list[AppInfo]
    user_id: int | None = None


class AppMetadataResponse(BaseModel):
    app: AppInfo
    state: Literal["ready", "pending", "unavailable"]
    message: str | None = None


ForegroundAppStatus = Literal["detected", "not_found", "ambiguous", "needs_action", "unsupported", "error"]


class ForegroundAppResponse(BaseModel):
    device_id: str
    status: ForegroundAppStatus
    app: AppInfo | None = None
    reason_code: str | None = None
    message: str | None = None
    checked_at: str
    source: str | None = None


class CompareMetric(BaseModel):
    left_avg: float | None = None
    right_avg: float | None = None
    left_max: float | None = None
    right_max: float | None = None
    avg_delta: float | None = None
    max_delta: float | None = None
    comparable: bool
    reason: str | None = None


class SessionSummary(BaseModel):
    id: str
    session_name: str
    device_id: str
    device_name: str | None = None
    platform: Platform = "ios"
    os_version: str | None = None
    user_id: int | None = None
    target: dict[str, Any] = Field(default_factory=dict)
    app_id: str | None
    app_name: str | None = None
    pid: int | None
    status: str
    metrics: list[str]
    thresholds: dict[str, float]
    duration_sec: int | None
    started_at: str | None
    ended_at: str | None
    error_message: str | None = None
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
    adapter_mode: str
    tunneld_running: bool
    tunneld_command: str | None = None
    providers: list[ProviderStatus] = Field(default_factory=list)
    default_metrics: list[str]
    session_heartbeat_interval_sec: int


class HealthResponse(BaseModel):
    ok: bool
    adapter_mode: str
    tunneld_running: bool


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


class SessionDetailResponse(BaseModel):
    session: SessionSummary
    live: bool
    summary: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    metric_gaps: dict[str, list["MetricGap"]] = Field(default_factory=dict)
    metric_states: dict[str, "MetricCollectionState"] = Field(default_factory=dict)
    definitions: list[MetricDefinition] = Field(default_factory=list)
    memory_breakdown: dict[str, Any] | None = None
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
    diff: dict[str, CompareMetric] = Field(default_factory=dict)
