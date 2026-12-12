import copy
import json
import unittest

from pathlib import Path

from redis_metrics_collector import serialize

from redis_metrics_delta import (
    DeltaProcessor,
    parse_timestamp,
)

from redis_metrics_alerts import (
    AlertEngine,
    load_policy,
)

from test_redis_metrics_delta import (
    sample,
    error,
    EPOCH_B,
)


POLICY_PATH = Path(__file__).with_name(
    "redis-r08-alert-policy-v1.json"
)

POLICY = load_policy(POLICY_PATH)


class AlertEngineTests(unittest.TestCase):

    def setUp(self):

        self.delta = DeltaProcessor()

        self.engine = AlertEngine(POLICY)

    def step(self, value, state_status="restored"):

        result = self.delta.process(value)

        return self.engine.evaluate(
            value,
            {
                "state_status": state_status,
                "result": result,
            },
        )

    def connection_sample(self, seconds, count):

        value = sample(seconds)

        value["gauges"]["connected_clients"] = count

        return value

    def resource_events(
        self,
        result,
        name="redis_connections",
    ):

        return [
            event
            for event in result["events"]
            if event["rule"] == name
        ]

    def test_warning_confirmation(self):

        for seconds in (0, 30):

            result = self.step(
                self.connection_sample(seconds, 180)
            )

            self.assertFalse(
                self.resource_events(result)
            )

        result = self.step(
            self.connection_sample(60, 180)
        )

        self.assertEqual(
            self.resource_events(result)[0]["severity"],
            "warning",
        )

    def test_direct_critical_confirmation(self):

        first = self.step(
            self.connection_sample(0, 218)
        )

        self.assertFalse(
            self.resource_events(first)
        )

        second = self.step(
            self.connection_sample(30, 218)
        )

        self.assertEqual(
            self.resource_events(second)[0]["severity"],
            "critical",
        )

    def test_warning_hysteresis_and_recovery(self):

        for seconds in (0, 30, 60):

            self.step(
                self.connection_sample(seconds, 190)
            )

        for seconds in (90, 120):

            result = self.step(
                self.connection_sample(seconds, 170)
            )

            self.assertFalse(
                self.resource_events(result)
            )

            self.assertEqual(
                result["resource_states"][
                    "redis_connections"
                ],
                "warning",
            )

        self.step(
            self.connection_sample(150, 150)
        )

        result = self.step(
            self.connection_sample(180, 150)
        )

        self.assertEqual(
            self.resource_events(result)[0]["severity"],
            "recovery",
        )

    def test_critical_downgrade(self):

        for seconds in (0, 30):

            self.step(
                self.connection_sample(seconds, 230)
            )

        self.step(
            self.connection_sample(60, 180)
        )

        result = self.step(
            self.connection_sample(90, 180)
        )

        event = self.resource_events(result)[0]

        self.assertEqual(
            event["previous_state"], "critical"
        )

        self.assertEqual(
            event["state"], "warning"
        )

    def test_consecutive_gap_breaks_confirmation(self):

        self.step(
            self.connection_sample(0, 230)
        )

        result = self.step(
            self.connection_sample(60, 230)
        )

        self.assertFalse(
            self.resource_events(result)
        )

        result = self.step(
            self.connection_sample(90, 230)
        )

        self.assertEqual(
            self.resource_events(result)[0]["severity"],
            "critical",
        )

    def test_failed_capture_breaks_resource_sequence(self):

        self.step(
            self.connection_sample(0, 230)
        )

        failed = self.step(error(30))

        self.assertEqual(
            failed["resource_states"][
                "redis_connections"
            ],
            "unknown",
        )

        result = self.step(
            self.connection_sample(60, 230)
        )

        self.assertFalse(
            self.resource_events(result)
        )

    def test_availability_escalation_and_recovery(self):

        first = self.step(error(0))
        second = self.step(error(30))
        third = self.step(error(60))

        self.assertEqual(
            first["events"][0]["severity"], "warning"
        )

        self.assertEqual(
            second["events"][0]["severity"], "critical"
        )

        self.assertFalse(third["events"])

        recovered_once = self.step(sample(90))

        self.assertEqual(
            recovered_once["availability_state"],
            "critical",
        )

        recovered_twice = self.step(sample(120))

        self.assertEqual(
            recovered_twice["events"][0]["severity"],
            "recovery",
        )

    def test_availability_recovery_gap(self):

        self.step(error(0))
        self.step(error(30))
        self.step(sample(60))

        result = self.step(sample(120))

        self.assertEqual(
            result["availability_state"], "critical"
        )

        result = self.step(sample(150))

        self.assertEqual(
            result["availability_state"], "normal"
        )

    def test_oom_and_key_eviction_are_immediate(self):

        self.step(sample())

        value = sample(30)

        value["counters"]["oom_errors"] = 1
        value["counters"]["evicted_keys"] = 1

        result = self.step(value)

        self.assertEqual(
            {
                event["rule"]: event["severity"]
                for event in result["events"]
            },
            {
                "oom_errors": "critical",
                "evicted_keys": "critical",
            },
        )

    def test_counter_warning_and_critical(self):

        self.step(sample())

        first = self.step(
            sample(30, rejected=1)
        )

        second = self.step(
            sample(60, rejected=6)
        )

        self.assertEqual(
            first["events"][0]["severity"],
            "warning",
        )

        self.assertEqual(
            second["events"][0]["severity"],
            "critical",
        )

        self.assertEqual(
            second["events"][0]["value"], 5
        )

    def test_historical_counters_do_not_alert(self):

        value = sample()

        value["counters"]["oom_errors"] = 100

        result = self.step(value)

        self.assertFalse(result["events"])

    def test_duplicate_not_counted(self):

        self.step(
            self.connection_sample(0, 230)
        )

        value = self.connection_sample(30, 230)

        result = self.step(value)

        self.assertEqual(
            self.resource_events(result)[0]["severity"],
            "critical",
        )

        duplicated = self.step(copy.deepcopy(value))

        self.assertEqual(
            duplicated["status"], "ignored"
        )

        self.assertFalse(duplicated["events"])

    def test_out_of_order_not_counted(self):

        self.step(sample(30))

        result = self.step(sample(0))

        self.assertEqual(
            result["status"], "ignored"
        )

        self.assertFalse(result["events"])

    def test_epoch_change_is_critical(self):

        self.step(sample())

        value = sample(30, epoch=EPOCH_B)

        result = self.step(value)

        self.assertEqual(
            result["events"][0]["rule"],
            "redis_epoch_changed",
        )

        self.assertEqual(
            result["events"][0]["severity"],
            "critical",
        )

    def test_counter_reset_does_not_invent_deltas(self):

        self.step(
            sample(rejected=10)
        )

        result = self.step(
            sample(30, rejected=1)
        )

        self.assertEqual(
            result["events"][0]["rule"],
            "counter_regressed",
        )

        self.assertFalse(any(
            event["kind"] == "counter"
            for event in result["events"]
        ))

    def latency_sample(
        self,
        seconds,
        event_time,
        latest=25,
        maximum=1000,
    ):

        value = sample(seconds)

        value["latency_events"] = [{
            "event": "command",
            "timestamp_unix": event_time,
            "latest_ms": latest,
            "maximum_ms": maximum,
        }]

        return value

    def test_latency_event_deduplication(self):

        origin = int(
            parse_timestamp(
                sample()["collected_at"]
            ).timestamp()
        )

        result = self.step(
            self.latency_sample(0, origin)
        )

        self.assertEqual(
            result["events"][0]["severity"],
            "warning",
        )

        repeated = self.step(
            self.latency_sample(30, origin)
        )

        self.assertFalse(repeated["events"])

    def test_stale_future_and_historical_latency(self):

        origin = int(
            parse_timestamp(
                sample()["collected_at"]
            ).timestamp()
        )

        stale = self.step(
            self.latency_sample(0, origin - 91)
        )

        self.assertFalse(stale["events"])

        future = self.step(
            self.latency_sample(30, origin + 31)
        )

        self.assertFalse(future["events"])

        historical_max = self.step(
            self.latency_sample(
                60,
                origin + 60,
                latest=1,
                maximum=5000,
            )
        )

        self.assertFalse(historical_max["events"])

    def test_new_latency_event_can_escalate(self):

        origin = int(
            parse_timestamp(
                sample()["collected_at"]
            ).timestamp()
        )

        self.step(
            self.latency_sample(0, origin)
        )

        result = self.step(
            self.latency_sample(
                30,
                origin + 30,
                latest=120,
            )
        )

        self.assertEqual(
            result["events"][0]["severity"],
            "critical",
        )

    def test_resource_limit_mismatch_is_unknown(self):

        value = sample()

        value["gauges"]["maxclients"] = 10000

        result = self.step(value)

        self.assertEqual(
            result["resource_states"][
                "redis_connections"
            ],
            "unknown",
        )

        self.assertEqual(
            result["limit_mismatches"],
            ["redis_connections"],
        )

    def test_corrupt_state_generates_warning(self):

        result = self.step(
            sample(),
            state_status="corrupt_reinitialized",
        )

        self.assertEqual(
            result["events"][0]["rule"],
            "corrupt_reinitialized",
        )

        self.assertEqual(
            result["events"][0]["severity"],
            "warning",
        )

    def test_state_failures_are_classified(self):

        for code, severity in (
            ("state_busy", "warning"),
            ("unsafe_state", "critical"),
            ("state_io_failed", "critical"),
            ("state_processing_failed", "critical"),
            ("invalid_policy", "critical"),
        ):

            with self.subTest(code=code):

                result = self.engine.evaluate(
                    None,
                    {
                        "state_status": "error",
                        "error_code": code,
                    },
                )

                self.assertEqual(
                    result["events"][0]["severity"],
                    severity,
                )

                self.assertEqual(
                    result["availability_state"],
                    "unknown",
                )

    def test_invalid_input_does_not_leak(self):

        marker = "QA_SYNTHETIC_ALERT_SECRET"

        value = sample()

        value["unexpected"] = marker

        result = self.step(value)

        self.assertEqual(result["status"], "invalid")

        self.assertNotIn(
            marker,
            serialize(result),
        )

        result = self.engine.evaluate(
            None,
            {
                "state_status": "error",
                "error_code": marker,
            },
        )

        self.assertNotIn(marker, serialize(result))

    def test_ping_rtt_confirmation(self):

        for seconds in (0, 30):

            value = sample(seconds)

            value["availability"]["ping_rtt_ms"] = 220

            result = self.step(value)

        self.assertEqual(
            self.resource_events(
                result, "ping_rtt_ms"
            )[0]["severity"],
            "critical",
        )

    def test_timestamp_collision_is_not_evaluated(self):

        self.step(sample())

        result = self.step(
            sample(0, rejected=1)
        )

        self.assertEqual(
            result["events"][0]["rule"],
            "timestamp_collision",
        )

        self.assertEqual(
            result["resource_states"][
                "redis_memory"
            ],
            "unknown",
        )

        self.assertFalse(any(
            event["kind"] == "counter"
            for event in result["events"]
        ))

    def test_invalid_policy_rejected(self):

        policy = copy.deepcopy(POLICY)

        policy["utilization"][
            "warning_percent"
        ] = 95

        with self.assertRaises(ValueError):
            AlertEngine(policy)

    def test_all_counter_rules_follow_policy(self):

        for name, rule in POLICY[
            "counter_events"
        ].items():

            with self.subTest(rule=name):

                engine = AlertEngine(POLICY)
                delta = DeltaProcessor()

                def invoke(value):

                    return engine.evaluate(
                        value,
                        {
                            "state_status": "restored",
                            "result": delta.process(value),
                        },
                    )

                invoke(sample())

                value = sample(30)

                value["counters"][name] = (
                    rule["critical_delta"]
                )

                result = invoke(value)

                self.assertEqual(
                    len(result["events"]), 1
                )

                self.assertEqual(
                    result["events"][0]["rule"],
                    name,
                )

                self.assertEqual(
                    result["events"][0]["severity"],
                    "critical",
                )


if __name__ == "__main__":
    unittest.main()
