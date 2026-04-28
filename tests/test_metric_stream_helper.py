import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from canary.metric_stream_helper import extract_fps_value, stream_network_packet_samples


class MetricStreamHelperTests(unittest.TestCase):
    def test_extract_fps_value_prefers_keyed_candidates(self):
        payload = {
            "timestamp": 123456.0,
            "stats": {
                "framesPerSecond": 58.7,
                "otherValue": 12,
            },
        }
        value, source_key = extract_fps_value(payload)
        self.assertEqual(value, 58.7)
        self.assertEqual(source_key, "stats.framesPerSecond")

    def test_extract_fps_value_can_fallback_to_single_plausible_numeric(self):
        value, source_key = extract_fps_value([1024.0, 59.0, 9999.0])
        self.assertEqual(value, 59.0)
        self.assertEqual(source_key, "1")

    def test_stream_network_packet_samples_emits_speed_and_idle_zero(self):
        class Packet:
            def __init__(self, packet_length: int) -> None:
                self.packet_length = packet_length

        async def packet_stream():
            yield Packet(2048)
            yield Packet(1024)
            await asyncio.sleep(0.12)

        async def run_test() -> list[dict]:
            with tempfile.TemporaryDirectory() as temp_dir:
                output_path = Path(temp_dir) / "network.jsonl"
                await stream_network_packet_samples(packet_stream(), 425, output_path, interval_sec=0.05)
                with output_path.open("r", encoding="utf-8") as handle:
                    return [json.loads(line) for line in handle if line.strip()]

        samples = asyncio.run(run_test())
        self.assertGreaterEqual(len(samples), 2)
        self.assertGreater(samples[0]["app_network_kbps"], 40.0)
        self.assertTrue(any(sample["app_network_kbps"] == 0.0 for sample in samples[1:]))

    def test_stream_network_packet_samples_keeps_running_across_idle_windows(self):
        class Packet:
            def __init__(self, packet_length: int) -> None:
                self.packet_length = packet_length

        async def packet_stream():
            await asyncio.sleep(0.22)
            yield Packet(1024)
            await asyncio.sleep(0.02)

        async def run_test() -> list[dict]:
            with tempfile.TemporaryDirectory() as temp_dir:
                output_path = Path(temp_dir) / "network.jsonl"
                await stream_network_packet_samples(packet_stream(), 425, output_path, interval_sec=0.05)
                with output_path.open("r", encoding="utf-8") as handle:
                    return [json.loads(line) for line in handle if line.strip()]

        samples = asyncio.run(run_test())
        self.assertGreaterEqual(len(samples), 4)
        self.assertTrue(all(sample["app_network_kbps"] == 0.0 for sample in samples[:3]))
        self.assertTrue(any(sample["app_network_kbps"] > 0.0 for sample in samples[3:]))
