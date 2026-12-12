import copy
import unittest

from datetime import datetime, timedelta, timezone

from redis_metrics_collector import serialize

from redis_metrics_delta import (
    DeltaProcessor,
    GAUGE_FIELDS,
    COUNTER_FIELDS,
)


ORIGIN = datetime(
    2026, 1, 1, tzinfo=timezone.utc
)

EPOCH_A = "a" * 64
EPOCH_B = "b" * 64

CANARY = "QA_SENSITIVE_DELTA_MARKER"


def timestamp(seconds):

    return (
        (ORIGIN + timedelta(seconds=seconds))
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def sample(
    seconds=0,
    epoch=EPOCH_A,
    rejected=0,
):

    gauges = {
        name: 0
        for name in GAUGE_FIELDS
    }

    gauges.update({
        "uptime_in_seconds": 100 + seconds,
        "maxclients": 256,
        "maxmemory": 256 * 1024 * 1024,
    })

    counters = {
        name: 0
        for name in COUNTER_FIELDS
    }

    counters["rejected_connections"] = rejected

    return {
        "schema_version": "1.0",
        "collected_at": timestamp(seconds),
        "status": "ok",
        "redis_epoch": epoch,
        "availability": {
            "ping": True,
            "ping_rtt_ms": 1.0,
        },
        "gauges": gauges,
        "counters": counters,
        "commandstats": {
            "ping": {
                "calls": 10,
                "usec": 100,
            },
        },
        "latency_percentiles_us": {},
        "latency_events": [],
    }


def error(seconds=30):

    return {
        "schema_version": "1.0",
        "collected_at": timestamp(seconds),
        "status": "error",
        "error_code": "collection_failed",
    }


class DeltaProcessorTests(unittest.TestCase):

    def setUp(self):
        self.processor = DeltaProcessor()

    def baseline(self, initial=None):

        if initial is None:
            initial = sample()

        result = self.processor.process(initial)

        self.assertEqual(
            result["status"], "baseline"
        )

        return initial

    def test_initial_baseline(self):

        self.baseline()

    def test_counter_increments(self):

        self.baseline(sample(rejected=10))

        current = sample(30, rejected=13)

        current["counters"]["used_cpu_user"] = 1.5

        current["commandstats"]["ping"]["calls"] = 12

        current["commandstats"]["set"] = {
            "calls": 20,
            "usec": 200,
        }

        result = self.processor.process(current)

        self.assertEqual(result["status"], "delta")

        self.assertEqual(
            result["counter_deltas"][
                "rejected_connections"
            ],
            3,
        )

        self.assertAlmostEqual(
            result["counter_rates_per_second"][
                "rejected_connections"
            ],
            0.1,
        )

        self.assertEqual(
            result["counter_deltas"]["used_cpu_user"],
            1.5,
        )

        self.assertEqual(
            result["command_deltas"]["ping"]["calls"],
            2,
        )

        self.assertEqual(
            result["command_deltas"]["set"]["calls"],
            20,
        )

        self.assertEqual(
            result["newly_observed_commands"], ["set"]
        )

    def test_unchanged_counters(self):

        self.baseline()

        result = self.processor.process(sample(30))

        self.assertEqual(result["status"], "delta")

        self.assertTrue(all(
            value == 0
            for value in result[
                "counter_deltas"
            ].values()
        ))

    def test_irregular_interval(self):

        self.baseline()

        result = self.processor.process(
            sample(45, rejected=9)
        )

        self.assertEqual(
            result["interval_seconds"], 45
        )

        self.assertAlmostEqual(
            result["counter_rates_per_second"][
                "rejected_connections"
            ],
            0.2,
        )

    def test_redis_restart(self):

        self.baseline(sample(rejected=100))

        result = self.processor.process(
            sample(30, epoch=EPOCH_B)
        )

        self.assertEqual(
            result["reason"], "redis_epoch_changed"
        )

        self.assertNotIn("counter_deltas", result)

        recovered = self.processor.process(
            sample(60, epoch=EPOCH_B, rejected=3)
        )

        self.assertEqual(
            recovered["counter_deltas"][
                "rejected_connections"
            ],
            3,
        )

    def test_uptime_regression(self):

        self.baseline()

        current = sample(30)

        current["gauges"]["uptime_in_seconds"] = 1

        result = self.processor.process(current)

        self.assertEqual(
            result["reason"], "uptime_regressed"
        )

        self.assertNotIn("counter_deltas", result)

    def test_counter_reset(self):

        self.baseline(sample(rejected=100))

        result = self.processor.process(
            sample(30, rejected=1)
        )

        self.assertEqual(
            result["reason"], "counter_regressed"
        )

        self.assertNotIn("counter_deltas", result)

    def test_command_counter_reset(self):

        self.baseline()

        current = sample(30)

        current["commandstats"]["ping"]["calls"] = 1

        result = self.processor.process(current)

        self.assertEqual(
            result["reason"],
            "commandstats_discontinuity",
        )

    def test_command_disappears(self):

        self.baseline()

        current = sample(30)

        current["commandstats"] = {}

        result = self.processor.process(current)

        self.assertEqual(
            result["reason"],
            "commandstats_discontinuity",
        )

    def test_command_field_changes(self):

        self.baseline()

        current = sample(30)

        current["commandstats"]["ping"][
            "failed_calls"
        ] = 0

        result = self.processor.process(current)

        self.assertEqual(
            result["reason"],
            "commandstats_discontinuity",
        )

    def test_recovery_after_collection_failure(self):

        self.baseline(sample(rejected=10))

        failed = self.processor.process(error(30))

        self.assertTrue(failed["baseline_retained"])

        result = self.processor.process(
            sample(60, rejected=15)
        )

        self.assertEqual(result["status"], "delta")

        self.assertEqual(
            result["counter_deltas"][
                "rejected_connections"
            ],
            5,
        )

        self.assertEqual(
            result["failed_captures"], 1
        )

        self.assertTrue(result["observation_gap"])

        self.assertEqual(
            result["interval_seconds"], 60
        )

    def test_error_before_baseline(self):

        result = self.processor.process(error(0))

        self.assertFalse(
            result["baseline_retained"]
        )

        self.assertEqual(
            self.processor.process(
                sample(30)
            )["status"],
            "baseline",
        )

    def test_excessive_interval(self):

        self.baseline()

        result = self.processor.process(
            sample(91, rejected=20)
        )

        self.assertEqual(
            result["reason"], "interval_exceeded"
        )

        self.assertNotIn("counter_deltas", result)

    def test_maximum_interval_boundary(self):

        self.baseline()

        result = self.processor.process(
            sample(90, rejected=3)
        )

        self.assertEqual(result["status"], "delta")

        self.assertEqual(
            result["interval_seconds"], 90
        )

    def test_duplicate_capture(self):

        initial = self.baseline()

        result = self.processor.process(
            copy.deepcopy(initial)
        )

        self.assertEqual(
            result["reason"], "duplicate"
        )

        self.assertEqual(
            self.processor.process(
                sample(30)
            )["status"],
            "delta",
        )

    def test_out_of_order_capture(self):

        self.baseline(sample(30))

        result = self.processor.process(sample(0))

        self.assertEqual(
            result["reason"], "out_of_order"
        )

        result = self.processor.process(sample(60))

        self.assertEqual(
            result["interval_seconds"], 30
        )

    def test_timestamp_collision(self):

        self.baseline()

        result = self.processor.process(
            sample(0, rejected=1)
        )

        self.assertEqual(
            result["reason"], "timestamp_collision"
        )

        self.assertEqual(
            self.processor.process(
                sample(30)
            )["status"],
            "baseline",
        )

    def test_invalid_counters_fail_closed(self):

        for value in (
            True, -1, "1", float("nan"),
        ):

            with self.subTest(value_type=type(value)):

                processor = DeltaProcessor()

                processor.process(sample())

                current = sample(30)

                current["counters"][
                    "rejected_connections"
                ] = value

                result = processor.process(current)

                self.assertEqual(
                    result["status"], "invalid"
                )

                self.assertNotIn(
                    "counter_deltas", result
                )

                self.assertEqual(
                    processor.process(
                        sample(60)
                    )["status"],
                    "baseline",
                )

    def test_untrusted_error_is_not_exported(self):

        current = error(0)

        current["error_code"] = CANARY

        result = self.processor.process(current)

        self.assertEqual(
            result["status"], "invalid"
        )

        self.assertNotIn(
            CANARY, serialize(result)
        )

    def test_invalid_schema_is_not_exported(self):

        current = sample()

        current["commandstats"][CANARY] = {
            "calls": 1,
            "usec": 1,
        }

        result = self.processor.process(current)

        self.assertEqual(
            result["status"], "invalid"
        )

        self.assertNotIn(
            CANARY, serialize(result)
        )


if __name__ == "__main__":
    unittest.main()
