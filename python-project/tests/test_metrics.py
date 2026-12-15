"""Statistical definitions must stay exactly as documented."""
import unittest

from metrics import (
    RequestRecord,
    compute_window_statistics,
    percentile,
    percentile_95,
    pooled_latency_statistics,
)


class PercentileTests(unittest.TestCase):
    def test_empty_sample_returns_none(self):
        self.assertIsNone(percentile_95([]))

    def test_single_observation(self):
        self.assertEqual(percentile_95([7.0]), 7.0)

    def test_linear_interpolation(self):
        # position = 0.95 * 4 = 3.8 -> 4 + (5 - 4) * 0.8
        self.assertAlmostEqual(percentile_95([1, 2, 3, 4, 5]), 4.8)

    def test_two_observations(self):
        # position = 0.95 * (2 - 1) = 0.95 -> 10 + (20 - 10) * 0.95
        self.assertAlmostEqual(percentile_95([10, 20]), 19.5)

    def test_input_order_does_not_matter(self):
        self.assertAlmostEqual(percentile_95([5, 1, 3, 2, 4]), 4.8)

    def test_invalid_quantile(self):
        for quantile in (0, -0.5, 1.5):
            with self.assertRaises(ValueError):
                percentile([1, 2, 3], quantile)


class PooledLatencyTests(unittest.TestCase):
    def test_empty_pool(self):
        stats = pooled_latency_statistics([])
        self.assertIsNone(stats["mean_ms"])
        self.assertIsNone(stats["median_ms"])
        self.assertIsNone(stats["p95_ms"])
        self.assertEqual(stats["sample_count"], 0)

    def test_pooled_values_are_not_an_average_of_window_p95s(self):
        stats = pooled_latency_statistics([10.0, 20.0, 100.0, 1000.0])
        self.assertAlmostEqual(stats["mean_ms"], 282.5)
        self.assertAlmostEqual(stats["median_ms"], 60.0)
        self.assertAlmostEqual(stats["p95_ms"], 865.0)
        self.assertEqual(stats["sample_count"], 4)

    def test_single_observation(self):
        stats = pooled_latency_statistics([7.5])
        self.assertAlmostEqual(stats["mean_ms"], 7.5)
        self.assertAlmostEqual(stats["median_ms"], 7.5)
        self.assertAlmostEqual(stats["p95_ms"], 7.5)
        self.assertEqual(stats["sample_count"], 1)


class WindowStatisticsTests(unittest.TestCase):
    def test_definitions_and_invariants(self):
        records = [
            RequestRecord(0.0, 1.0),          # success, within
            RequestRecord(0.0, 2.0, "42000"),  # failure, within
            RequestRecord(10.0, 13.0),         # success, late
        ]
        stats = compute_window_statistics(records, deadline=12.5, window_seconds=2.0)

        self.assertEqual(stats.admitted, 3)
        self.assertEqual(stats.successful_admitted, 2)
        self.assertEqual(stats.failed_admitted, 1)
        self.assertEqual(stats.successful_within_window, 1)
        self.assertEqual(stats.completed_after_window, 1)
        self.assertEqual(stats.drain_seconds, 0.5)
        self.assertEqual(stats.throughput_req_sec, 0.5)
        self.assertEqual(stats.latency_sample_count, 2)
        self.assertAlmostEqual(stats.mean_ms, 2000.0)
        self.assertAlmostEqual(stats.median_ms, 2000.0)
        self.assertAlmostEqual(stats.p95_ms, 2900.0)

        # Invariants from the specification.
        self.assertEqual(
            stats.successful_admitted + stats.failed_admitted, len(records)
        )
        self.assertLessEqual(stats.successful_within_window, stats.successful_admitted)
        self.assertEqual(
            stats.completed_after_window,
            sum(1 for record in records if record.ended > 12.5),
        )
        self.assertEqual(
            stats.successful_within_window,
            sum(1 for r in records if r.succeeded and r.ended <= 12.5),
        )

    def test_completion_at_the_deadline_counts_as_within(self):
        stats = compute_window_statistics(
            [RequestRecord(0.0, 5.0)], deadline=5.0, window_seconds=5.0
        )
        self.assertEqual(stats.successful_within_window, 1)
        self.assertEqual(stats.completed_after_window, 0)
        self.assertEqual(stats.drain_seconds, 0.0)

    def test_drain_is_zero_when_nothing_finishes_late(self):
        stats = compute_window_statistics(
            [RequestRecord(0.0, 1.0), RequestRecord(1.0, 2.0)],
            deadline=5.0,
            window_seconds=5.0,
        )
        self.assertEqual(stats.drain_seconds, 0.0)

    def test_drain_covers_late_failures(self):
        stats = compute_window_statistics(
            [RequestRecord(0.0, 1.0), RequestRecord(9.0, 11.0, "08S01")],
            deadline=10.0,
            window_seconds=10.0,
        )
        self.assertEqual(stats.completed_after_window, 1)
        self.assertEqual(stats.drain_seconds, 1.0)

    def test_empty_window(self):
        stats = compute_window_statistics([], deadline=5.0, window_seconds=60.0)
        self.assertEqual(stats.admitted, 0)
        self.assertEqual(stats.successful_admitted, 0)
        self.assertEqual(stats.failed_admitted, 0)
        self.assertEqual(stats.successful_within_window, 0)
        self.assertEqual(stats.completed_after_window, 0)
        self.assertEqual(stats.drain_seconds, 0.0)
        self.assertEqual(stats.throughput_req_sec, 0.0)
        self.assertIsNone(stats.mean_ms)
        self.assertIsNone(stats.median_ms)
        self.assertIsNone(stats.p95_ms)

    def test_all_failed_window_has_no_latency_sample(self):
        stats = compute_window_statistics(
            [RequestRecord(0.0, 1.0, "Timeout")], deadline=10.0, window_seconds=10.0
        )
        self.assertEqual(stats.failed_admitted, 1)
        self.assertIsNone(stats.p95_ms)
        self.assertEqual(stats.latency_sample_count, 0)

    def test_invalid_window_seconds(self):
        with self.assertRaises(ValueError):
            compute_window_statistics([], deadline=1.0, window_seconds=0)
