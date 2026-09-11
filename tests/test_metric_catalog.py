import pytest
from pydantic import ValidationError


def test_device_identity_is_platform_scoped():
    from canary.metric_catalog import device_id_for

    assert device_id_for("android", "same") != device_id_for("ios", "same")
    assert device_id_for("android", "same") == device_id_for("android", "same")


def test_capture_rejects_empty_and_nonfinite_inputs():
    from canary.schemas import CaptureRequest

    for override in ({"groups": []}, {"app_id": ""}, {"thresholds": {"cpu_usage": float("nan")}}, {"thresholds": {"cpu_usage": 101}}):
        with pytest.raises(ValidationError):
            CaptureRequest(**({"device_id": "dev", "app_id": "app", "groups": ["cpu"]} | override))


def test_comparison_requires_same_source_scope_and_platform():
    from canary.metric_catalog import ios_definitions, is_comparable

    item = ios_definitions(["cpu"])[0]
    assert is_comparable(item, item, "ios", "ios")
    assert not is_comparable(item, item, "ios", "android")
    assert not is_comparable(item, item.model_copy(update={"scope": "selected_process"}), "ios", "ios")
    assert not is_comparable(item, item.model_copy(update={"source": "other"}), "ios", "ios")


def test_samples_reject_nonfinite_and_negative_windows():
    from canary.schemas import CollectionSample

    payload = dict(metric_id="cpu_usage", ts="2026-09-11T00:00:00Z", elapsed_sec=1, window_sec=1, value=10, source_epoch=0)
    for change in ({"value": float("inf")}, {"window_sec": -1}, {"elapsed_sec": -1}):
        with pytest.raises(ValidationError):
            CollectionSample(**(payload | change))


def test_platform_names_align_without_equating_memory_or_frame_sources():
    from canary.adapters.android import android_definitions
    from canary.metric_catalog import ios_definitions, is_comparable

    ios = {d.metric_id: d for d in ios_definitions(["memory", "fps"])}
    android = android_definitions()
    assert ios["phys_footprint_mb"].label == android["android_pss_mib"].label == "内存占用"
    assert ios["resident_size_mb"].label == android["android_rss_mib"].label == "常驻内存"
    assert ios["app_fps"].label == android["android_screen_fps"].label == "屏幕帧率"
    assert ios["app_fps"].scope == "device"
    assert android["android_screen_fps"].scope == "device"
    assert android["android_pss_mib"].order < android["android_rss_mib"].order
    assert not is_comparable(ios["phys_footprint_mb"], android["android_pss_mib"], "ios", "android")
    assert not is_comparable(ios["app_fps"], android["android_screen_fps"], "ios", "android")


def test_screen_frame_catalog_keeps_source_identity():
    from canary.adapters.android import android_definitions
    from canary.metric_catalog import is_comparable

    definitions = android_definitions()
    assert {d.metric_id for d in definitions.values() if d.group == "fps"} == {"android_screen_fps"}
    screen = definitions["android_screen_fps"]
    assert screen.model_dump() == {
        "metric_id": "android_screen_fps",
        "group": "fps",
        "label": "屏幕帧率",
        "unit": "FPS",
        "scope": "device",
        "source": "android.surfaceflinger.frametimeline",
        "normalization": "presented_display_frames_per_second",
        "aggregation": "rate",
        "order": 40,
        "semantics_version": 1,
    }
    assert is_comparable(screen, screen, "android", "android")
    assert not is_comparable(screen, screen.model_copy(update={"source": "other"}), "android", "android")
