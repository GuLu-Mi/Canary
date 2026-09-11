from pathlib import Path
import random

import pytest

from canary.collectors.android_frametimeline import FrameTimelineDecoder, FrameTimelineError, FrameWindow

SECOND = 1_000_000_000
ORIGIN = 10 * SECOND


def varint(value):
    data = bytearray()
    while value >= 128:
        data.append((value & 127) | 128)
        value >>= 7
    data.append(value)
    return bytes(data)


def uint(field, value):
    return varint(field << 3) + varint(value)


def message(field, value):
    return varint((field << 3) | 2) + varint(len(value)) + value


def packet(body, ts=None, sequence=2, clock=None, dropped=False):
    metadata = uint(10, sequence)
    if ts is not None:
        metadata += uint(8, ts)
    if clock is not None:
        metadata += uint(58, clock)
    if dropped:
        metadata += uint(42, 1)
    return message(1, metadata + body)


def service(kind, ts):
    return packet(message(69, uint(kind, 1)), ts, sequence=1)


def start(cookie, ts, *, token=None, present=1, kind=2, sequence=2):
    body = uint(1, cookie) + uint(2, cookie if token is None else token)
    if kind == 2:
        body += uint(3, 123) + uint(4, present)
    if kind == 4:
        body += uint(6, present) + message(5, b"private.app.layer")
    return packet(message(76, message(kind, body)), ts, sequence=sequence)


def end(cookie, ts, sequence=2):
    return packet(message(76, message(5, uint(1, cookie))), ts, sequence=sequence)


def close(ts):
    return service(5, ts) + service(4, ts + 1)


def decode(data, chunk_size=None):
    decoder = FrameTimelineDecoder()
    windows = []
    for offset in range(0, len(data), chunk_size or len(data)):
        windows += decoder.feed(data[offset : offset + (chunk_size or len(data))])
    return windows + decoder.finish()


