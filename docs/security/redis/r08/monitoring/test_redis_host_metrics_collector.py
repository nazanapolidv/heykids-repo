import copy
import tempfile
import unittest

from pathlib import Path
from unittest.mock import Mock, patch

from redis_host_metrics_collector import (
    collect,
    parse_inspect,
    parse_memory_events,
    read_cgroup,
    serialize,
)

CID = "a" * 64

CANARY = "QA_SYNTHETIC_HOST_SECRET"

MIB = 1024 * 1024


def inspection():

    return {
        "container_id": CID,
        "state": "running",
        "pid": 12345,
        "started_at": "2026-01-01T00:00:00Z",
        "oom_killed": False,
        "restart_count": 0,
        "configured_memory_bytes": 512 * MIB,
    }


def metrics():

    return {
        "memory_current_bytes": 8 * MIB,
        "memory_limit_bytes": 512 * MIB,
        "memory_max_events": 0,
        "oom_events": 0,
        "oom_kill_events": 0,
    }


class HostCollectorTests(unittest.TestCase):

    def test_inspect_parser(self):

        raw = (
            f"{CID}|running|12345|"
            "2026-01-01T00:00:00Z|"
            "false|0|536870912"
        )

        self.assertEqual(
            parse_inspect(raw, CID),
            inspection(),
        )

    def test_running_sample(self):

        result = collect(
            CID,
            inspect=lambda _: inspection(),
            read=lambda *_: metrics(),
        )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["metrics"], metrics())

        self.assertTrue(
            result["memory_limit_matches_configuration"]
        )

        self.assertNotIn(CID, serialize(result))
        self.assertNotIn("12345", serialize(result))

    def test_stopped_container_has_unknown_metrics(self):

        value = inspection()

        value.update({
            "state": "exited",
            "pid": 0,
            "oom_killed": True,
        })

        reader = Mock()

        result = collect(
            CID,
            inspect=lambda _: copy.deepcopy(value),
            read=reader,
        )

        reader.assert_not_called()

        self.assertEqual(result["status"], "ok")
        self.assertIsNone(result["metrics"])
        self.assertTrue(result["oom_killed"])

    def test_container_change_rejected(self):

        before = inspection()
        after = copy.deepcopy(before)

        after["restart_count"] = 1

        result = collect(
            CID,
            inspect=Mock(side_effect=[before, after]),
            read=lambda *_: metrics(),
        )

        self.assertEqual(result["status"], "error")
        self.assertNotIn("metrics", result)

    def test_limit_mismatch_reported(self):

        observed = metrics()

        observed["memory_limit_bytes"] = 256 * MIB

        result = collect(
            CID,
            inspect=lambda _: inspection(),
            read=lambda *_: observed,
        )

        self.assertEqual(result["status"], "ok")

        self.assertFalse(
            result["memory_limit_matches_configuration"]
        )

    def test_invalid_target_never_inspected(self):

        inspector = Mock()

        result = collect(
            CANARY,
            inspect=inspector,
        )

        inspector.assert_not_called()

        self.assertEqual(result["status"], "error")
        self.assertNotIn(CANARY, serialize(result))

    def test_collection_error_is_sanitized(self):

        result = collect(
            CID,
            inspect=Mock(
                side_effect=RuntimeError(CANARY)
            ),
        )

        self.assertEqual(result["status"], "error")
        self.assertNotIn(CANARY, serialize(result))
        self.assertNotIn(CID, serialize(result))

    def test_cgroup_numeric_and_event_contract(self):

        with tempfile.TemporaryDirectory() as directory:

            path = Path(directory)

            (path / "memory.current").write_text(
                "8388608\n"
            )

            (path / "memory.max").write_text(
                "536870912\n"
            )

            (path / "memory.events").write_text(
                "low 0\n"
                "high 0\n"
                "max 4\n"
                "oom 2\n"
                "oom_kill 1\n"
                "oom_group_kill 0\n"
            )

            with patch(
                "redis_host_metrics_collector.resolve_cgroup",
                return_value=path,
            ):

                result = read_cgroup(12345, CID)

                self.assertEqual(
                    result["memory_current_bytes"],
                    8 * MIB,
                )

                self.assertEqual(
                    result["memory_limit_bytes"],
                    512 * MIB,
                )

                self.assertEqual(
                    result["memory_max_events"], 4
                )

                self.assertEqual(
                    result["oom_events"], 2
                )

                self.assertEqual(
                    result["oom_kill_events"], 1
                )

                (path / "memory.max").write_text(
                    "max\n"
                )

                self.assertIsNone(
                    read_cgroup(12345, CID)[
                        "memory_limit_bytes"
                    ]
                )

            for invalid in (
                "max 0\noom 0\n",
                "max -1\noom 0\noom_kill 0\n",
                "max 0\nmax 1\noom 0\noom_kill 0\n",
            ):

                with self.subTest(value=invalid):
                    with self.assertRaises(Exception):
                        parse_memory_events(invalid)


if __name__ == "__main__":
    unittest.main()
