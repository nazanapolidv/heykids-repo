import copy
import json
import unittest

from datetime import datetime, timedelta, timezone
from pathlib import Path

from redis_metrics_alerts import load_policy

from redis_host_supervisor import Supervisor

from redis_host_metrics_collector import serialize


ROOT = Path(__file__).resolve().parent

POLICY = load_policy(
    ROOT / "redis-r08-alert-policy-v1.json"
)

ORIGIN = datetime(
    2026, 1, 1,
    tzinfo=timezone.utc,
)

MIB = 1024 * 1024
LIMIT = 512 * MIB

CANARY = "QA_SYNTHETIC_SUPERVISOR_SECRET"


def timestamp(seconds):

    return (
        (ORIGIN + timedelta(seconds=seconds))
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def host(seconds=0, percent=10):

    return {
        "host_schema_version": "1.0",
        "collected_at": timestamp(seconds),
        "status": "ok",
        "container_state": "running",
        "container_epoch": "a" * 64,
        "restart_count": 0,
        "oom_killed": False,
        "configured_memory_bytes": LIMIT,
        "memory_limit_matches_configuration": True,

        "metrics": {
            "memory_current_bytes":
                LIMIT * percent // 100,

            "memory_limit_bytes": LIMIT,
            "memory_max_events": 0,
            "oom_events": 0,
            "oom_kill_events": 0,
        },
    }


def failed_host(seconds):

    return {
        "host_schema_version": "1.0",
        "collected_at": timestamp(seconds),
        "status": "error",
        "error_code": "host_collection_failed",
    }


def heartbeat(seconds, code=0):

    return {
        "heartbeat_schema_version": "1.0",
        "completed_at": timestamp(seconds),
        "runner_exit_code": code,
    }


def matching(result, rule):

    return [
        event
        for event in result["events"]
        if event["rule"] == rule
    ]


class SupervisorTests(unittest.TestCase):

    def setUp(self):

        self.supervisor = Supervisor(POLICY)

    def step(
        self,
        seconds,
        value=None,
        code=0,
    ):

        if value is None:
            value = host(seconds)

        result = self.supervisor.evaluate(
            value,
            heartbeat(seconds, code),
            timestamp(seconds),
        )

        self.assertEqual(
            result["status"], "evaluated"
        )

        return result

    def test_initial_normal_observation(self):

        result = self.step(0)

        self.assertEqual(result["events"], [])

        self.assertTrue(all(
            value == "normal"
            for value in result[
                "resource_states"
            ].values()
        ))

    def test_memory_warning_confirmation(self):

        for seconds in (0, 30, 60):

            result = self.step(
                seconds,
                host(seconds, 71),
            )

            events = matching(
                result, "docker_memory"
            )

            self.assertEqual(
                len(events),
                int(seconds == 60),
            )

        self.assertEqual(
            events[0]["severity"], "warning"
        )

        repeated = self.step(
            90, host(90, 71)
        )

        self.assertEqual(
            matching(repeated, "docker_memory"),
            [],
        )

    def test_memory_critical_hysteresis_and_recovery(self):

        for seconds, percent, expected in (
            (0, 86, "normal"),
            (30, 86, "critical"),
            (60, 80, "critical"),
            (90, 75, "critical"),
            (120, 75, "warning"),
            (150, 60, "warning"),
            (180, 60, "normal"),
        ):

            result = self.step(
                seconds,
                host(seconds, percent),
            )

            self.assertEqual(
                result["resource_states"][
                    "docker_memory"
                ],
                expected,
            )

        self.assertEqual(
            matching(
                result, "docker_memory"
            )[0]["severity"],
            "recovery",
        )

    def test_gap_breaks_confirmation(self):

        for seconds in (0, 30, 90, 120):

            result = self.step(
                seconds,
                host(seconds, 71),
            )

            self.assertFalse(
                matching(result, "docker_memory")
            )

        result = self.step(
            150, host(150, 71)
        )

        self.assertEqual(
            matching(
                result, "docker_memory"
            )[0]["severity"],
            "warning",
        )

    def test_duplicate_and_out_of_order(self):

        initial = host(0, 71)

        self.step(0, initial)

        duplicate = self.step(10, initial)

        self.assertFalse(
            matching(duplicate, "docker_memory")
        )

        self.step(30, host(30, 71))

        older = self.step(40, host(10, 71))

        self.assertFalse(
            matching(older, "docker_memory")
        )

        final = self.step(60, host(60, 71))

        self.assertEqual(
            len(matching(final, "docker_memory")),
            1,
        )

    def test_stopped_container_unknown_memory(self):

        self.step(0)

        stopped = host(30)

        stopped.update({
            "container_state": "exited",
            "metrics": None,

            "memory_limit_matches_configuration":
                None,
        })

        result = self.step(30, stopped)

        self.assertEqual(
            result["resource_states"][
                "docker_memory"
            ],
            "unknown",
        )

        self.assertEqual(
            matching(
                result, "container_availability"
            )[0]["severity"],
            "critical",
        )

    def test_restart_rebaselines_counters(self):

        old = host(0)

        old["metrics"]["oom_kill_events"] = 10

        self.step(0, old)

        new = host(30)

        new["container_epoch"] = "b" * 64
        new["restart_count"] = 1

        result = self.step(30, new)

        self.assertEqual(
            len(matching(
                result, "docker_container_restart"
            )),
            1,
        )

        self.assertFalse(
            matching(result, "docker_oom_kill")
        )

        self.assertFalse(
            matching(
                result, "host_counter_discontinuity"
            )
        )

    def test_oom_kill_delta_and_deduplication(self):

        self.step(0)

        value = host(30)

        value["metrics"]["oom_events"] = 2
        value["metrics"]["oom_kill_events"] = 1

        result = self.step(30, value)

        event = matching(
            result, "docker_oom_kill"
        )[0]

        self.assertEqual(
            event["severity"], "critical"
        )

        self.assertEqual(event["value"], 1)

        self.assertFalse(
            matching(result, "docker_oom_pressure")
        )

        repeated = self.step(40, value)

        self.assertFalse(
            matching(repeated, "docker_oom_kill")
        )

    def test_oom_pressure_without_kill(self):

        self.step(0)

        value = host(30)

        value["metrics"]["oom_events"] = 2

        result = self.step(30, value)

        self.assertEqual(
            matching(
                result, "docker_oom_pressure"
            )[0]["severity"],
            "critical",
        )

    def test_oom_flag_is_not_repeated(self):

        for seconds in (0, 30):

            value = host(seconds)

            value.update({
                "container_state": "exited",
                "oom_killed": True,
                "metrics": None,

                "memory_limit_matches_configuration":
                    None,
            })

            result = self.step(seconds, value)

            self.assertEqual(
                len(matching(
                    result, "docker_oom_kill"
                )),
                int(seconds == 0),
            )

    def test_counter_regression(self):

        initial = host(0)

        initial["metrics"]["oom_events"] = 5

        self.step(0, initial)

        result = self.step(30)

        self.assertEqual(
            len(matching(
                result, "host_counter_discontinuity"
            )),
            1,
        )

        self.assertFalse(
            matching(result, "docker_oom_pressure")
        )

    def test_excessive_counter_interval(self):

        self.step(0)

        value = host(91)

        value["metrics"]["oom_kill_events"] = 2

        result = self.step(91, value)

        self.assertEqual(
            len(matching(
                result, "host_comparison_gap"
            )),
            1,
        )

        self.assertFalse(
            matching(result, "docker_oom_kill")
        )

    def test_memory_limit_mismatch(self):

        value = host(0)

        value["metrics"]["memory_limit_bytes"] = (
            256 * MIB
        )

        value[
            "memory_limit_matches_configuration"
        ] = False

        result = self.step(0, value)

        self.assertEqual(
            result["resource_states"][
                "docker_memory"
            ],
            "unknown",
        )

        self.assertEqual(
            matching(
                result, "docker_memory_limit"
            )[0]["severity"],
            "warning",
        )

    def test_host_collection_failure_and_recovery(self):

        for seconds, value, expected in (
            (0, failed_host(0), "warning"),
            (30, failed_host(30), "critical"),
            (60, host(60), "critical"),
            (90, host(90), "normal"),
        ):

            result = self.step(seconds, value)

            self.assertEqual(
                result["resource_states"][
                    "host_collection"
                ],
                expected,
            )

        self.assertEqual(
            matching(
                result, "host_collection"
            )[0]["severity"],
            "recovery",
        )

    def test_missing_heartbeat_boundary(self):

        for seconds, expected in (
            (0, "unknown"),
            (90, "unknown"),
            (91, "critical"),
            (120, "critical"),
        ):

            result = self.supervisor.evaluate(
                host(seconds),
                None,
                timestamp(seconds),
            )

            self.assertEqual(
                result["resource_states"][
                    "monitoring_progress"
                ],
                expected,
            )

            self.assertEqual(
                len(matching(
                    result, "monitoring_progress"
                )),
                int(seconds == 91),
            )

        recovered = self.step(150)

        self.assertEqual(
            matching(
                recovered, "monitoring_progress"
            )[0]["severity"],
            "recovery",
        )

    def test_runner_exit_code_semantics(self):

        failed = self.step(0, code=1)

        self.assertEqual(
            failed["resource_states"][
                "monitoring_integration"
            ],
            "critical",
        )

        self.assertEqual(
            failed["resource_states"][
                "monitoring_progress"
            ],
            "normal",
        )

        processed = self.step(30, code=2)

        self.assertEqual(
            processed["resource_states"][
                "monitoring_integration"
            ],
            "normal",
        )

        self.assertEqual(
            matching(
                processed,
                "monitoring_integration",
            )[0]["severity"],
            "recovery",
        )

    def test_stale_future_and_invalid_input(self):

        self.step(0)

        stale = self.supervisor.evaluate(
            host(0),
            heartbeat(0),
            timestamp(91),
        )

        self.assertEqual(
            stale["resource_states"][
                "host_collection"
            ],
            "critical",
        )

        self.assertEqual(
            stale["resource_states"][
                "monitoring_progress"
            ],
            "critical",
        )

        invalid = host(120)

        invalid["unexpected"] = CANARY

        result = self.supervisor.evaluate(
            invalid,
            heartbeat(150),
            timestamp(120),
        )

        self.assertEqual(
            result["resource_states"][
                "docker_memory"
            ],
            "unknown",
        )

        self.assertNotIn(
            CANARY, serialize(result)
        )

        previous = self.supervisor.evaluate(
            host(90),
            heartbeat(90),
            timestamp(90),
        )

        self.assertEqual(
            previous["error_code"],
            "invalid_supervisor_clock",
        )

    def test_real_host_samples_replay(self):

        path = ROOT / (
            "redis-r08-host-collector-samples.json"
        )

        original = path.read_bytes()

        samples = json.loads(original)

        for index, name in enumerate(
            ("running", "stopped", "invalid_target")
        ):

            seconds = index * 30

            value = copy.deepcopy(samples[name])

            value["collected_at"] = timestamp(
                seconds
            )

            result = self.step(seconds, value)

            if name == "running":

                self.assertEqual(
                    result["resource_states"][
                        "docker_memory"
                    ],
                    "normal",
                )

            elif name == "stopped":

                self.assertEqual(
                    result["resource_states"][
                        "docker_memory"
                    ],
                    "unknown",
                )

                self.assertEqual(
                    result["resource_states"][
                        "container_availability"
                    ],
                    "critical",
                )

            else:

                self.assertEqual(
                    result["resource_states"][
                        "host_collection"
                    ],
                    "warning",
                )

        self.assertEqual(
            path.read_bytes(), original
        )


if __name__ == "__main__":
    unittest.main()