def test_safe_windows_use_device_completion_times_and_two_second_delay():
    decoder = FrameTimelineDecoder()
    assert decoder.feed(service(1, ORIGIN)) == []
    assert decoder.feed(start(1, ORIGIN) + end(1, ORIGIN + SECOND // 2)) == []
    assert decoder.feed(service(4, ORIGIN + 3 * SECOND - 1)) == []
    assert decoder.feed(service(4, ORIGIN + 3 * SECOND)) == [FrameWindow(ORIGIN + SECOND, SECOND, 1.0)]
    # A frame arriving later still belongs to its device-time window, not arrival time.
    assert decoder.feed(start(2, ORIGIN + SECOND) + end(2, ORIGIN + 2 * SECOND - 1)) == []
    assert decoder.feed(service(4, ORIGIN + 4 * SECOND)) == [FrameWindow(ORIGIN + 2 * SECOND, SECOND, 1.0)]


def test_static_screen_zero_requires_source_ack_and_device_read_progress():
    decoder = FrameTimelineDecoder()
    assert decoder.feed(service(4, ORIGIN + 9 * SECOND)) == []
    with pytest.raises(FrameTimelineError, match="启动|ACK"):
        decoder.finish()
    decoder = FrameTimelineDecoder()
    assert decoder.feed(service(1, ORIGIN)) == []
    assert decoder.feed(b"") == []
    assert decoder.feed(service(4, ORIGIN + 3 * SECOND)) == [FrameWindow(ORIGIN + SECOND, SECOND, 0.0)]
    assert decoder.feed(b"") == []
    with pytest.raises(FrameTimelineError, match="停止|disabled"):
        decoder.finish()


def test_only_presented_actual_display_frames_are_counted():
    data = service(1, ORIGIN)
    for cookie, (kind, present) in enumerate([(2, 1), (2, 2), (2, 3), (2, 4), (1, 1), (3, 1), (4, 1)], 1):
        data += start(cookie, ORIGIN, present=present, kind=kind) + end(cookie, ORIGIN + SECOND // 2)
    assert decode(data + close(ORIGIN + SECOND)) == [FrameWindow(ORIGIN + SECOND, SECOND, 3.0)]


def test_end_before_start_reordering_and_duplicate_tokens_do_not_double_count():
    frames = [start(1, ORIGIN), end(1, ORIGIN + SECOND // 2), start(2, ORIGIN, token=1), end(2, ORIGIN + SECOND // 2)]
    random.Random(17).shuffle(frames)
    data = service(1, ORIGIN) + b"".join(frames + frames) + close(ORIGIN + SECOND)
    assert decode(data, chunk_size=1) == [FrameWindow(ORIGIN + SECOND, SECOND, 1.0)]


def test_frame_at_window_boundary_is_counted_in_the_next_window():
    data = service(1, ORIGIN) + start(1, ORIGIN) + end(1, ORIGIN + SECOND) + close(ORIGIN + 2 * SECOND)
    assert decode(data) == [FrameWindow(ORIGIN + SECOND, SECOND, 0), FrameWindow(ORIGIN + 2 * SECOND, SECOND, 1)]


def test_finish_requires_disabled_then_read_completion_and_scales_real_partial_window():
    decoder = FrameTimelineDecoder()
    decoder.feed(service(1, ORIGIN) + start(1, ORIGIN) + end(1, ORIGIN + SECOND // 4))
    decoder.feed(service(4, ORIGIN + SECOND // 2) + service(5, ORIGIN + SECOND // 2))
    with pytest.raises(FrameTimelineError, match="读取|read"):
        decoder.finish()
    data = service(1, ORIGIN) + start(1, ORIGIN) + end(1, ORIGIN + SECOND // 4) + close(ORIGIN + SECOND // 2)
    assert decode(data) == [FrameWindow(ORIGIN + SECOND // 2, SECOND // 2, 2.0)]


def test_pre_ack_completions_are_excluded_but_later_completions_are_retained():
    data = start(1, ORIGIN - SECOND) + end(1, ORIGIN - 1) + start(2, ORIGIN - 1) + end(2, ORIGIN + 1)
    assert decode(data + service(1, ORIGIN) + close(ORIGIN + SECOND)) == [FrameWindow(ORIGIN + SECOND, SECOND, 1)]


def test_late_presented_frame_revises_its_original_window_and_keeps_stream_alive():
    decoder = FrameTimelineDecoder()
    initial = decoder.feed(service(1, ORIGIN) + service(4, ORIGIN + 12 * SECOND))
    assert len(initial) == 10 and all(window.value == 0 for window in initial)
    # SurfaceFlinger can emit the last present fence only when composition resumes.
    corrected = decoder.feed(start(1, ORIGIN) + end(1, ORIGIN + SECOND // 2))
    assert len(corrected) == 1
    assert corrected[0].end_boottime_ns == ORIGIN + SECOND
    assert corrected[0].value == 1 and corrected[0].revision == 1
    following = decoder.feed(start(2, ORIGIN + 10 * SECOND) + end(2, ORIGIN + 10 * SECOND + 1) + service(4, ORIGIN + 13 * SECOND))
    assert following == [FrameWindow(ORIGIN + 11 * SECOND, SECOND, 1)]


def test_late_window_revisions_are_absolute_counts_and_duplicate_frames_are_ignored():
    decoder = FrameTimelineDecoder()
    decoder.feed(service(1, ORIGIN) + start(1, ORIGIN) + end(1, ORIGIN + 1) + service(4, ORIGIN + 8 * SECOND))
    late = start(2, ORIGIN) + end(2, ORIGIN + 2)
    first = decoder.feed(late)
    assert first[0].value == 2 and first[0].revision == 1
    assert decoder.feed(late) == []
    second = decoder.feed(start(3, ORIGIN) + end(3, ORIGIN + 3))
    assert second[0].value == 3 and second[0].revision == 2
    assert decoder.feed(service(4, ORIGIN + 9 * SECOND)) == [FrameWindow(ORIGIN + 7 * SECOND, SECOND, 0)]


def test_revision_survives_split_packets_and_precedes_new_window_publication():
    decoder = FrameTimelineDecoder()
    decoder.feed(service(1, ORIGIN) + service(4, ORIGIN + 8 * SECOND))
    raw = start(1, ORIGIN) + end(1, ORIGIN + 1) + service(4, ORIGIN + 9 * SECOND)
    windows = []
    for byte in raw:
        windows.extend(decoder.feed(bytes([byte])))
    assert len(windows) == 2
    assert windows[0].end_boottime_ns == ORIGIN + SECOND and windows[0].value == 1 and windows[0].revision == 1
    assert windows[1] == FrameWindow(ORIGIN + 7 * SECOND, SECOND, 0)


def test_first_packet_dropped_marker_is_allowed_but_later_same_sequence_loss_fails():
    decoder = FrameTimelineDecoder()
    decoder.feed(service(1, ORIGIN))
    assert decoder.feed(packet(b"", ORIGIN, dropped=True)) == []
    with pytest.raises(FrameTimelineError, match="丢包|丢失|loss"):
        decoder.feed(packet(b"", ORIGIN + SECOND, dropped=True))


@pytest.mark.parametrize("field", [3, 6, 13, 18, 19])
def test_buffer_loss_stats_fail_instead_of_producing_static_zero(field):
    decoder = FrameTimelineDecoder()
    with pytest.raises(FrameTimelineError, match="丢失|失败|loss"):
        decoder.feed(service(1, ORIGIN) + packet(message(35, message(1, uint(field, 1)))))


@pytest.mark.parametrize("field", [10, 14])
def test_session_loss_stats_fail_even_in_the_first_snapshot(field):
    with pytest.raises(FrameTimelineError, match="丢失|失败|loss"):
        FrameTimelineDecoder().feed(packet(message(35, uint(field, 1))))


def test_normal_buffer_readahead_failure_is_not_packet_loss():
    data = service(1, ORIGIN) + packet(message(35, message(1, uint(8, 1)))) + close(ORIGIN + SECOND)
    assert decode(data)[0].value == 0


@pytest.mark.parametrize("event", [uint(6, 1), message(8, b"")])
def test_seized_or_failed_flush_stops_the_decoder(event):
    with pytest.raises(FrameTimelineError, match="接管|刷新|flush"):
        FrameTimelineDecoder().feed(packet(message(69, event), ORIGIN, sequence=1))


@pytest.mark.parametrize("clock", [0, 1, 3, 64])
def test_non_boottime_packet_clock_is_rejected(clock):
    with pytest.raises(FrameTimelineError, match="时钟|BOOTTIME"):
        FrameTimelineDecoder().feed(packet(message(69, uint(1, 1)), ORIGIN, sequence=1, clock=clock))


@pytest.mark.parametrize("extra", [uint(3, 1), uint(4, 1000)])
def test_incremental_or_scaled_boottime_snapshot_is_rejected(extra):
    with pytest.raises(FrameTimelineError, match="时钟|纳秒|BOOTTIME"):
        FrameTimelineDecoder().feed(packet(message(6, message(1, uint(1, 6) + uint(2, ORIGIN) + extra))))


@pytest.mark.parametrize("bad", [b"\x00", b"\x0b", b"\x80" * 10, message(1, b"\x42\x09x"), message(1, b"\x40\x80" * 10)])
def test_malformed_wire_data_fails_without_waiting_for_unbounded_input(bad):
    decoder = FrameTimelineDecoder()
    with pytest.raises(FrameTimelineError):
        decoder.feed(bad)
        decoder.finish()


def test_packet_lengths_and_unmatched_frame_storage_are_bounded():
    with pytest.raises(FrameTimelineError, match="长度|大小|packet"):
        FrameTimelineDecoder(max_packet_bytes=64).feed(b"\x0a" + varint(65))
    decoder = FrameTimelineDecoder(max_pending=2)
    with pytest.raises(FrameTimelineError, match="积压|pending"):
        decoder.feed(start(1, ORIGIN) + start(2, ORIGIN) + start(3, ORIGIN))


def test_truncated_packet_and_missing_display_end_are_not_successful_finish():
    decoder = FrameTimelineDecoder()
    decoder.feed(service(1, ORIGIN) + close(ORIGIN + SECOND) + b"\x0a\x05x")
    with pytest.raises(FrameTimelineError, match="截断|完整|truncated"):
        decoder.finish()
    with pytest.raises(FrameTimelineError, match="结束|缺失|end"):
        decode(service(1, ORIGIN) + start(1, ORIGIN) + close(ORIGIN + SECOND))


def test_real_samsung_trace_counts_960_display_frames_without_app_metadata():
    data = Path("tests/fixtures/android/samsung_android16_screen_frames.perfetto-trace").read_bytes()
    windows = decode(data, chunk_size=37)
    assert len(windows) == 8
    assert sum(window.value * window.window_ns / SECOND for window in windows) == pytest.approx(960)
    assert all(window.value == pytest.approx(120, abs=1) for window in windows)
    assert windows[0].end_boottime_ns == 108846136170041
    assert windows[-1].end_boottime_ns == 108853135935975
    assert windows[-1].window_ns == 999765934


def test_repeated_start_ack_does_not_reopen_already_emitted_windows():
    decoder = FrameTimelineDecoder()
    decoder.feed(service(1, ORIGIN) + service(4, ORIGIN + 3 * SECOND))
    assert decoder.feed(service(1, ORIGIN)) == []
    assert decoder.feed(service(4, ORIGIN + 4 * SECOND)) == [FrameWindow(ORIGIN + 2 * SECOND, SECOND, 0)]


def test_duplicate_token_history_cannot_be_evicted_before_its_window_is_closed():
    decoder = FrameTimelineDecoder(max_pending=2)
    decoder.feed(service(1, ORIGIN))
    with pytest.raises(FrameTimelineError, match="积压|pending"):
        decoder.feed(b"".join(start(cookie, ORIGIN) + end(cookie, ORIGIN + cookie) for cookie in range(1, 4)))


def test_frame_completion_after_confirmed_stop_is_inconsistent_trace_data():
    data = service(1, ORIGIN) + start(1, ORIGIN) + end(1, ORIGIN + SECOND) + close(ORIGIN + SECOND // 2)
    with pytest.raises(FrameTimelineError, match="停止|结束"):
        decode(data)


def test_long_capture_prunes_only_closed_token_history():
    decoder = FrameTimelineDecoder(max_pending=4)
    windows = decoder.feed(service(1, ORIGIN))
    for index in range(40):
        ts = ORIGIN + index * 3 * SECOND
        windows += decoder.feed(start(index, ts) + end(index, ts + 1) + service(4, ts + 3 * SECOND))
    windows += decoder.feed(close(ORIGIN + 120 * SECOND)) + decoder.finish()
    assert sum(window.value for window in windows) == 40
    assert len(windows) == 120


@pytest.mark.parametrize("present", [0, 5, 99])
def test_unknown_presentation_cannot_become_a_zero_fps_window(present):
    decoder = FrameTimelineDecoder()
    with pytest.raises(FrameTimelineError, match="呈现|present"):
        decoder.feed(service(1, ORIGIN) + start(1, ORIGIN, present=present) + end(1, ORIGIN + 1) + service(4, ORIGIN + 3 * SECOND))


@pytest.mark.parametrize("kind", [1, 3, 4])
def test_ignored_expected_and_surface_timestamps_do_not_fail_screen_capture(kind):
    data = service(1, ORIGIN) + start(1, ORIGIN + SECOND, kind=kind) + end(1, ORIGIN)
    data += start(2, ORIGIN) + end(2, ORIGIN + 1) + close(ORIGIN + SECOND)
    assert decode(data) == [FrameWindow(ORIGIN + SECOND, SECOND, 1)]


def test_read_completion_between_actual_start_and_end_does_not_abort_the_source():
    decoder = FrameTimelineDecoder()
    decoder.feed(service(1, ORIGIN) + service(4, ORIGIN + 12 * SECOND))
    decoder.feed(start(1, ORIGIN))
    # Producer writes start and end in separate Trace calls; a read can cut here.
    assert decoder.feed(service(4, ORIGIN + 13 * SECOND)) == [FrameWindow(ORIGIN + 11 * SECOND, SECOND, 0)]
    corrected = decoder.feed(end(1, ORIGIN + SECOND // 2))
    assert corrected == [FrameWindow(ORIGIN + SECOND, SECOND, 1, revision=1)]
    decoder.feed(close(ORIGIN + 13 * SECOND))
    assert decoder.finish()


@pytest.mark.parametrize("field", [8, 9])
def test_stable_preexisting_global_discard_counters_do_not_reject_valid_frames(field):
    snapshot = packet(message(35, uint(field, 4)))
    data = service(1, ORIGIN) + snapshot + start(1, ORIGIN) + end(1, ORIGIN + 1) + snapshot + close(ORIGIN + SECOND)
    assert decode(data) == [FrameWindow(ORIGIN + SECOND, SECOND, 1)]


@pytest.mark.parametrize("field", [8, 9])
@pytest.mark.parametrize("initial", [0, 4])
def test_growth_in_global_discard_counters_stops_further_windows(field, initial):
    decoder = FrameTimelineDecoder()
    decoder.feed(service(1, ORIGIN) + packet(message(35, uint(field, initial))))
    with pytest.raises(FrameTimelineError, match="增长|丢失|完整性"):
        decoder.feed(packet(message(35, uint(field, initial + 1))) + service(4, ORIGIN + 3 * SECOND))


@pytest.mark.parametrize("field", [8, 9])
def test_omitted_zero_counter_in_first_snapshot_still_establishes_baseline(field):
    decoder = FrameTimelineDecoder()
    decoder.feed(packet(message(35, message(1, uint(8, 1)))))
    with pytest.raises(FrameTimelineError, match="增长|丢失|完整性"):
        decoder.feed(packet(message(35, uint(field, 1))))


def test_detached_trace_uses_first_real_display_frame_without_backfilling_zero():
    decoder = FrameTimelineDecoder()
    assert decoder.feed(service(2, ORIGIN) + service(4, ORIGIN + 3 * SECOND)) == []
    assert decoder.feed(start(1, ORIGIN + 4 * SECOND) + end(1, ORIGIN + 4 * SECOND + 1)) == []
    assert decoder.feed(service(4, ORIGIN + 7 * SECOND)) == [FrameWindow(ORIGIN + 5 * SECOND, SECOND, 1)]


def test_real_frame_origin_never_precedes_tracing_started():
    data = service(2, ORIGIN) + start(1, ORIGIN - SECOND) + end(1, ORIGIN + 1) + close(ORIGIN + SECOND)
    assert decode(data) == [FrameWindow(ORIGIN + SECOND, SECOND, 1)]


@pytest.mark.parametrize(
    "frames", [b"", start(1, ORIGIN), start(1, ORIGIN, present=4) + end(1, ORIGIN + 1), start(1, ORIGIN, kind=4) + end(1, ORIGIN + 1)]
)
def test_read_progress_without_ack_or_valid_display_pair_does_not_prove_source_start(frames):
    decoder = FrameTimelineDecoder()
    assert decoder.feed(service(2, ORIGIN) + frames + service(4, ORIGIN + 3 * SECOND) + close(ORIGIN + 4 * SECOND)) == []
    with pytest.raises(FrameTimelineError, match="启动|ACK"):
        decoder.finish()


def test_explicit_ack_keeps_priority_when_received_before_real_frame():
    data = service(2, ORIGIN) + service(1, ORIGIN + SECOND)
    data += start(1, ORIGIN + 2 * SECOND) + end(1, ORIGIN + 2 * SECOND + 1) + close(ORIGIN + 3 * SECOND)
    assert decode(data) == [FrameWindow(ORIGIN + 2 * SECOND, SECOND, 0), FrameWindow(ORIGIN + 3 * SECOND, SECOND, 1)]


def test_late_ack_does_not_rebase_real_frame_origin_but_conflicting_ack_still_fails():
    decoder = FrameTimelineDecoder()
    decoder.feed(service(2, ORIGIN) + start(1, ORIGIN + SECOND) + end(1, ORIGIN + SECOND + 1))
    assert decoder.feed(service(4, ORIGIN + 4 * SECOND)) == [FrameWindow(ORIGIN + 2 * SECOND, SECOND, 1)]
    assert decoder.feed(service(1, ORIGIN + 1)) == []
    assert decoder.feed(service(1, ORIGIN + 1)) == []
    assert decoder.feed(service(4, ORIGIN + 5 * SECOND)) == [FrameWindow(ORIGIN + 3 * SECOND, SECOND, 0)]
    with pytest.raises(FrameTimelineError, match="冲突|ACK"):
        decoder.feed(service(1, ORIGIN + 2))


def test_detached_samsung_trace_counts_205_real_display_frames_without_ack():
    data = Path("tests/fixtures/android/samsung_android16_detached_screen_frames.perfetto-trace").read_bytes()
    windows = decode(data, chunk_size=37)
    assert len(windows) == 8
    assert sum(window.value * window.window_ns / SECOND for window in windows) == pytest.approx(205)
    assert windows[0].end_boottime_ns == 110033552342868
    assert windows[-1].end_boottime_ns == 110040538901825
    assert windows[-1].window_ns == 986558957


def test_frame_completed_before_tracing_started_cannot_prove_current_source_start():
    decoder = FrameTimelineDecoder()
    old_frame = start(1, ORIGIN - 2 * SECOND) + end(1, ORIGIN - SECOND)
    assert decoder.feed(service(2, ORIGIN) + old_frame + service(4, ORIGIN + 3 * SECOND)) == []
    decoder.feed(start(2, ORIGIN + 4 * SECOND) + end(2, ORIGIN + 4 * SECOND + 1))
    assert decoder.feed(service(4, ORIGIN + 7 * SECOND)) == [FrameWindow(ORIGIN + 5 * SECOND, SECOND, 1)]


def test_real_idle_resume_trace_corrects_late_frame_without_abandoning_later_data():
    raw = Path("tests/fixtures/android/samsung_android16_idle_resume_frames.perfetto-trace").read_bytes()
    windows = decode(raw, chunk_size=4096)
    corrections = [window for window in windows if window.revision]
    assert len(corrections) == 1
    correction = corrections[0]
    prior = next(window for window in windows if window.end_boottime_ns == correction.end_boottime_ns)
    assert prior.value == 1 and correction.value == 2
    assert correction.revision == 1
    latest = {window.end_boottime_ns: window for window in windows}
    assert len(latest) == 181
    assert sum(window.value * window.window_ns / SECOND for window in latest.values()) == pytest.approx(5626)
    assert max(latest) > correction.end_boottime_ns + 70 * SECOND
