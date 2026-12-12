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

from redis_metrics_collector import serialize

from redis_metrics_delta import parse_timestamp

from redis_metrics_alerts import load_policy

from redis_metrics_transaction import (
    STATE_NAME,
    digest,
    process_sample,
    pending_events,
    publish_pending,
)

from test_redis_metrics_delta import (
    sample,
    error,
    EPOCH_B,
)


POLICY = load_policy(
    Path(__file__).with_name(
        "redis-r08-alert-policy-v1.json"
    )
)

CANARY = "QA_SYNTHETIC_TRANSACTION_SECRET"


class TransactionTests(unittest.TestCase):

    def setUp(self):

        temporary = tempfile.TemporaryDirectory()

        self.addCleanup(temporary.cleanup)

        self.root = Path(temporary.name)
        self.root.chmod(0o700)

        self.state = self.root / STATE_NAME

        self.policy = copy.deepcopy(POLICY)

    def step(self, value):

        output = process_sample(
            self.root,
            self.policy,
            value,
        )

        self.assertEqual(
            output["status"], "ok"
        )

        return output

    def queue(self):

        result = pending_events(
            self.root,
            self.policy,
        )

        self.assertEqual(
            result["status"], "ok"
        )

        return result["events"]

    def connection_sample(self, seconds, count):

        value = sample(seconds)

        value["gauges"][
            "connected_clients"
        ] = count

        return value

    def seed_oom(self):

        self.step(sample())

        value = sample(30)

        value["counters"]["oom_errors"] = 1

        result = self.step(value)

        self.assertEqual(
            result["generated_events"], 1
        )

        return value

    def test_initial_state_permissions(self):

        result = self.step(sample())

        self.assertEqual(
            result["state_status"], "new"
        )

        self.assertEqual(
            result["delta_status"], "baseline"
        )

        self.assertEqual(self.queue(), [])

        for path in (
            self.state,
            self.root / "state.lock",
        ):

            self.assertEqual(
                stat.S_IMODE(path.stat().st_mode),
                0o600,
            )

        self.assertEqual(
            stat.S_IMODE(self.root.stat().st_mode),
            0o700,
        )

    def test_confirmation_across_processes(self):

        code = """
import json
import sys

from redis_metrics_transaction import process_sample
from redis_metrics_alerts import load_policy

policy = load_policy(
    "redis-r08-alert-policy-v1.json"
)

sample = json.loads(sys.stdin.read())

print(json.dumps(
    process_sample(sys.argv[1], policy, sample)
))
"""

        for seconds in (0, 30, 60):

            completed = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    code,
                    str(self.root),
                ],
                input=serialize(
                    self.connection_sample(
                        seconds, 180
                    )
                ),
                text=True,
                capture_output=True,
                timeout=10,
                check=True,
                cwd=Path(__file__).resolve().parent,
            )

            self.assertEqual(completed.stderr, "")

            result = json.loads(completed.stdout)

            self.assertEqual(
                result["status"], "ok"
            )

            self.assertEqual(
                result["generated_events"],
                int(seconds == 60),
            )

        queued = self.queue()

        self.assertEqual(len(queued), 1)

        self.assertEqual(
            queued[0]["event"]["severity"],
            "warning",
        )

    def test_availability_restored(self):

        self.step(error(0))
        self.step(error(30))
        self.step(sample(60))
        self.step(sample(90))

        self.assertEqual(
            [
                item["event"]["severity"]
                for item in self.queue()
            ],
            [
                "warning",
                "critical",
                "recovery",
            ],
        )

    def test_latency_deduplication_restored(self):

        value = sample()

        stamp = int(
            parse_timestamp(
                value["collected_at"]
            ).timestamp()
        )

        event = {
            "event": "command",
            "timestamp_unix": stamp,
            "latest_ms": 25,
            "maximum_ms": 100,
        }

        value["latency_events"] = [event]

        self.step(value)

        repeated = sample(30)

        repeated["latency_events"] = [event]

        self.step(repeated)

        self.assertEqual(
            len(self.queue()), 1
        )

    def test_duplicate_does_not_enqueue(self):

        value = self.seed_oom()

        original = self.queue()

        result = self.step(
            copy.deepcopy(value)
        )

        self.assertEqual(
            result["evaluation_status"],
            "ignored",
        )

        self.assertEqual(
            self.queue(), original
        )

    def test_restart_preserves_pending_events(self):

        self.seed_oom()

        previous = self.queue()

        self.step(
            sample(60, epoch=EPOCH_B)
        )

        queued = self.queue()

        self.assertEqual(queued[0], previous[0])

        self.assertEqual(
            queued[1]["event"]["rule"],
            "redis_epoch_changed",
        )

        self.assertEqual(
            queued[1]["event"]["severity"],
            "critical",
        )

    def test_atomic_commit_failure(self):

        self.step(sample())

        before = self.state.read_bytes()

        current = sample(30)

        current["counters"]["oom_errors"] = 1

        with patch(
            "redis_metrics_transaction.os.replace",

            side_effect=OSError(CANARY),
        ):

            result = process_sample(
                self.root,
                self.policy,
                current,
            )

        self.assertEqual(
            result["error_code"],
            "state_io_failed",
        )

        self.assertEqual(
            self.state.read_bytes(),
            before,
        )

        self.assertFalse(
            list(self.root.glob(".monitor-*.tmp"))
        )

        self.assertNotIn(
            CANARY, serialize(result)
        )

        self.step(current)

        self.assertEqual(len(self.queue()), 1)

    def test_publication_failure_preserves_event(self):

        self.seed_oom()

        previous = self.queue()

        def failed(entry):

            raise RuntimeError(CANARY)

        result = publish_pending(
            self.root,
            self.policy,
            failed,
        )

        self.assertEqual(
            result["error_code"],
            "publication_failed",
        )

        self.assertEqual(
            self.queue(), previous
        )

        self.assertNotIn(
            CANARY, serialize(result)
        )

    def test_ack_failure_replays_same_id(self):

        self.seed_oom()

        received = []

        def publisher(entry):

            received.append(entry)

            return True

        with patch(
            "redis_metrics_transaction.os.replace",
            side_effect=OSError(CANARY),
        ):

            result = publish_pending(
                self.root,
                self.policy,
                publisher,
            )

        self.assertEqual(
            result["error_code"],
            "state_io_failed",
        )

        self.assertEqual(
            self.queue(), received
        )

        recovered = publish_pending(
            self.root,
            self.policy,
            publisher,
        )

        self.assertEqual(
            recovered["published_events"], 1
        )

        self.assertEqual(len(received), 2)

        self.assertEqual(
            received[0]["event_id"],
            received[1]["event_id"],
        )

        self.assertEqual(self.queue(), [])

    def test_fifo_publication(self):

        self.step(error(0))
        self.step(error(30))

        expected = self.queue()

        received = []

        def publisher(entry):

            received.append(entry)

            return True

        result = publish_pending(
            self.root,
            self.policy,
            publisher,
        )

        self.assertEqual(
            result["published_events"], 2
        )

        self.assertEqual(received, expected)

        self.assertEqual(self.queue(), [])

    def test_full_outbox_does_not_advance_baseline(self):

        self.seed_oom()

        original = self.state.read_bytes()

        value = sample(60)

        value["counters"]["oom_errors"] = 2

        with patch(
            "redis_metrics_transaction.MAX_PENDING",
            1,
        ):

            result = process_sample(
                self.root,
                self.policy,
                value,
            )

            self.assertEqual(
                result["error_code"],
                "outbox_full",
            )

            self.assertEqual(
                self.state.read_bytes(),
                original,
            )

            publish_pending(
                self.root,
                self.policy,
                lambda entry: True,
            )

            self.step(value)

            queued = self.queue()

            self.assertEqual(len(queued), 1)

            self.assertEqual(
                queued[0]["event"]["value"], 1
            )

    def test_corruption_not_reinitialized(self):

        self.seed_oom()

        self.state.write_text(CANARY)

        before = self.state.read_bytes()

        result = process_sample(
            self.root,
            self.policy,
            sample(60),
        )

        self.assertEqual(
            result["error_code"],
            "state_corrupt",
        )

        self.assertEqual(
            self.state.read_bytes(), before
        )

        self.assertNotIn(
            CANARY, serialize(result)
        )

    def test_policy_change_preserves_outbox(self):

        self.seed_oom()

        previous = self.state.read_bytes()

        modified = copy.deepcopy(self.policy)

        modified["counter_events"][
            "rejected_connections"
        ]["critical_delta"] = 6

        result = process_sample(
            self.root,
            modified,
            sample(60),
        )

        self.assertEqual(
            result["error_code"],
            "policy_mismatch",
        )

        self.assertEqual(
            self.state.read_bytes(),
            previous,
        )

        self.assertEqual(len(self.queue()), 1)

    def test_unsafe_permissions(self):

        self.seed_oom()

        self.state.chmod(0o644)

        result = process_sample(
            self.root,
            self.policy,
            sample(60),
        )

        self.assertEqual(
            result["error_code"],
            "unsafe_state",
        )

        self.state.chmod(0o600)

        self.root.chmod(0o755)

        result = process_sample(
            self.root,
            self.policy,
            sample(60),
        )

        self.assertEqual(
            result["error_code"],
            "unsafe_state",
        )

        self.root.chmod(0o700)

    def test_symlink_protection(self):

        target = self.root / "target"

        target.write_text(CANARY)
        target.chmod(0o600)

        self.state.symlink_to(target)

        result = process_sample(
            self.root,
            self.policy,
            sample(),
        )

        self.assertEqual(
            result["error_code"],
            "unsafe_state",
        )

        self.assertTrue(
            self.state.is_symlink()
        )

        self.assertEqual(
            target.read_text(), CANARY
        )

    def test_exclusive_lock(self):

        self.seed_oom()

        original = self.state.read_bytes()

        with (self.root / "state.lock").open(
            "r+b"
        ) as lock:

            fcntl.flock(
                lock.fileno(),
                fcntl.LOCK_EX | fcntl.LOCK_NB,
            )

            result = process_sample(
                self.root,
                self.policy,
                sample(60),
            )

            self.assertEqual(
                result["error_code"],
                "state_busy",
            )

        self.assertEqual(
            self.state.read_bytes(),
            original,
        )

    def test_invalid_input_is_sanitized(self):

        value = sample()

        value["unexpected"] = CANARY

        result = self.step(value)

        self.assertEqual(
            result["evaluation_status"],
            "invalid",
        )

        queued = self.queue()

        self.assertEqual(
            queued[0]["event"]["rule"],
            "invalid_sample",
        )

        self.assertNotIn(
            CANARY,
            self.state.read_text(),
        )

        self.assertNotIn(
            CANARY, serialize(queued)
        )

    def test_invalid_event_with_valid_hash_rejected(self):

        self.seed_oom()

        document = json.loads(
            self.state.read_text()
        )

        payload = document["payload"]

        payload["outbox"][0]["event"][
            "unexpected"
        ] = CANARY

        document["sha256"] = digest(payload)

        self.state.write_text(
            json.dumps(document)
        )

        before = self.state.read_bytes()

        result = pending_events(
            self.root,
            self.policy,
        )

        self.assertEqual(
            result["error_code"],
            "state_corrupt",
        )

        self.assertEqual(
            self.state.read_bytes(), before
        )

        self.assertNotIn(
            CANARY, serialize(result)
        )

    def test_empty_outbox_publication(self):

        received = []

        result = publish_pending(
            self.root,
            self.policy,
            lambda entry: received.append(entry),
        )

        self.assertEqual(
            result["published_events"], 0
        )

        self.assertEqual(received, [])

        self.assertFalse(self.state.exists())

    def test_state_size_limit(self):

        self.seed_oom()

        original = self.state.read_bytes()

        with patch(
            "redis_metrics_transaction.MAX_STATE_BYTES",
            len(original) - 1,
        ):

            result = pending_events(
                self.root,
                self.policy,
            )

        self.assertEqual(
            result["error_code"],
            "state_corrupt",
        )

        self.assertEqual(
            self.state.read_bytes(),
            original,
        )

    def test_legacy_state_requires_migration(self):

        legacy = self.root / "state.json"

        legacy.write_text(CANARY)
        legacy.chmod(0o600)

        result = process_sample(
            self.root,
            self.policy,
            sample(),
        )

        self.assertEqual(
            result["error_code"],
            "legacy_state_present",
        )

        self.assertFalse(self.state.exists())

        self.assertEqual(
            legacy.read_text(), CANARY
        )

    def test_unexpected_evaluation_failure_rolls_back(self):

        self.step(sample())

        before = self.state.read_bytes()

        value = sample(30)

        value["counters"]["oom_errors"] = 1

        with patch(
            "redis_metrics_transaction.AlertEngine.evaluate",

            return_value={
                "status": "invalid",
                "events": [],
            },
        ):

            result = process_sample(
                self.root,
                self.policy,
                value,
            )

        self.assertEqual(
            result["error_code"],
            "evaluation_failed",
        )

        self.assertEqual(
            self.state.read_bytes(), before
        )

        self.step(value)

        self.assertEqual(len(self.queue()), 1)


if __name__ == "__main__":
    unittest.main()
