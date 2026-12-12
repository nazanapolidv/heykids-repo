"""One-shot monitoring runner.

Input: one sanitized collector sample.
Output: structured operational alerts.
Diagnostics: controlled error codes only.

No Redis credentials, network access or Docker socket
are required by this component.
"""

import errno
import fcntl
import json
import os
import sys

from redis_metrics_alerts import load_policy

from redis_metrics_delta import validate_sample

from redis_metrics_state import (
    UnsafeState,
    canonical,
    unique_object,
    reject_constant,
    verify_directory,
    verify_file,
)

from redis_metrics_transaction import (
    process_sample,
    publish_pending,
)


RUNNER_SCHEMA_VERSION = "1.0"

MAX_INPUT_BYTES = 256 * 1024

MAX_EVENT_BYTES = 4096

CYCLE_LOCK_NAME = "cycle.lock"

ALLOWED_ERRORS = {
    "invalid_arguments",
    "invalid_input",
    "invalid_policy",
    "unsafe_state",
    "state_busy",
    "state_corrupt",
    "state_io_failed",
    "state_processing_failed",
    "policy_mismatch",
    "legacy_state_present",
    "outbox_full",
    "state_capacity_exceeded",
    "evaluation_failed",
    "publication_failed",
    "invalid_publisher",
    "collection_error",
    "cycle_busy",
}


class CycleBusy(Exception):
    pass


def diagnostic(code):

    if code not in ALLOWED_ERRORS:
        code = "state_processing_failed"

    payload = {
        "runner_schema_version": RUNNER_SCHEMA_VERSION,
        "status": "error",
        "error_code": code,
    }

    try:

        os.write(
            2,
            canonical(payload) + b"\n",
        )

    except OSError:
        pass


def parse_input(raw):

    if not raw or len(raw) > MAX_INPUT_BYTES:
        raise ValueError("invalid input size")

    document = json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique_object,
        parse_constant=reject_constant,
    )

    validated, _ = validate_sample(document)

    return validated


def publish_stdout(entry):

    data = canonical(entry) + b"\n"

    if len(data) > MAX_EVENT_BYTES:
        return False

    # Direct, unbuffered write.
    # A short or failed write must not acknowledge
    # the pending event.

    try:

        written = os.write(1, data)

    except OSError:

        return False

    return written == len(data)


def acquire_cycle_lock(directory_fd):

    fd = os.open(
        CYCLE_LOCK_NAME,
        (
            os.O_RDWR
            | os.O_CREAT
            | os.O_NOFOLLOW
            | os.O_NONBLOCK
            | os.O_CLOEXEC
        ),
        0o600,
        dir_fd=directory_fd,
    )

    try:

        verify_file(fd)

        try:

            fcntl.flock(
                fd,
                fcntl.LOCK_EX | fcntl.LOCK_NB,
            )

        except BlockingIOError:

            raise CycleBusy() from None

        return fd

    except BaseException:

        os.close(fd)
        raise


def run_cycle(directory, policy, sample, publish):

    directory_fd = None
    cycle_fd = None

    try:

        directory_fd = os.open(
            directory,
            (
                os.O_RDONLY
                | os.O_DIRECTORY
                | os.O_NOFOLLOW
                | os.O_CLOEXEC
            ),
        )

        verify_directory(directory_fd)

        cycle_fd = acquire_cycle_lock(directory_fd)

        # Drain previously committed alerts first.

        previous = publish_pending(
            directory,
            policy,
            publish,
        )

        if previous["status"] != "ok":

            return previous["error_code"]

        # Evaluate and commit the new sample.

        result = process_sample(
            directory,
            policy,
            sample,
        )

        if result["status"] != "ok":

            return result["error_code"]

        # Publish newly committed alerts.

        current = publish_pending(
            directory,
            policy,
            publish,
        )

        if current["status"] != "ok":

            return current["error_code"]

        if sample["status"] == "error":

            return "collection_error"

        return None

    except CycleBusy:

        return "cycle_busy"

    except UnsafeState:

        return "unsafe_state"

    except OSError as exc:

        if exc.errno in (
            errno.ELOOP,
            errno.ENOTDIR,
        ):

            return "unsafe_state"

        return "state_io_failed"

    except Exception:

        return "state_processing_failed"

    finally:

        if cycle_fd is not None:
            os.close(cycle_fd)

        if directory_fd is not None:
            os.close(directory_fd)


def main():

    # State and lock files are private by default.
    os.umask(0o077)

    if len(sys.argv) != 3:

        diagnostic("invalid_arguments")
        return 1

    directory = sys.argv[1]
    policy_path = sys.argv[2]

    try:

        policy = load_policy(policy_path)

    except Exception:

        diagnostic("invalid_policy")
        return 1

    try:

        raw = sys.stdin.buffer.read(
            MAX_INPUT_BYTES + 1
        )

        sample = parse_input(raw)

    except Exception:

        diagnostic("invalid_input")
        return 1

    code = run_cycle(
        directory,
        policy,
        sample,
        publish_stdout,
    )

    if code is None:
        return 0

    diagnostic(code)

    if code == "collection_error":
        return 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
