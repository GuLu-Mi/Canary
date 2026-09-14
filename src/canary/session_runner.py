from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from dataclasses import dataclass, field

from .collectors.base import Collector
from .collectors.clock import CollectionClock
from .db import Database
from .event_bus import EventBus
from .metric_catalog import CPU_METRIC_IDS, is_valid_cpu_window
from .reporting import ReportRenderer
from .schemas import CapturePlan, CaptureRequest, CollectionSample, CollectionStateEvent
from .settings import Settings
from .utils import utc_now_iso

logger = logging.getLogger(__name__)


@dataclass
class SessionRunner:
    """One platform-neutral owner of capture, storage, heartbeat and reporting."""

    session_id: str
    request: CaptureRequest
    plan: CapturePlan
    settings: Settings
    db: Database
    collector: Collector
    event_bus: EventBus
    reports: ReportRenderer
    task: asyncio.Task | None = None
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    finished_event: asyncio.Event = field(default_factory=asyncio.Event)
    _last_client_activity_at: float = field(default_factory=time.monotonic)
    _last_alert_at: dict[str, float] = field(default_factory=dict)

    def _status(self, status, **payload):
        self.event_bus.publish(
            self.session_id,
            {"type": "session.event", "session_id": self.session_id, "ts": utc_now_iso(), "status": status, "payload": payload},
        )

    async def run(self) -> None:
        clock = CollectionClock()
        self.collector.clock = clock
        started, _, _ = clock.stamp(clock.start_monotonic_ns)
        self.db.update_session_status(self.session_id, status="starting", started_at=started)
        self._status("starting")
        consumer = asyncio.create_task(self._consume())
        guard = asyncio.create_task(self._guard())
        stopper = asyncio.create_task(self.stop_event.wait())
        failure = None
        try:
            self.db.update_session_status(self.session_id, status="running")
            self._status("running", pid=self.plan.target.pid)
            done, _ = await asyncio.wait([consumer, stopper, guard], return_when=asyncio.FIRST_COMPLETED)
            if consumer in done:
                await consumer
                if not self.stop_event.is_set():
                    raise RuntimeError("采集器意外结束，已保存现有数据")
            if guard in done:
                await guard
        except asyncio.CancelledError:
            failure = "采集任务被取消"
        except Exception as exc:
            failure = str(exc)
        finally:
            self.stop_event.set()
            guard.cancel()
            stopper.cancel()
            await asyncio.gather(guard, stopper, return_exceptions=True)
            try:
                await asyncio.wait_for(self.collector.stop(), timeout=5)
                await asyncio.wait_for(consumer, timeout=5)
            except Exception as exc:
                failure = failure or str(exc) or "采集器停止超时"
            except asyncio.CancelledError:
                pass
            finally:
                if not consumer.done():
                    consumer.cancel()
                await asyncio.gather(consumer, return_exceptions=True)
            ended, elapsed, _ = clock.stamp()
            self.db.add_collection_event(
                self.session_id,
                CollectionStateEvent(
                    metric_ids=[d.metric_id for d in self.plan.definitions], ts=ended, elapsed_sec=elapsed, state="stopped", reason=failure
                ),
            )
            self.db.update_session_status(self.session_id, status="error" if failure else "finished", ended_at=ended, error_message=failure)
            if failure:
                self.db.add_log(self.session_id, "platform", "ERROR", failure)
            self.db.flush()
            report_path = self.settings.reports_dir / f"{self.session_id}.html"
            try:
                self.reports.render_session_report(self.db, self.session_id, report_path)
                self.db.mark_session_report_ready(self.session_id, str(report_path), sample_count=self.db.count_metrics(self.session_id))
            except Exception as exc:
                logger.exception("Report rendering failed")
                self.db.add_log(self.session_id, "platform", "WARNING", f"报告生成失败：{exc}")
                self.db.flush()
            self._status("error" if failure else "finished", message=failure)
            self.finished_event.set()

    async def _consume(self):
        definitions = {d.metric_id: d for d in self.plan.definitions}
        active: set[str] = set()
        async for event in self.collector.events():
            ids = [event.metric_id] if isinstance(event, CollectionSample) else event.metric_ids
            if set(ids) - definitions.keys():
                raise ValueError("采集器产生了本会话未选择的指标")
            self.db.add_collection_event(self.session_id, event)
            if isinstance(event, CollectionSample):
                if event.metric_id not in active:
                    recovered = CollectionStateEvent(
                        metric_ids=[event.metric_id],
                        ts=event.ts,
                        elapsed_sec=event.elapsed_sec,
                        state="collecting",
                        source_epoch=event.source_epoch,
                    )
                    self.db.add_collection_event(self.session_id, recovered)
                    self.event_bus.publish(
                        self.session_id, {"type": "metric.state", "session_id": self.session_id, **recovered.model_dump()}
                    )
                active.add(event.metric_id)
                definition = definitions[event.metric_id]
                message = {
                    "type": "metric.sample",
                    "session_id": self.session_id,
                    "metric_name": event.metric_id,
                    "unit": definition.unit,
                    "payload": event.metadata,
                    **event.model_dump(exclude={"metadata"}),
                }
                self.event_bus.publish(self.session_id, message)
                if not event.metadata.get("window_revision"):
                    self._check_alert(event)
            else:
                if event.state != "collecting":
                    active.difference_update(event.metric_ids)
                core_count = event.metadata.get("cpu_core_count")
                if "cpu_usage" in event.metric_ids and type(core_count) is int and core_count > 0:
                    self.db.update_device_cpu_core_count(self.plan.device.device_id, core_count)
                    self.plan.device.cpu_core_count = core_count
                if "pid" in event.metadata:
                    self.db.update_session_pid(self.session_id, event.metadata["pid"])
                if event.reason:
                    self.db.add_log(
                        self.session_id,
                        "platform",
                        "WARNING" if event.state in {"gap", "unsupported", "waiting_target"} else "INFO",
                        event.reason,
                    )
                self.event_bus.publish(self.session_id, {"type": "metric.state", "session_id": self.session_id, **event.model_dump()})

    def _check_alert(self, sample):
        if sample.metric_id in CPU_METRIC_IDS and not is_valid_cpu_window(sample.value, sample.window_sec, sample.quality):
            return
        threshold = self.request.thresholds.get(sample.metric_id)
        if threshold is None or sample.value <= threshold:
            return
        now = time.monotonic()
        if now - self._last_alert_at.get(sample.metric_id, -10) < 10:
            return
        self._last_alert_at[sample.metric_id] = now
        message = f"{sample.metric_id} exceeded threshold {threshold}: {sample.value}"
        self.db.add_alert(self.session_id, "warning", sample.metric_id, message, sample.metadata)
        self.event_bus.publish(
            self.session_id,
            {
                "type": "alert.event",
                "session_id": self.session_id,
                "ts": sample.ts,
                "metric_name": sample.metric_id,
                "message": message,
                "level": "warning",
                "payload": sample.metadata,
            },
        )

    async def _guard(self):
        start = time.monotonic()
        while not self.stop_event.is_set():
            if self.request.duration_sec and time.monotonic() - start >= self.request.duration_sec:
                self.request_stop()
                return
            if self.event_bus.subscriber_count(self.session_id):
                self.mark_client_activity()
            elif time.monotonic() - self._last_client_activity_at > max(1, self.settings.session_client_timeout_sec):
                self.db.add_log(self.session_id, "platform", "WARNING", "客户端连接已断开且心跳超时，已自动停止采集")
                self.request_stop()
                return
            await asyncio.sleep(0.2)

    def mark_client_activity(self):
        self._last_client_activity_at = time.monotonic()

    def request_stop(self):
        if not self.stop_event.is_set() and not self.finished_event.is_set():
            self.db.update_session_status(self.session_id, status="stopping")
            self._status("stopping")
            self.stop_event.set()

    async def wait_stopped(self, timeout=2.0):
        try:
            await asyncio.wait_for(self.finished_event.wait(), timeout)
            return True
        except asyncio.TimeoutError:
            return False

    async def stop_live_streams(self):
        self.request_stop()
        await self.wait_stopped(10)
