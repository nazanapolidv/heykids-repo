import copy
import fcntl
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from redis_host_supervisor_state import (
    STATE_NAME,
    cycle,
    digest,
)

from test_redis_host_supervisor import (
    ROOT,
    POLICY,
    host,
    heartbeat,
    timestamp,
)


CANARY = "QA_SYNTHETIC_SUPERVISOR_STATE_SECRET"


class SupervisorStateTests(unittest.TestCase):

    def setUp(self):

        temporary = tempfile.TemporaryDirectory()

        self.addCleanup(temporary.cleanup)

        self.root = Path(temporary.name)

        self.root.chmod(0o700)

        self.state = self.root / STATE_NAME

        self.policy = copy.deepcopy(POLICY)

        self.received = []

    def publisher(self, entry):

        self.received.append(entry)

        return True

    def run_cycle(
        self,
        seconds,
        value=None,
        code=0,
        publish=None,
    ):

        return cycle(
            self.root,
            self.policy,

            host(seconds)
            if value is None
            else value,

            heartbeat(seconds, code),

            timestamp(seconds),

            self.publisher
            if publish is None
            else publish,
        )

    def step(
        self,
        seconds,
        value=None,
        code=0,
    ):

        result = self.run_cycle(
            seconds,
            value,
            code,
        )

        self.assertEqual(
            result["status"], "ok", result
        )

        return result

    def event_rules(self):

        return [
            entry["event"]["rule"]
            for entry in self.received
        ]

    def test_warning_across_independent_processes(self):

        program = """
import json
import sys

from redis_host_supervisor_state import cycle

from test_redis_host_supervisor import (
    POLICY,
    host,
    heartbeat,
    timestamp,
)

seconds = int(sys.argv[2])

events = []

def publish(entry):
    events.append(entry)
    return True

result = cycle(
    sys.argv[1],
    POLICY,
    host(seconds, 71),
    heartbeat(seconds),
    timestamp(seconds),
    publish,
)

print(json.dumps({
    "result": result,
    "events": events,
}))
"""

        for seconds in (0, 30, 60):

            completed = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    program,
                    str(self.root),
                    str(seconds),
                ],

                cwd=ROOT,

                capture_output=True,
                text=True,
                timeout=10,
                check=True,
            )

            self.assertFalse(completed.stderr)

            observed = json.loads(
                completed.stdout
            )

            self.assertEqual(
                observed["result"]["status"], "ok"
            )

            self.assertEqual(
                len(observed["events"]),
                int(seconds == 60),
            )

        self.assertEqual(
            observed["events"][0]["event"]["rule"],
            "docker_memory",
        )

        self.assertEqual(
            observed["events"][0]["event"]["severity"],
            "warning",
        )

        for name in (STATE_NAME, "state.lock"):

            self.assertEqual(
                stat.S_IMODE(
                    (self.root / name).stat().st_mode
                ),
                0o600,
            )

    def test_missing_heartbeat_state_is_preserved(self):

        for seconds in (0, 90, 91, 120):

            result = cycle(
                self.root,
                self.policy,
                host(seconds),
                None,
                timestamp(seconds),
                self.publisher,
            )

            self.assertEqual(result["status"], "ok")

        self.assertEqual(
            self.event_rules().count(
                "monitoring_progress"
            ),
            1,
        )

        self.assertEqual(
            result["resource_states"][
                "monitoring_progress"
            ],
            "critical",
        )

        self.step(150)

        self.assertEqual(
            self.received[-1]["event"]["severity"],
            "recovery",
        )

    def test_runner_integration_recovery(self):

        self.step(0, code=1)

        self.step(30, code=2)

        observed = [
            entry["event"]["severity"]
            for entry in self.received
            if entry["event"]["rule"]
            == "monitoring_integration"
        ]

        self.assertEqual(
            observed,
            ["critical", "recovery"],
        )

    def test_oom_deduplication_and_restart(self):

        self.step(0)

        value = host(30)

        value["metrics"]["oom_kill_events"] = 1

        self.step(30, value)

        self.step(40, value)

        self.assertEqual(
            self.event_rules().count(
                "docker_oom_kill"
            ),
            1,
        )

        restarted = host(60)

        restarted["container_epoch"] = "b" * 64

        restarted["restart_count"] = 1

        self.step(60, restarted)

        self.assertEqual(
            self.event_rules().count(
                "docker_container_restart"
            ),
            1,
        )

        self.assertEqual(
            self.event_rules().count(
                "docker_oom_kill"
            ),
            1,
        )

    def test_publication_failure_replays_same_event(self):

        attempted = []

        def unavailable(entry):

            attempted.append(entry)

            raise RuntimeError(CANARY)

        failed = self.run_cycle(
            0,
            code=1,
            publish=unavailable,
        )

        self.assertEqual(
            failed["error_code"],
            "publication_failed",
        )

        self.assertNotIn(
            CANARY, json.dumps(failed)
        )

        stored = json.loads(
            self.state.read_text()
        )

        self.assertEqual(
            stored["payload"]["outbox"],
            attempted,
        )

        recovered = self.step(0, code=1)

        self.assertEqual(
            recovered["generated_events"], 0
        )

        self.assertEqual(
            self.received, attempted
        )

        self.assertEqual(
            recovered["pending_events"], 0
        )

    def test_ack_failure_replays_stable_id(self):

        self.run_cycle(
            0,
            code=1,
            publish=lambda _: False,
        )

        with patch(
            "redis_host_supervisor_state.os.replace",

            side_effect=OSError(CANARY),
        ):

            failed = self.run_cycle(
                0,
                code=1,
            )

        self.assertEqual(
            failed["error_code"],
            "state_io_failed",
        )

        self.step(0, code=1)

        self.assertEqual(
            len(self.received), 2
        )

        self.assertEqual(
            self.received[0]["event_id"],
            self.received[1]["event_id"],
        )

    def test_outbox_capacity_preserves_state(self):

        self.step(0)

        previous = self.state.read_bytes()

        with patch(
            "redis_host_supervisor_state.MAX_PENDING",
            0,
        ):

            failed = self.run_cycle(
                30,
                code=1,
            )

        self.assertEqual(
            failed["error_code"],
            "outbox_full",
        )

        self.assertEqual(
            self.state.read_bytes(),
            previous,
        )

        self.assertFalse(self.received)

        self.step(30, code=1)

        self.assertEqual(
            self.event_rules(),
            ["monitoring_integration"],
        )

    def test_corruption_preserved(self):

        self.step(0)

        self.state.write_text(CANARY)

        previous = self.state.read_bytes()

        failed = self.run_cycle(30)

        self.assertEqual(
            failed["error_code"],
            "state_corrupt",
        )

        self.assertEqual(
            self.state.read_bytes(), previous
        )

        self.assertNotIn(
            CANARY, json.dumps(failed)
        )

    def test_policy_mismatch_preserves_state(self):

        self.step(0)

        previous = self.state.read_bytes()

        self.policy["counter_events"][
            "rejected_connections"
        ]["critical_delta"] = 6

        failed = self.run_cycle(30)

        self.assertEqual(
            failed["error_code"],
            "policy_mismatch",
        )

        self.assertEqual(
            self.state.read_bytes(), previous
        )

    def test_permissions_and_symlink_rejected(self):

        self.step(0)

        self.state.chmod(0o644)

        failed = self.run_cycle(30)

        self.assertEqual(
            failed["error_code"], "unsafe_state"
        )

        self.state.chmod(0o600)

        self.root.chmod(0o755)

        try:

            failed = self.run_cycle(30)

            self.assertEqual(
                failed["error_code"],
                "unsafe_state",
            )

        finally:

            self.root.chmod(0o700)

        target = self.root / "target"

        self.state.rename(target)

        self.state.symlink_to(target)

        failed = self.run_cycle(30)

        self.assertEqual(
            failed["error_code"],
            "unsafe_state",
        )

        self.assertTrue(self.state.is_symlink())

    def test_concurrent_execution_rejected(self):

        self.step(0)

        previous = self.state.read_bytes()

        with (self.root / "state.lock").open(
            "r+b"
        ) as holder:

            fcntl.flock(
                holder.fileno(),
                fcntl.LOCK_EX | fcntl.LOCK_NB,
            )

            failed = self.run_cycle(30)

        self.assertEqual(
            failed["error_code"], "state_busy"
        )

        self.assertEqual(
            self.state.read_bytes(), previous
        )

    def test_collision_alert_is_persistently_deduplicated(self):

        self.step(0)

        conflicting = host(0, 80)

        self.step(10, conflicting)

        self.step(20, conflicting)

        self.assertEqual(
            self.event_rules().count(
                "host_timestamp_collision"
            ),
            1,
        )

        self.step(30)

        self.step(40, host(30, 80))

        self.assertEqual(
            self.event_rules().count(
                "host_timestamp_collision"
            ),
            2,
        )

    def test_post_replace_fsync_failure_is_uncertain(self):

        actual_fsync = os.fsync

        def fail_directory_sync(fd):

            if stat.S_ISDIR(os.fstat(fd).st_mode):

                raise OSError(CANARY)

            actual_fsync(fd)

        with patch(
            "redis_host_supervisor_state.os.fsync",

            side_effect=fail_directory_sync,
        ):

            failed = self.run_cycle(
                0,
                code=1,
            )

        self.assertEqual(
            failed["error_code"],
            "commit_uncertain",
        )

        self.assertTrue(self.state.exists())

        self.assertFalse(self.received)

        stored = json.loads(
            self.state.read_text()
        )

        pending = stored["payload"]["outbox"]

        self.assertEqual(len(pending), 1)

        self.step(0, code=1)

        self.assertEqual(
            self.received, pending
        )

    def test_invalid_state_and_clock_are_rejected(self):

        self.step(30)

        previous = self.state.read_bytes()

        failed = self.run_cycle(0)

        self.assertEqual(
            failed["error_code"],
            "invalid_supervisor_clock",
        )

        self.assertEqual(
            self.state.read_bytes(),
            previous,
        )

        document = json.loads(previous)

        document["payload"]["supervisor"][
            "memory_state"
        ] = CANARY

        document["sha256"] = digest(
            document["payload"]
        )

        self.state.write_text(
            json.dumps(document)
        )

        failed = self.run_cycle(60)

        self.assertEqual(
            failed["error_code"], "state_corrupt"
        )

        self.assertNotIn(
            CANARY, json.dumps(failed)
        )


if __name__ == "__main__":
    unittest.main()
