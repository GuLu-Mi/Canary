import unittest

from canary.presentation import metric_label, metric_visible, ordered_metric_names, status_label


class PresentationTests(unittest.TestCase):
    def test_metric_labels_are_localized(self):
        self.assertEqual(metric_label("cpu_usage"), "CPU 使用率")
        self.assertEqual(metric_label("phys_footprint_mb"), "物理内存")
        self.assertEqual(metric_label("app_network_kbps"), "网络")
        self.assertEqual(metric_label("app_energy_impact"), "应用累计耗电")
        self.assertEqual(status_label("running"), "采集中")

    def test_metric_order_matches_session_order(self):
        ordered = ordered_metric_names(
            ["cpu", "memory", "network", "fps", "battery"],
            ["app_energy_impact", "battery_level", "energy.0", "resident_size_mb", "cpu_usage", "app_fps", "phys_footprint_mb", "app_network_kbps"],
        )
        self.assertEqual(
            ordered,
            ["cpu_usage", "phys_footprint_mb", "resident_size_mb", "app_network_kbps", "app_fps", "app_energy_impact"],
        )

    def test_hidden_metrics_are_not_visible(self):
        self.assertFalse(metric_visible("battery_current_ma"))
        self.assertFalse(metric_visible("battery_level"))
        self.assertFalse(metric_visible("energy.0"))
        self.assertFalse(metric_visible("virtual_size_mb"))
        self.assertTrue(metric_visible("app_fps"))
