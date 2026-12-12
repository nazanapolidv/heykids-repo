import json
import os
import stat
import subprocess
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

import redis_monitor_orchestration as ops

from test_redis_metrics_delta import (
    sample,
    error,
)

from test_redis_host_supervisor import (
    ROOT,
    host,
    failed_host,
    heartbeat,
    timestamp,
)


POLICY_PATH = ROOT / (
    "redis-r08-alert-policy-v1.json"
)

CANARY = "QA_SYNTHETIC_ORCHESTRATION_SECRET"

CID = "a" * 64


def collected(value, code=0):

    return subprocess.CompletedProcess(
        args=[],

        returncode=code,

        stdout=(
            json.dumps(value).encode()
            + b"\n"
        ),

        stderr=b"",
    )


def runner(code=0, diagnostic_code=None):

    stderr = b""

    if diagnostic_code:

        stderr = json.dumps({
            "runner_schema_version": "1.0",
            "status": "error",
            "error_code": diagnostic_code,
        }).encode() + b"\n"

    return subprocess.CompletedProcess(
        args=[],
        returncode=code,
        stdout=None,
        stderr=stderr,
    )


class OrchestrationTests(unittest.TestCase):

    def setUp(self):

        temporary = tempfile.TemporaryDirectory()

        self.addCleanup(temporary.cleanup)

        self.root = Path(temporary.name)

        self.redis_state = self.root / "redis-state"

        self.supervisor_state = (
            self.root / "supervisor-state"
        )

        self.heartbeat_dir = (
            self.root / "heartbeat"
        )

        self.host_dir = self.root / "host"

        for path in (
            self.redis_state,
            self.supervisor_state,
        ):

            path.mkdir(mode=0o700)

        for path in (
            self.heartbeat_dir,
            self.host_dir,
        ):

            path.mkdir(mode=0o750)

            path.chmod(0o2750)

        self.uid = os.geteuid()

        self.received = []

        diagnostics = patch.object(
            ops,
            "diagnostic",
        )

        self.diag = diagnostics.start()

        self.addCleanup(diagnostics.stop)

    def write_heartbeat(self, value):

        with ops.producer_lock(
            self.heartbeat_dir
        ) as fd:

            ops.write_mailbox(
                fd,
                ops.HEARTBEAT_NAME,
                value,
            )

    def read_heartbeat(self):

        return ops.read_mailbox(
            self.heartbeat_dir,
            ops.HEARTBEAT_NAME,
            self.uid,
        )

    def write_host(self, value):

        with ops.producer_lock(
            self.host_dir
        ) as fd:

            ops.write_mailbox(
                fd,
                ops.HOST_SAMPLE_NAME,
                value,
            )

    def redis(self):

        return ops.redis_cycle(
            self.redis_state,
            POLICY_PATH,
            self.heartbeat_dir,
        )

    def publisher(self, event):

        self.received.append(event)

        return True

    def supervisor(self, seconds):

        with patch.object(
            ops,
            "now",
            return_value=timestamp(seconds),
        ):

            return ops.supervisor_cycle(
                self.supervisor_state,

                POLICY_PATH,

                self.heartbeat_dir,
                self.uid,

                self.host_dir,
                self.uid,

                publish=self.publisher,
            )

    def test_mailbox_roundtrip_and_permissions(self):

        self.assertIsNone(
            self.read_heartbeat()
        )

        value = heartbeat(0)

        self.write_heartbeat(value)

        self.assertEqual(
            self.read_heartbeat(),
            value,
        )

        path = (
            self.heartbeat_dir
            / ops.HEARTBEAT_NAME
        )

        self.assertEqual(
            stat.S_IMODE(path.stat().st_mode),
            0o640,
        )

        self.assertEqual(
            path.stat().st_gid,
            self.heartbeat_dir.stat().st_gid,
        )

        self.assertEqual(
            path.stat().st_uid,
            self.uid,
        )

        self.assertEqual(
            stat.S_IMODE(
                self.heartbeat_dir.stat().st_mode
            ),
            0o2750,
        )

    def test_wrong_owner_and_unsafe_directory(self):

        self.write_heartbeat(
            heartbeat(0)
        )

        with self.assertRaises(Exception):

            ops.read_mailbox(
                self.heartbeat_dir,
                ops.HEARTBEAT_NAME,
                self.uid + 1,
            )

        self.heartbeat_dir.chmod(0o777)

        try:

            with self.assertRaises(Exception):
                self.read_heartbeat()

        finally:

            self.heartbeat_dir.chmod(0o2750)

    def test_symlink_is_rejected(self):

        target = self.root / "target"

        target.write_text(CANARY)

        path = (
            self.heartbeat_dir
            / ops.HEARTBEAT_NAME
        )

        path.symlink_to(target)

        with self.assertRaises(Exception):
            self.read_heartbeat()

        with self.assertRaises(Exception):

            self.write_heartbeat(
                heartbeat(0)
            )

        self.assertTrue(path.is_symlink())

        self.assertEqual(
            target.read_text(),
            CANARY,
        )

    def test_concurrent_producer_rejected(self):

        with ops.producer_lock(
            self.heartbeat_dir
        ):

            with self.assertRaises(
                ops.ProducerBusy
            ):

                with ops.producer_lock(
                    self.heartbeat_dir
                ):
                    self.fail()

    def test_invalid_schema_preserves_mailbox(self):

        self.write_heartbeat(
            heartbeat(0)
        )

        invalid = heartbeat(30)

        invalid["unexpected"] = CANARY

        with self.assertRaises(Exception):

            self.write_heartbeat(invalid)

        self.assertEqual(
            self.read_heartbeat(),
            heartbeat(0),
        )

    def test_pre_replace_failure_preserves_mailbox(self):

        self.write_heartbeat(
            heartbeat(0)
        )

        with patch.object(
            ops.os,
            "replace",
            side_effect=OSError(CANARY),
        ):

            with self.assertRaises(OSError):

                self.write_heartbeat(
                    heartbeat(30)
                )

        self.assertEqual(
            self.read_heartbeat(),
            heartbeat(0),
        )

        self.assertFalse(
            list(
                self.heartbeat_dir.glob(
                    ".mailbox-*.tmp"
                )
            )
        )

    def test_redis_success_updates_heartbeat(self):

        value = sample()

        with patch.object(
            ops,
            "now",
            return_value=value["collected_at"],
        ), patch.object(
            ops,
            "run_child",
            side_effect=[
                collected(value),
                runner(),
            ],
        ) as execute:

            self.assertEqual(
                self.redis(), 0
            )

        self.assertEqual(
            self.read_heartbeat(),
            heartbeat(0, 0),
        )

        self.assertEqual(
            execute.call_count, 2
        )

        self.assertFalse(
            execute.call_args.kwargs[
                "capture_stdout"
            ]
        )

    def test_redis_collection_error_updates_heartbeat(self):

        value = error(30)

        with patch.object(
            ops,
            "now",
            return_value=timestamp(30),
        ), patch.object(
            ops,
            "run_child",
            side_effect=[
                collected(value, 1),

                runner(
                    2,
                    "collection_error",
                ),
            ],
        ):

            self.assertEqual(
                self.redis(), 2
            )

        self.assertEqual(
            self.read_heartbeat(),
            heartbeat(30, 2),
        )

    def test_collector_timeout_updates_failure_heartbeat(self):

        with patch.object(
            ops,
            "now",
            return_value=timestamp(30),
        ), patch.object(
            ops,
            "run_child",
            side_effect=subprocess.TimeoutExpired(
                cmd=CANARY,
                timeout=12,
            ),
        ):

            self.assertEqual(
                self.redis(), 1
            )

        self.assertEqual(
            self.read_heartbeat(),
            heartbeat(30, 1),
        )

        self.diag.assert_called_with(
            "redis",
            "collector_timeout",
        )

        self.assertNotIn(
            CANARY,
            repr(self.diag.call_args_list),
        )

    def test_runner_error_updates_failure_heartbeat(self):

        with patch.object(
            ops,
            "now",
            return_value=timestamp(30),
        ), patch.object(
            ops,
            "run_child",
            side_effect=[
                collected(sample(30)),

                runner(
                    1,
                    "state_corrupt",
                ),
            ],
        ):

            self.assertEqual(
                self.redis(), 1
            )

        self.assertEqual(
            self.read_heartbeat(),
            heartbeat(30, 1),
        )

        self.diag.assert_called_with(
            "redis",
            "runner_state_corrupt",
        )

    def test_host_success_and_collection_error(self):

        for seconds, value, child_code, expected in (
            (0, host(0), 0, 0),
            (30, failed_host(30), 1, 2),
        ):

            with patch.object(
                ops,
                "now",
                return_value=timestamp(seconds),
            ), patch.object(
                ops,
                "run_child",
                return_value=collected(
                    value,
                    child_code,
                ),
            ):

                result = ops.host_cycle(
                    CID,
                    self.host_dir,
                )

                self.assertEqual(
                    result,
                    expected,
                )

            observed = ops.read_mailbox(
                self.host_dir,
                ops.HOST_SAMPLE_NAME,
                self.uid,
            )

            self.assertEqual(
                observed,
                value,
            )

    def test_supervisor_staleness_and_recovery(self):

        self.write_heartbeat(
            heartbeat(0)
        )

        for seconds in (0, 90, 91, 120):

            self.write_host(
                host(seconds)
            )

            self.assertEqual(
                self.supervisor(seconds),
                0,
            )

        events = [
            entry["event"]["severity"]
            for entry in self.received

            if entry["event"]["rule"]
            == "monitoring_progress"
        ]

        self.assertEqual(
            events,
            ["critical"],
        )

        self.write_heartbeat(
            heartbeat(150)
        )

        self.write_host(
            host(150)
        )

        self.assertEqual(
            self.supervisor(150),
            0,
        )

        self.assertEqual(
            self.received[-1]["event"]["rule"],
            "monitoring_progress",
        )

        self.assertEqual(
            self.received[-1]["event"]["severity"],
            "recovery",
        )

    def test_corrupt_heartbeat_generates_safe_alert(self):

        self.write_heartbeat(
            heartbeat(0)
        )

        self.write_host(
            host(0)
        )

        path = (
            self.heartbeat_dir
            / ops.HEARTBEAT_NAME
        )

        path.write_text(CANARY)

        result = self.supervisor(0)

        self.assertEqual(result, 1)

        events = [
            entry["event"]
            for entry in self.received

            if entry["event"]["rule"]
            == "monitoring_progress"
        ]

        self.assertEqual(len(events), 1)

        self.assertEqual(
            events[0]["severity"],
            "critical",
        )

        self.assertNotIn(
            CANARY,
            json.dumps(self.received),
        )

        self.assertNotIn(
            CANARY,
            repr(self.diag.call_args_list),
        )

        self.assertEqual(
            path.read_text(),
            CANARY,
        )

    def test_real_runner_integration(self):

        original_run = ops.run_child

        def execute(script, *args, **kwargs):

            if script == ops.REDIS_COLLECTOR:

                return collected(sample())

            return original_run(
                script,
                *args,
                **kwargs,
            )

        with patch.object(
            ops,
            "now",
            return_value=timestamp(0),
        ), patch.object(
            ops,
            "run_child",
            side_effect=execute,
        ):

            self.assertEqual(
                self.redis(), 0
            )

        self.assertTrue(
            (
                self.redis_state
                / "monitor-state.json"
            ).is_file()
        )

        self.assertEqual(
            self.read_heartbeat(),
            heartbeat(0, 0),
        )


if __name__ == "__main__":
    unittest.main()
