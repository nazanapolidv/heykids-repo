import fcntl
import hashlib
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

from redis_metrics_state import (
    MAX_STATE_BYTES,
    canonical,
    process_persistent,
)

from test_redis_metrics_delta import (
    sample,
    error,
    EPOCH_B,
)


class StatePersistenceTests(unittest.TestCase):

    def setUp(self):

        self.temporary = tempfile.TemporaryDirectory()

        self.addCleanup(self.temporary.cleanup)

        self.root = Path(self.temporary.name)

        self.root.chmod(0o700)

        self.state = self.root / "state.json"

        self.lock = self.root / "state.lock"

    def process(self, value, **options):

        return process_persistent(
            self.root,
            value,
            **options,
        )

    def establish_baseline(self):

        output = self.process(
            sample(rejected=10)
        )

        self.assertEqual(
            output["state_status"],
            "new",
        )

        self.assertEqual(
            output["result"]["status"],
            "baseline",
        )

    def test_initial_state_and_permissions(self):

        self.establish_baseline()

        for path in (self.state, self.lock):

            self.assertTrue(path.is_file())

            self.assertEqual(
                stat.S_IMODE(path.stat().st_mode),
                0o600,
            )

        self.assertEqual(
            stat.S_IMODE(self.root.stat().st_mode),
            0o700,
        )

    def test_state_restored_between_calls(self):

        self.establish_baseline()

        output = self.process(
            sample(30, rejected=13)
        )

        self.assertEqual(
            output["state_status"],
            "restored",
        )

        self.assertEqual(
            output["result"]["counter_deltas"][
                "rejected_connections"
            ],
            3,
        )

    def test_independent_processes(self):

        code = """
import json
import sys

from redis_metrics_state import process_persistent

value = json.loads(sys.stdin.read())

print(json.dumps(
    process_persistent(sys.argv[1], value),
    allow_nan=False,
))
"""

        def invoke(value):

            completed = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    code,
                    str(self.root),
                ],
                input=serialize(value),
                text=True,
                capture_output=True,
                timeout=10,
                check=True,
                cwd=Path(__file__).resolve().parent,
            )

            self.assertEqual(completed.stderr, "")

            return json.loads(completed.stdout)

        first = invoke(sample(rejected=10))

        second = invoke(
            sample(30, rejected=17)
        )

        self.assertEqual(
            first["result"]["status"], "baseline"
        )

        self.assertEqual(
            second["state_status"], "restored"
        )

        self.assertEqual(
            second["result"]["counter_deltas"][
                "rejected_connections"
            ],
            7,
        )

    def test_errors_preserve_baseline(self):

        self.establish_baseline()

        self.process(error(30))
        self.process(error(60))

        output = self.process(
            sample(90, rejected=14)
        )

        result = output["result"]

        self.assertEqual(result["status"], "delta")

        self.assertEqual(
            result["failed_captures"], 2
        )

        self.assertTrue(result["observation_gap"])

        self.assertEqual(
            result["counter_deltas"][
                "rejected_connections"
            ],
            4,
        )

    def test_restart_after_state_restore(self):

        self.establish_baseline()

        output = self.process(
            sample(30, epoch=EPOCH_B)
        )

        self.assertEqual(
            output["result"]["reason"],
            "redis_epoch_changed",
        )

        self.assertNotIn(
            "counter_deltas",
            output["result"],
        )

    def test_duplicate_after_state_restore(self):

        self.establish_baseline()

        output = self.process(
            sample(rejected=10)
        )

        self.assertEqual(
            output["result"]["reason"],
            "duplicate",
        )

    def test_out_of_order_after_state_restore(self):

        self.process(sample(30))

        output = self.process(sample(0))

        self.assertEqual(
            output["result"]["reason"],
            "out_of_order",
        )

    def test_collision_clears_persisted_baseline(self):

        self.establish_baseline()

        output = self.process(
            sample(rejected=11)
        )

        self.assertEqual(
            output["result"]["reason"],
            "timestamp_collision",
        )

        recovered = self.process(sample(30))

        self.assertEqual(
            recovered["result"]["status"],
            "baseline",
        )

    def test_corrupt_json_reinitializes_state(self):

        self.establish_baseline()

        self.state.write_text(
            "QA_SYNTHETIC_CORRUPTION"
        )

        output = self.process(sample(30))

        self.assertEqual(
            output["state_status"],
            "corrupt_reinitialized",
        )

        self.assertEqual(
            output["result"]["status"],
            "baseline",
        )

        self.assertNotIn(
            "QA_SYNTHETIC_CORRUPTION",
            serialize(output),
        )

    def test_integrity_mismatch(self):

        self.establish_baseline()

        document = json.loads(
            self.state.read_text()
        )

        document["payload"]["failed_captures"] = 99

        self.state.write_text(json.dumps(document))

        output = self.process(sample(30))

        self.assertEqual(
            output["state_status"],
            "corrupt_reinitialized",
        )

    def test_invalid_payload_with_valid_hash(self):

        self.establish_baseline()

        document = json.loads(
            self.state.read_text()
        )

        payload = document["payload"]

        payload["failed_captures"] = -1

        document["sha256"] = hashlib.sha256(
            canonical(payload)
        ).hexdigest()

        self.state.write_text(json.dumps(document))

        output = self.process(sample(30))

        self.assertEqual(
            output["state_status"],
            "corrupt_reinitialized",
        )

        self.assertEqual(
            output["result"]["status"],
            "baseline",
        )

    def test_unsafe_directory_permissions(self):

        self.root.chmod(0o755)

        output = self.process(sample())

        self.assertEqual(
            output["error_code"],
            "unsafe_state",
        )

        self.assertFalse(self.state.exists())

    def test_unsafe_state_file_permissions(self):

        self.establish_baseline()

        self.state.chmod(0o644)

        original = self.state.read_bytes()

        output = self.process(sample(30))

        self.assertEqual(
            output["error_code"],
            "unsafe_state",
        )

        self.assertEqual(
            self.state.read_bytes(),
            original,
        )

    def test_state_symlink_rejected(self):

        target = self.root / "target.txt"

        target.write_text("QA_SENTINEL")
        target.chmod(0o600)

        self.state.symlink_to(target)

        output = self.process(sample())

        self.assertEqual(
            output["state_status"],
            "error",
        )

        self.assertTrue(self.state.is_symlink())

        self.assertEqual(
            target.read_text(),
            "QA_SENTINEL",
        )

    def test_lock_symlink_rejected(self):

        target = self.root / "target.txt"

        target.write_text("QA_SENTINEL")
        target.chmod(0o600)

        self.lock.symlink_to(target)

        output = self.process(sample())

        self.assertEqual(
            output["state_status"],
            "error",
        )

        self.assertFalse(self.state.exists())

        self.assertEqual(
            target.read_text(),
            "QA_SENTINEL",
        )

    def test_concurrent_lock_rejected(self):

        self.establish_baseline()

        original = self.state.read_bytes()

        with self.lock.open("r+b") as holder:

            fcntl.flock(
                holder.fileno(),
                fcntl.LOCK_EX | fcntl.LOCK_NB,
            )

            output = self.process(sample(30))

            self.assertEqual(
                output["error_code"],
                "state_busy",
            )

        self.assertEqual(
            self.state.read_bytes(),
            original,
        )

        recovered = self.process(
            sample(30, rejected=13)
        )

        self.assertEqual(
            recovered["result"]["status"],
            "delta",
        )

    def test_failed_atomic_replace_preserves_state(self):

        self.establish_baseline()

        original = self.state.read_bytes()

        with patch(
            "redis_metrics_state.os.replace",
            side_effect=OSError(
                "QA_SYNTHETIC_IO_FAILURE"
            ),
        ):

            output = self.process(sample(30))

        self.assertEqual(
            output["error_code"],
            "state_io_failed",
        )

        self.assertEqual(
            self.state.read_bytes(),
            original,
        )

        self.assertFalse(
            list(self.root.glob(".state-*.tmp"))
        )

        self.assertNotIn(
            "QA_SYNTHETIC_IO_FAILURE",
            serialize(output),
        )

    def test_oversized_state_reinitialized(self):

        self.establish_baseline()

        self.state.write_bytes(
            b"x" * (MAX_STATE_BYTES + 1)
        )

        output = self.process(sample(30))

        self.assertEqual(
            output["state_status"],
            "corrupt_reinitialized",
        )

        self.assertLessEqual(
            self.state.stat().st_size,
            MAX_STATE_BYTES,
        )


if __name__ == "__main__":
    unittest.main()
