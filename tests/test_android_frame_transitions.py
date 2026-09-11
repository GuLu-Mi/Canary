from canary.chart_metadata import build_metric_chart_metadata
from canary.adapters.android import android_definitions

FPS = "android_screen_fps"


def event(kind, second, **payload):
    return {"event_type": kind, "ts": f"2026-09-11T08:00:{second:02d}+00:00", "stream_name": FPS, "payload": payload}


def metadata(events):
    return build_metric_chart_metadata({"status": "running"}, {}, events, definitions=[android_definitions()[FPS]])


def test_report_separates_transition_from_prolonged_missing_data_and_clears_recovered_warning():
    sequence = [
        event("collecting", 1),
        event("switching", 5, message="画面切换中"),
        event("waiting_target", 8, message="当前画面暂未提供帧率"),
    ]
    gaps, states_by_metric = metadata(sequence)
    assert states_by_metric[FPS]["state"] == "waiting_target"
    assert [g["reason"] for g in gaps[FPS]] == ["switching", "waiting_target"]
    assert gaps[FPS][0]["end_ts"] == sequence[2]["ts"]
    gaps, states_by_metric = metadata(sequence + [event("collecting", 10)])
    assert states_by_metric[FPS]["state"] == "collecting"
    assert states_by_metric[FPS]["message"] is None
    assert gaps[FPS][-1]["end_ts"].endswith("10+00:00")


def test_restarting_a_stream_does_not_close_a_gap_before_valid_samples_arrive():
    sequence = [event("collecting", 1), event("gap", 5, message="读取失败"), event("starting", 6)]
    gaps, state = metadata(sequence)
    assert gaps[FPS][0]["end_ts"] is None
    assert state[FPS]["state"] == "interrupted"
    assert state[FPS]["message"] == "读取失败"
