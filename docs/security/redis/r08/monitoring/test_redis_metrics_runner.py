import copy
import fcntl
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest

from datetime import datetime, timedelta, timezone
from pathlib import Path

from redis_metrics_collector import serialize

from redis_metrics_delta import parse_timestamp

from redis_metrics_alerts import load_policy

from redis_metrics_transaction import (
    STATE_NAME,
    pending_events,
    process_sample,
)

from test_redis_metrics_delta import (
    sample,
    error,
)


ROOT = Path(__file__).resolve().parent

RUNNER = ROOT / "redis_metrics_runner.py"

POLICY_PATH = ROOT / "redis-r08-alert-policy-v1.json"

POLICY = load_policy(POLICY_PATH)

CANARY = "QA_SYNTHETIC_RUNNER_SECRET"


class RunnerTests(unittest.TestCase):

    def setUp(self):

        self.temporary = tempfile.TemporaryDirectory()

        self.addCleanup(self.temporary.cleanup)

        self.root = Path(self.temporary.name)

        self.root.chmod(0o700)

        self.state = self.root / STATE_NAME

    def invoke(
        self,
        value=None,
        raw=None,
        policy_path=POLICY_PATH,
    ):

        if raw is None:

            raw = serialize(value)

        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(RUNNER),
                str(self.root),
                str(policy_path),
            ],
            input=raw,
            text=True,
            capture_output=True,
            timeout=10,
            cwd=ROOT,
        )

        self.assertNotIn(CANARY, result.stdout)
        self.assertNotIn(CANARY, result.stderr)

        self.assertNotIn(
            "Traceback",
            result.stderr,
        )

        events = [
            json.loads(line)
            for line in result.stdout.splitlines()
        ]

        for entry in events:

            self.assertEqual(
                set(entry),
                {"event_id", "event"},
            )

            self.assertTrue(
                re.fullmatch(
                    r"[a-f0-9]{32}",
                    entry["event_id"],
                )
            )

        diagnostics = [
            json.loads(line)
            for line in result.stderr.splitlines()
        ]

        for entry in diagnostics:

            self.assertEqual(
                set(entry),
                {
                    "runner_schema_version",
                    "status",
                    "error_code",
                },
            )

            self.assertEqual(entry["status"], "error")

        return result.returncode, events, diagnostics

    def closed_pipe(self, value):

        read_fd, write_fd = os.pipe()

        # Remove the reader before the subprocess
        # tries to publish any event.

        os.close(read_fd)

        try:

            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(RUNNER),
                    str(self.root),
                    str(POLICY_PATH),
                ],
                input=serialize(value).encode(),
                stdout=write_fd,
                stderr=subprocess.PIPE,
                timeout=10,
                cwd=ROOT,
            )

        finally:

            os.close(write_fd)

        self.assertEqual(result.returncode, 1)

        diagnostic = json.loads(
            result.stderr.decode()
        )

        self.assertEqual(
            diagnostic["error_code"],
            "publication_failed",
        )

    def queue(self):

        result = pending_events(
            self.root,
            POLICY,
        )

        self.assertEqual(result["status"], "ok")

        return result["events"]

    def oom_sample(self, seconds=30):

        value = sample(seconds)

        value["counters"]["oom_errors"] = 1

        return value

    def test_initial_baseline_and_permissions(self):

        code, events, diagnostics = self.invoke(sample())

        self.assertEqual(code, 0)
        self.assertEqual(events, [])
        self.assertEqual(diagnostics, [])

        self.assertTrue(self.state.exists())

        for name in (
            STATE_NAME,
            "state.lock",
            "cycle.lock",
        ):

            mode = stat.S_IMODE(
                (self.root / name).stat().st_mode
            )

            self.assertEqual(mode, 0o600)

    def test_warning_across_independent_processes(self):

        for seconds in (0, 30, 60):

            value = sample(seconds)

            value["gauges"]["connected_clients"] = 180

            code, events, diagnostics = self.invoke(value)

            self.assertEqual(code, 0)
            self.assertFalse(diagnostics)

            self.assertEqual(
                len(events),
                int(seconds == 60),
            )

        self.assertEqual(
            events[0]["event"]["rule"],
            "redis_connections",
        )

        self.assertEqual(
            events[0]["event"]["severity"],
            "warning",
        )

        self.assertFalse(self.queue())

    def test_critical_event_and_duplicate(self):

        self.invoke(sample())

        value = self.oom_sample()

        code, events, diagnostics = self.invoke(value)

        self.assertEqual(code, 0)
        self.assertFalse(diagnostics)

        self.assertEqual(len(events), 1)

        self.assertEqual(
            events[0]["event"]["rule"],
            "oom_errors",
        )

        self.assertEqual(
            events[0]["event"]["severity"],
            "critical",
        )

        repeated = self.invoke(value)

        self.assertEqual(repeated, (0, [], []))

        self.assertFalse(self.queue())

    def test_availability_failure_and_recovery(self):

        observed = []

        for value in (
            error(0),
            error(30),
            sample(60),
            sample(90),
        ):

            code, events, diagnostics = self.invoke(value)

            self.assertEqual(
                code,
                2 if value["status"] == "error" else 0,
            )

            if code == 2:

                self.assertEqual(
                    diagnostics[0]["error_code"],
                    "collection_error",
                )

            else:

                self.assertFalse(diagnostics)

            observed.extend(
                item["event"]["severity"]
                for item in events
                if item["event"]["rule"]
                == "collection_availability"
            )

        self.assertEqual(
            observed,
            ["warning", "critical", "recovery"],
        )

    def test_invalid_input_preserves_state(self):

        self.invoke(sample())

        before = self.state.read_bytes()

        invalid = sample(30)

        invalid["unexpected"] = CANARY

        for raw in (
            CANARY,
            '{"status":"ok","status":"error"}',
            serialize(invalid),
            "x" * (256 * 1024 + 1),
        ):

            with self.subTest(size=len(raw)):

                code, events, diagnostics = self.invoke(
                    raw=raw
                )

                self.assertEqual(code, 1)
                self.assertEqual(events, [])

                self.assertEqual(
                    diagnostics[0]["error_code"],
                    "invalid_input",
                )

                self.assertEqual(
                    self.state.read_bytes(),
                    before,
                )

    def test_real_qa_sample_replay(self):

        source = ROOT / "redis-r08-collector-live-samples"

        names = (
            "baseline",
            "workload",
            "wrong_auth",
            "unavailable",
            "recovery",
        )

        original = {
            name: (
                source / (name + ".json")
            ).read_bytes()
            for name in names
        }

        values = {
            name: json.loads(raw)
            for name, raw in original.items()
        }

        origin = datetime(
            2026, 1, 1, tzinfo=timezone.utc
        )

        # Use a controlled 30-second replay timeline.
        # Shift server event timestamps by one common
        # offset to preserve event identity.

        workload_original_time = parse_timestamp(
            values["workload"]["collected_at"]
        )

        offset = int(
            (
                origin
                + timedelta(seconds=30)
                - workload_original_time
            ).total_seconds()
        )

        published = []

        for index, name in enumerate(names):

            value = copy.deepcopy(values[name])

            value["collected_at"] = (
                (
                    origin
                    + timedelta(seconds=index * 30)
                )
                .isoformat(timespec="seconds")
                .replace("+00:00", "Z")
            )

            for event in value.get("latency_events", []):

                event["timestamp_unix"] += offset

            code, events, diagnostics = self.invoke(value)

            expected = (
                2 if name in (
                    "wrong_auth",
                    "unavailable",
                ) else 0
            )

            self.assertEqual(code, expected)

            published.extend(
                item["event"] for item in events
            )

        availability = [
            event["severity"]
            for event in published
            if event["rule"] == "collection_availability"
        ]

        self.assertEqual(
            availability,
            ["warning", "critical"],
        )

        auth = [
            event
            for event in published
            if event["rule"] == "acl_access_denied_auth"
        ]

        self.assertEqual(len(auth), 1)
        self.assertEqual(auth[0]["value"], 1)
        self.assertTrue(auth[0]["observation_gap"])

        latency = [
            event
            for event in published
            if event["rule"] == "latency_command"
        ]

        self.assertTrue(any(
            event["severity"] == "warning"
            and event["value"] >= 20
            for event in latency
        ))

        self.assertFalse(self.queue())

        for name, raw in original.items():

            self.assertEqual(
                (source / (name + ".json")).read_bytes(),
                raw,
            )

    def test_broken_stdout_preserves_event_id(self):

        self.invoke(sample())

        value = self.oom_sample()

        self.closed_pipe(value)

        pending = self.queue()

        self.assertEqual(len(pending), 1)

        self.assertEqual(
            pending[0]["event"]["rule"],
            "oom_errors",
        )

        code, events, diagnostics = self.invoke(value)

        self.assertEqual(code, 0)

        self.assertEqual(events, pending)

        self.assertFalse(diagnostics)
        self.assertFalse(self.queue())

    def test_pending_failure_does_not_advance_baseline(self):

        result = process_sample(
            self.root,
            POLICY,
            error(0),
        )

        self.assertEqual(result["status"], "ok")

        pending = self.queue()

        before = self.state.read_bytes()

        self.closed_pipe(error(30))

        self.assertEqual(
            self.state.read_bytes(),
            before,
        )

        self.assertEqual(
            self.queue(),
            pending,
        )

        code, events, diagnostics = self.invoke(
            error(30)
        )

        self.assertEqual(code, 2)

        self.assertEqual(len(events), 2)

        self.assertEqual(events[0], pending[0])

        self.assertEqual(
            events[1]["event"]["severity"],
            "critical",
        )

        self.assertFalse(self.queue())

    def test_corrupt_state_is_preserved(self):

        self.invoke(sample())

        self.state.write_text(CANARY)

        before = self.state.read_bytes()

        code, events, diagnostics = self.invoke(
            sample(30)
        )

        self.assertEqual(code, 1)
        self.assertEqual(events, [])

        self.assertEqual(
            diagnostics[0]["error_code"],
            "state_corrupt",
        )

        self.assertEqual(
            self.state.read_bytes(),
            before,
        )

    def test_policy_mismatch_preserves_state(self):

        self.invoke(sample())

        before = self.state.read_bytes()

        modified = copy.deepcopy(POLICY)

        modified["counter_events"][
            "rejected_connections"
        ]["critical_delta"] = 6

        path = self.root / "modified-policy.json"

        path.write_text(json.dumps(modified))
        path.chmod(0o600)

        code, events, diagnostics = self.invoke(
            sample(30),
            policy_path=path,
        )

        self.assertEqual(code, 1)
        self.assertEqual(events, [])

        self.assertEqual(
            diagnostics[0]["error_code"],
            "policy_mismatch",
        )

        self.assertEqual(
            self.state.read_bytes(),
            before,
        )

    def test_cycle_lock_blocks_other_process(self):

        self.invoke(sample())

        before = self.state.read_bytes()

        with (self.root / "cycle.lock").open(
            "r+b"
        ) as holder:

            fcntl.flock(
                holder.fileno(),
                fcntl.LOCK_EX | fcntl.LOCK_NB,
            )

            code, events, diagnostics = self.invoke(
                sample(30)
            )

            self.assertEqual(code, 1)
            self.assertEqual(events, [])

            self.assertEqual(
                diagnostics[0]["error_code"],
                "cycle_busy",
            )

            self.assertEqual(
                self.state.read_bytes(),
                before,
            )

        self.assertEqual(
            self.invoke(sample(30)),
            (0, [], []),
        )

    def test_unsafe_directory_is_rejected(self):

        self.root.chmod(0o755)

        try:

            code, events, diagnostics = self.invoke(
                sample()
            )

            self.assertEqual(code, 1)
            self.assertEqual(events, [])

            self.assertEqual(
                diagnostics[0]["error_code"],
                "unsafe_state",
            )

            self.assertFalse(self.state.exists())

        finally:

            self.root.chmod(0o700)


if __name__ == "__main__":
    unittest.main()
