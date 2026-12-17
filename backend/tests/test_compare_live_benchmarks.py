import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "compare_live_benchmarks",
    Path(__file__).resolve().parents[1] / "scripts" / "compare_live_benchmarks.py",
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def report():
    return {"samples": 20, "cycles": 40, "messages": 80,
            "startup_ms": {"p50": 10, "p95": 20},
            "pcm_to_first_audio_ms": {"p50": 30, "p95": 40}}


class CompareLiveBenchmarksTests(unittest.TestCase):
    def test_comparison(self):
        local = report()
        remote = copy.deepcopy(local)
        remote["startup_ms"]["p50"] = 15
        result = module.compare(local, remote)
        self.assertEqual(result["comparison"]["startup_ms"]["p50"]["remote_over_local"], 1.5)
        self.assertEqual(result["comparison"]["startup_ms"]["p50"]["remote_minus_local_ms"], 5)
        self.assertFalse(result["equivalent_environment_verified"])

    def test_mismatched_counts(self):
        for field in ("samples", "cycles", "messages"):
            with self.subTest(field=field):
                remote = report()
                remote[field] += 1
                with self.assertRaises(ValueError):
                    module.compare(report(), remote)

    def test_invalid_latency(self):
        for value in (0, -1, float("nan"), float("inf"), True, "10"):
            with self.subTest(value=value):
                remote = report()
                remote["startup_ms"]["p50"] = value
                with self.assertRaises(ValueError):
                    module.compare(report(), remote)

    def test_invalid_quantile_order(self):
        remote = report()
        remote["startup_ms"]["p95"] = 1
        with self.assertRaises(ValueError):
            module.compare(report(), remote)

    def test_invalid_sample_count(self):
        for value in (0, 101, True, 20.0):
            with self.subTest(value=value):
                local = report()
                local["samples"] = value
                with self.assertRaises(ValueError):
                    module.compare(local, report())

    def test_completion_metric(self):
        local, remote = report(), report()
        local["chat_live_completion_ms"] = {"p50": 50, "p95": 80}
        with self.assertRaises(ValueError):
            module.compare(local, remote)
        remote["chat_live_completion_ms"] = {"p50": 100, "p95": 160}
        result = module.compare(local, remote)
        self.assertEqual(result["comparison"]["chat_live_completion_ms"]["p95"]["remote_over_local"], 2)
