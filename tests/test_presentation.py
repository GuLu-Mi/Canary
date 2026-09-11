import unittest

from canary.presentation import metric_context, metric_label, status_label


class PresentationTests(unittest.TestCase):
    def test_metric_labels_are_localized(self):
        self.assertEqual(metric_label("cpu_usage"), "CPU 使用率")
        self.assertEqual(metric_label("phys_footprint_mb"), "内存占用")
        self.assertEqual(metric_label("app_network_kbps"), "网络")
        self.assertEqual(metric_label("app_energy_impact"), "应用累计耗电")
        self.assertEqual(status_label("running"), "采集中")


def test_screen_frame_names_and_context_align_between_platforms():
    assert metric_label("android_screen_fps") == metric_label("app_fps") == "屏幕帧率"
    assert metric_context("android_screen_fps") == metric_context("app_fps") == "设备屏幕"
