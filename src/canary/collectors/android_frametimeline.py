"""Bounded decoder for Perfetto v49 FrameTimeline DisplayFrame completions.

Wire definitions: https://github.com/google/perfetto/tree/v49.0/protos/perfetto
Only absolute nanosecond BOOTTIME is supported. Read completion is transport
progress, not a producer watermark: SurfaceFlinger may report present fences
when composition resumes. Late frames revise their original device-time window.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Iterator

SECOND = 1_000_000_000


class FrameTimelineError(ValueError):
    """The trace cannot safely provide screen presentation rates."""

    def __init__(self, message, **metadata):
        super().__init__(message)
        self.metadata = metadata


@dataclass(frozen=True)
class FrameWindow:
    end_boottime_ns: int
    window_ns: int
    value: float
    revision: int = 0


def _varint(data: bytes | bytearray, offset: int) -> tuple[int, int] | None:
    value = 0
    for index in range(10):
        if offset + index >= len(data):
            return None
        byte = data[offset + index]
        if index == 9 and byte > 1:
            raise FrameTimelineError("FrameTimeline protobuf varint 超出 64 位")
        value |= (byte & 127) << (7 * index)
        if byte < 128:
            return value, offset + index + 1
    raise FrameTimelineError("FrameTimeline protobuf varint 无效")


def _fields(data: bytes) -> Iterator[tuple[int, int | bytes]]:
    offset = 0
    while offset < len(data):
        key = _varint(data, offset)
        if key is None:
            raise FrameTimelineError("FrameTimeline protobuf 字段截断")
        tag, offset = key
        field, wire = tag >> 3, tag & 7
        if not 0 < field < 1 << 29:
            raise FrameTimelineError("FrameTimeline protobuf 字段编号无效")
        if wire == 0:
            result = _varint(data, offset)
            if result is None:
                raise FrameTimelineError("FrameTimeline protobuf 数值截断")
            value, offset = result
        elif wire in (1, 2, 5):
            if wire == 2:
                result = _varint(data, offset)
                if result is None:
                    raise FrameTimelineError("FrameTimeline protobuf 长度截断")
                length, offset = result
            else:
                length = 8 if wire == 1 else 4
            if length > len(data) - offset:
                raise FrameTimelineError("FrameTimeline protobuf 内容截断")
            value = data[offset : offset + length]
            offset += length
        else:
            raise FrameTimelineError("FrameTimeline protobuf wire type 不支持")
        yield field, value


def _int(value: int | bytes | None, name: str) -> int:
    if not isinstance(value, int):
        raise FrameTimelineError(f"FrameTimeline 缺失或无效的 {name}")
    return value


def _bytes(value: int | bytes, name: str) -> bytes:
    if not isinstance(value, bytes):
        raise FrameTimelineError(f"FrameTimeline 无效的 {name}")
    return value


class FrameTimelineDecoder:
    def __init__(self, *, max_packet_bytes: int = 1_048_576, max_pending: int = 16_384):
        if max_packet_bytes <= 0 or max_pending <= 0:
            raise ValueError("FrameTimeline limits must be positive")
        self._max_packet_bytes = max_packet_bytes
        self._max_pending = max_pending
        self._buffer = bytearray()
        self._failed: FrameTimelineError | None = None
        self._finished = False
        self._sequences: set[int] = set()
        self._global_discard_baseline: dict[int, int] | None = None
        self._origin: int | None = None
        self._ack_ts: int | None = None
        self._tracing_started: int | None = None
        self._first_display_start: int | None = None
        self._first_display_end: int | None = None
        self._closed: int | None = None
        self._progress: int | None = None
        self._disabled: int | None = None
        self._final_read = False
        self._latest_completion: int | None = None
        self._starts: dict[tuple[int, int], tuple[int, int, int, int]] = {}
        self._ends: dict[tuple[int, int], int] = {}
        self._completed: OrderedDict[tuple[int, int], tuple[tuple[int, int, int, int], int]] = OrderedDict()
        self._tokens: OrderedDict[int, int] = OrderedDict()
        self._before_start: list[int] = []
        self._counts: dict[int, int] = {}
        # One small entry per nonzero published second, never raw frame history.
        # Zero windows need no entry. Keep counts for this session so an idle
        # screen resuming after any interval can correct its last presented frame.
        self._published: dict[int, tuple[int, int]] = {}
        self._revisions: list[FrameWindow] = []

    def _check_open(self) -> None:
        if self._failed is not None:
            raise self._failed
        if self._finished:
            raise FrameTimelineError("FrameTimeline 解码已结束")

    def feed(self, data: bytes) -> list[FrameWindow]:
        self._check_open()
        windows: list[FrameWindow] = []
        try:
            # A caller may pass a whole trace. Only one bounded packet is buffered.
            for offset in range(0, len(data), self._max_packet_bytes):
                self._buffer.extend(data[offset : offset + self._max_packet_bytes])
                windows.extend(self._consume())
            return windows
        except FrameTimelineError as error:
            self._failed = error
            raise

    def _consume(self) -> list[FrameWindow]:
        offset = 0
        windows: list[FrameWindow] = []
        while offset < len(self._buffer):
            key = _varint(self._buffer, offset)
            if key is None:
                break
            tag, cursor = key
            if tag != 10:  # Trace.packet is repeated field 1, wire type 2.
                raise FrameTimelineError("FrameTimeline Trace packet 字段无效")
            size = _varint(self._buffer, cursor)
            if size is None:
                break
            length, cursor = size
            if length > self._max_packet_bytes:
                raise FrameTimelineError("FrameTimeline packet 长度超过安全限制")
            if length > len(self._buffer) - cursor:
                break
            windows.extend(self._packet(bytes(self._buffer[cursor : cursor + length])))
            offset = cursor + length
        if offset:
            del self._buffer[:offset]
        return windows

    def _packet(self, data: bytes) -> list[FrameWindow]:
        fields = dict(_fields(data))
        sequence = _int(fields.get(10, 0), "packet sequence")
        if fields.get(42, 0) and sequence in self._sequences:
            raise FrameTimelineError("FrameTimeline 同一序列发生丢包，停止帧率采集")
        self._sequences.add(sequence)
        if len(self._sequences) > self._max_pending:
            raise FrameTimelineError("FrameTimeline sequence 积压超过安全限制")
        if _int(fields.get(58, 6), "timestamp clock") != 6:
            raise FrameTimelineError("FrameTimeline 仅支持纳秒 BOOTTIME 时钟")
        if 59 in fields:
            raise FrameTimelineError("FrameTimeline 不支持覆盖 BOOTTIME 的 packet defaults")
        if 50 in fields:
            raise FrameTimelineError("FrameTimeline 不支持压缩 packet")
        if 6 in fields:
            self._clock(_bytes(fields[6], "clock snapshot"))
        if 35 in fields:
            self._stats(_bytes(fields[35], "trace stats"))
        if 76 in fields:
            ts = _int(fields.get(8), "frame timestamp")
            self._frame(_bytes(fields[76], "frame event"), sequence, ts)
        windows = self._service(_bytes(fields[69], "service event"), _int(fields.get(8), "service timestamp")) if 69 in fields else []
        revisions, self._revisions = self._revisions, []
        return revisions + windows

    @staticmethod
    def _clock(data: bytes) -> None:
        for field, value in _fields(data):
            if field == 2 and value != 6:
                raise FrameTimelineError("FrameTimeline 主时钟不是 BOOTTIME")
            if field == 1:
                clock = dict(_fields(_bytes(value, "clock")))
                if clock.get(1) == 6 and (clock.get(3, 0) != 0 or clock.get(4, 1) != 1):
                    raise FrameTimelineError("FrameTimeline BOOTTIME 必须为绝对纳秒时钟")

    def _stats(self, data: bytes) -> None:
        totals = dict(_fields(data))
        global_discards = {field: _int(totals.get(field, 0), "global trace stats") for field in (8, 9)}
        # GetTraceStats reads these two counters from TracingServiceImpl itself;
        # they include earlier sessions. Buffer loss and fields 10/14 are local.
        if self._global_discard_baseline is None:
            self._global_discard_baseline = global_discards
        elif any(value > self._global_discard_baseline[field] for field, value in global_discards.items()):
            raise FrameTimelineError(
                "FrameTimeline 全局丢弃计数增长，无法确认本次采集数据完整性",
                global_discard_before=self._global_discard_baseline,
                global_discard_after=global_discards,
            )
        for field, value in _fields(data):
            if field in (10, 14) and _int(value, "trace stats"):
                raise FrameTimelineError(f"FrameTimeline trace stats 字段 {field} 报告数据丢失或刷新失败")
            if field == 15 and value == 2:
                raise FrameTimelineError("FrameTimeline 最终刷新失败")
            if field == 1:
                for stat, count in _fields(_bytes(value, "buffer stats")):
                    # readaheads_failed (8) can reflect an in-progress producer write.
                    if stat in (3, 6, 9, 13, 18, 19) and _int(count, "buffer stats"):
                        raise FrameTimelineError(f"FrameTimeline buffer stats 字段 {stat} 报告数据丢失或失败")

    def _service(self, data: bytes, ts: int) -> list[FrameWindow]:
        for field, value in _fields(data):
            if field == 6 and value:
                raise FrameTimelineError("FrameTimeline 采集被 bugreport 接管")
            if field == 8:
                raise FrameTimelineError("FrameTimeline 数据源刷新超时，无法确认完整数据")
            if field == 1 and value:
                if self._ack_ts is not None and self._ack_ts != ts:
                    raise FrameTimelineError("FrameTimeline 收到冲突的源启动 ACK")
                self._ack_ts = ts
                # A late ACK cannot rebase a window already anchored by a real frame.
                if self._origin is None:
                    self._establish_origin(ts)
            elif field == 2 and value:
                if self._tracing_started is not None and self._tracing_started != ts:
                    raise FrameTimelineError("FrameTimeline tracing_started 时间冲突")
                self._tracing_started = ts
                self._establish_frame_origin()
            elif field == 5 and value:
                if self._origin is not None and ts < self._origin:
                    raise FrameTimelineError("FrameTimeline 停止时间早于启动时间")
                if self._latest_completion is not None and self._latest_completion > ts:
                    raise FrameTimelineError("FrameTimeline 屏幕帧结束时间晚于确认停止时间")
                if self._disabled is not None and self._disabled != ts:
                    raise FrameTimelineError("FrameTimeline 确认停止时间冲突")
                if self._disabled is None:
                    self._disabled = ts
                    self._final_read = False
            elif field == 4 and value:
                if self._progress is not None and ts < self._progress:
                    raise FrameTimelineError("FrameTimeline 读取进度时间倒退")
                self._progress = ts
                if self._disabled is not None and ts >= self._disabled:
                    self._final_read = True
        if self._origin is None or self._progress is None:
            return []
        return self._emit(min(self._progress - 2 * SECOND, self._disabled or self._progress))

    def _frame(self, data: bytes, sequence: int, ts: int) -> None:
        for kind, value in _fields(data):
            if kind not in (1, 2, 3, 4, 5):
                continue
            frame = dict(_fields(_bytes(value, "frame payload")))
            key = (sequence, _int(frame.get(1), "frame cookie"))
            completed = self._completed.get(key)
            if kind == 5:
                if completed is not None:
                    if completed[1] != ts:
                        raise FrameTimelineError("FrameTimeline 重复 frame end 时间冲突")
                    continue
                if key in self._ends and self._ends[key] != ts:
                    raise FrameTimelineError("FrameTimeline frame end 时间冲突")
                self._ends[key] = ts
            else:
                token = _int(frame.get(2), "display token") if kind == 2 else 0
                present = _int(frame.get(4, 0), "present type") if kind == 2 else 0
                if kind == 2 and present not in (1, 2, 3, 4):
                    raise FrameTimelineError(f"FrameTimeline 无法确认屏幕帧是否实际呈现，present_type={present}")
                start = (kind, token, present, ts)
                if completed is not None:
                    if completed[0] != start:
                        raise FrameTimelineError("FrameTimeline 重复 frame start 内容冲突")
                    continue
                if key in self._starts and self._starts[key] != start:
                    raise FrameTimelineError("FrameTimeline frame cookie 内容冲突")
                self._starts[key] = start
            if key in self._starts and key in self._ends:
                start = self._starts.pop(key)
                end_ts = self._ends.pop(key)
                if start[0] == 2 and end_ts < start[3]:
                    raise FrameTimelineError("FrameTimeline frame 结束早于开始")
                self._completed[key] = (start, end_ts)
                if len(self._completed) > self._max_pending:
                    self._completed.popitem(last=False)
                if start[0] == 2 and start[2] in (1, 2, 3) and start[1] not in self._tokens:
                    self._tokens[start[1]] = end_ts
                    if len(self._tokens) > self._max_pending:
                        oldest_end = next(iter(self._tokens.values()))
                        if self._closed is None or oldest_end >= self._closed:
                            raise FrameTimelineError("FrameTimeline 未结算 token 积压超过安全限制")
                        self._tokens.popitem(last=False)
                    if self._first_display_start is None:
                        self._first_display_start = start[3]
                        self._first_display_end = end_ts
                    self._establish_frame_origin()
                    self._add_completion(end_ts)
            if len(self._starts) + len(self._ends) > self._max_pending:
                raise FrameTimelineError("FrameTimeline 未配对 frame 积压超过安全限制")

    def _establish_origin(self, ts: int) -> None:
        if self._disabled is not None and ts > self._disabled:
            raise FrameTimelineError("FrameTimeline 启动时间晚于确认停止时间")
        self._origin = self._closed = ts
        buffered, self._before_start = self._before_start, []
        for end_ts in buffered:
            self._add_completion(end_ts)

    def _establish_frame_origin(self) -> None:
        # A detached consumer may legitimately never receive the all-started ACK.
        # A paired, actually presented DisplayFrame proves this source is running.
        if self._origin is None and self._tracing_started is not None and self._first_display_start is not None:
            if self._first_display_end is not None and self._first_display_end < self._tracing_started:
                self._first_display_start = self._first_display_end = None
                return
            self._establish_origin(max(self._tracing_started, self._first_display_start))

    def _add_completion(self, ts: int) -> None:
        if self._disabled is not None and ts > self._disabled:
            raise FrameTimelineError("FrameTimeline 屏幕帧结束时间晚于确认停止时间")
        self._latest_completion = max(self._latest_completion or 0, ts)
        if self._origin is None:
            self._before_start.append(ts)
            if len(self._before_start) > self._max_pending:
                raise FrameTimelineError("FrameTimeline 等待启动证明的帧积压超过安全限制")
            return
        if ts < self._origin:
            return
        index = (ts - self._origin) // SECOND
        if self._closed is not None and ts < self._closed:
            count, revision = self._published.get(index, (0, 0))
            self._published[index] = (count + 1, revision + 1)
            self._revisions.append(FrameWindow(self._origin + (index + 1) * SECOND, SECOND, float(count + 1), revision + 1))
            return
        self._counts[index] = self._counts.get(index, 0) + 1
        if len(self._counts) > self._max_pending:
            raise FrameTimelineError("FrameTimeline 帧窗口积压超过安全限制")

    def _emit(self, through: int, *, partial: bool = False) -> list[FrameWindow]:
        if self._origin is None or self._closed is None or through <= self._closed:
            return []
        if through - self._closed > 3600 * SECOND:
            raise FrameTimelineError("FrameTimeline 读取进度跨度超过安全窗口限制")
        windows = []
        while self._closed + SECOND <= through or partial and self._closed < through:
            end = min(self._closed + SECOND, through)
            # A read may split the producer's separate start/end Trace calls.
            # Keep pending pairs until the end arrives and revise this window;
            # only a final source stop can establish that an end is missing.
            index = (self._closed - self._origin) // SECOND
            count = self._counts.pop(index, 0)
            if count:
                self._published[index] = (count, 0)
            duration = end - self._closed
            windows.append(FrameWindow(end, duration, count * SECOND / duration))
            self._closed = end
        return windows

    def finish(self) -> list[FrameWindow]:
        self._check_open()
        try:
            if self._buffer:
                raise FrameTimelineError("FrameTimeline Trace 尾部截断，数据不完整")
            if self._origin is None:
                raise FrameTimelineError("FrameTimeline 缺少数据源启动 ACK 或实际屏幕帧启动证明")
            if self._disabled is None:
                raise FrameTimelineError("FrameTimeline 未确认 tracing_disabled 停止事件")
            if not self._final_read:
                raise FrameTimelineError("FrameTimeline 停止后未完成最终缓冲区读取")
            if any(start[0] == 2 and start[2] in (1, 2, 3) for start in self._starts.values()):
                raise FrameTimelineError("FrameTimeline 实际屏幕帧缺失结束事件")
            windows = self._emit(self._disabled, partial=True)
            self._finished = True
            return windows
        except FrameTimelineError as error:
            self._failed = error
            raise
