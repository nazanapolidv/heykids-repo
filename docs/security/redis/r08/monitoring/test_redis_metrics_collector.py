import copy
import hashlib
import json
import unittest

from redis_metrics_collector import (
    GAUGES,
    COUNTERS,
    collect,
    safe_collect,
    serialize,
)


CANARY = "QA_SYNTHETIC_SENSITIVE_MARKER"

RUN_ID = "a" * 40


class FakeRedis:

    def __init__(self):

        self.calls = []

        self.sections = {
            "server": {
                "run_id": RUN_ID,
                "uptime_in_seconds": 10,
            },
            "clients": {},
            "memory": {},
            "stats": {},
            "cpu": {},
            "commandstats": {},
            "latencystats": {},
            "errorstats": {},
        }

        for specification in (GAUGES, COUNTERS):
            for section, names in specification.items():
                for name in names:
                    self.sections[section][name] = 1

        self.sections["memory"]["maxmemory"] = (
            256 * 1024 * 1024
        )

        self.sections["clients"]["maxclients"] = 256

        self.sections["commandstats"] = {
            "cmdstat_eval": {
                "calls": 2,
                "usec": 100,
                "unknown_field": CANARY,
            },
            "cmdstat_" + CANARY: {
                "calls": 10,
                "usec": 100,
            },
        }

        self.sections["latencystats"] = {
            "latency_percentiles_usec_eval": {
                "p50": 10.0,
                "p99": 50.0,
                "p99.9": 60.0,
            },
        }

        self.events = [
            ["command", 1700000000, 72, 72],
            [CANARY, 1700000000, 80, 90],
        ]

        self.server_reads = 0
        self.restart = False
        self.uptime_reset = False
        self.ping_ok = True
        self.connection_failure = False

    def ping(self):

        self.calls.append(("PING",))

        if self.connection_failure:
            raise RuntimeError(CANARY)

        return self.ping_ok

    def info(self, section):

        self.calls.append(("INFO", section))

        result = copy.deepcopy(
            self.sections[section]
        )

        if section == "server":

            self.server_reads += 1

            if self.server_reads > 1:

                if self.restart:
                    result["run_id"] = "b" * 40

                if self.uptime_reset:
                    result["uptime_in_seconds"] = 1

        return result

    def execute_command(self, *args):

        self.calls.append(args)

        if args != ("LATENCY", "LATEST"):
            raise AssertionError(
                "Unexpected command"
            )

        return copy.deepcopy(self.events)


class CollectorTests(unittest.TestCase):

    def setUp(self):
        self.client = FakeRedis()

    def test_valid_sample(self):

        sample = collect(self.client)

        self.assertEqual(
            set(sample),
            {
                "schema_version",
                "collected_at",
                "status",
                "redis_epoch",
                "availability",
                "gauges",
                "counters",
                "commandstats",
                "latency_percentiles_us",
                "latency_events",
            },
        )

        self.assertEqual(sample["status"], "ok")

        self.assertEqual(
            sample["redis_epoch"],
            hashlib.sha256(
                RUN_ID.encode()
            ).hexdigest(),
        )

        self.assertTrue(sample["availability"]["ping"])

    def test_command_allowlist(self):

        collect(self.client)

        self.assertEqual(
            self.client.calls,
            [
                ("PING",),
                ("INFO", "server"),
                ("INFO", "clients"),
                ("INFO", "memory"),
                ("INFO", "stats"),
                ("INFO", "cpu"),
                ("INFO", "commandstats"),
                ("INFO", "latencystats"),
                ("INFO", "errorstats"),
                ("LATENCY", "LATEST"),
                ("INFO", "server"),
            ],
        )

    def test_unknown_fields_never_exported(self):

        self.client.sections["server"]["unexpected"] = (
            CANARY
        )

        self.client.sections["memory"]["secret"] = (
            CANARY
        )

        encoded = serialize(collect(self.client))

        self.assertNotIn(CANARY, encoded)
        self.assertNotIn(RUN_ID, encoded)
        self.assertNotIn("unknown_field", encoded)

    def test_json_is_strict_and_roundtrips(self):

        sample = collect(self.client)

        self.assertEqual(
            json.loads(serialize(sample)),
            sample,
        )

    def test_missing_required_metric(self):

        del self.client.sections["memory"]["used_memory"]

        sample = safe_collect(self.client)

        self.assertEqual(sample["status"], "error")

        self.assertEqual(
            sample["error_code"],
            "invalid_metrics",
        )

        self.assertNotIn("gauges", sample)

    def test_invalid_numeric_values(self):

        for invalid in (
            True,
            -1,
            "100",
            float("nan"),
            float("inf"),
        ):

            with self.subTest(invalid_type=type(invalid)):

                self.client.sections["memory"][
                    "used_memory"
                ] = invalid

                sample = safe_collect(self.client)

                self.assertEqual(
                    sample["error_code"],
                    "invalid_metrics",
                )

    def test_oom_counter(self):

        sample = collect(self.client)

        self.assertEqual(
            sample["counters"]["oom_errors"], 0
        )

        self.client.sections["errorstats"][
            "errorstat_OOM"
        ] = {"count": 7}

        sample = collect(self.client)

        self.assertEqual(
            sample["counters"]["oom_errors"], 7
        )

    def test_invalid_percentile_order(self):

        self.client.sections["latencystats"][
            "latency_percentiles_usec_eval"
        ]["p50"] = 1000

        sample = safe_collect(self.client)

        self.assertEqual(
            sample["error_code"], "invalid_metrics"
        )

    def test_latency_events_are_allowlisted(self):

        sample = collect(self.client)

        self.assertEqual(
            sample["latency_events"],
            [{
                "event": "command",
                "timestamp_unix": 1700000000,
                "latest_ms": 72,
                "maximum_ms": 72,
            }],
        )

    def test_restart_during_collection(self):

        self.client.restart = True

        sample = safe_collect(self.client)

        self.assertEqual(
            sample["error_code"], "epoch_changed"
        )

        self.assertNotIn("counters", sample)

    def test_uptime_regression(self):

        self.client.uptime_reset = True

        sample = safe_collect(self.client)

        self.assertEqual(
            sample["error_code"], "epoch_changed"
        )

    def test_failures_do_not_export_exceptions(self):

        self.client.connection_failure = True

        sample = safe_collect(self.client)

        self.assertEqual(
            sample["error_code"], "collection_failed"
        )

        self.assertNotIn(CANARY, serialize(sample))

        self.assertEqual(
            set(sample),
            {
                "schema_version",
                "collected_at",
                "status",
                "error_code",
            },
        )

        self.client.connection_failure = False
        self.client.ping_ok = False

        sample = safe_collect(self.client)

        self.assertEqual(
            sample["error_code"], "ping_failed"
        )


if __name__ == "__main__":
    unittest.main()
