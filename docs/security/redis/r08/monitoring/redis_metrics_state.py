"""Local persistent state for the Redis metrics processor.

Linux-only implementation using flock and atomic replacement.
The caller must provide a private, trusted state directory.
"""

import fcntl
import hashlib
import hmac
import json
import os
import secrets
import stat

from redis_metrics_delta import (
    DeltaProcessor,
    DEFAULT_MAX_INTERVAL,
    validate_sample,
)


STATE_SCHEMA_VERSION = "1.0"

MAX_STATE_BYTES = 256 * 1024

STATE_NAME = "state.json"
LOCK_NAME = "state.lock"

PAYLOAD_FIELDS = {
    "max_interval_seconds",
    "baseline",
    "last_seen",
    "failed_captures",
}


class UnsafeState(Exception):
    """Unsafe file type, ownership or permissions."""


class CorruptState(Exception):
    """Invalid serialized state."""


class PolicyChanged(Exception):
    """State belongs to a different comparison policy."""


class StateBusy(Exception):
    """Another process holds the state lock."""


def canonical(value):

    return json.dumps(
        value,
        ensure_ascii=True,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def unique_object(pairs):

    result = {}

    for key, value in pairs:

        if key in result:
            raise ValueError("duplicate JSON key")

        result[key] = value

    return result


def reject_constant(_):
    raise ValueError("invalid JSON constant")


def verify_directory(fd):

    info = os.fstat(fd)

    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) != 0o700
    ):
        raise UnsafeState()


def verify_file(fd):

    info = os.fstat(fd)

    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) != 0o600
        or info.st_nlink != 1
    ):
        raise UnsafeState()


def encode_state(processor):

    payload = {
        "max_interval_seconds":
            processor.max_interval_seconds,

        "baseline":
            processor._baseline,

        "last_seen":
            processor._last_seen,

        "failed_captures":
            processor._failed_captures,
    }

    digest = hashlib.sha256(
        canonical(payload)
    ).hexdigest()

    document = {
        "state_schema_version": STATE_SCHEMA_VERSION,
        "payload": payload,
        "sha256": digest,
    }

    encoded = canonical(document) + b"\n"

    if len(encoded) > MAX_STATE_BYTES:
        raise CorruptState()

    return encoded


def decode_state(raw, max_interval_seconds):

    try:

        if len(raw) > MAX_STATE_BYTES:
            raise ValueError("oversized state")

        document = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
        )

        if type(document) is not dict:
            raise ValueError("invalid state")

        if set(document) != {
            "state_schema_version",
            "payload",
            "sha256",
        }:
            raise ValueError("invalid state fields")

        if (
            document["state_schema_version"]
            != STATE_SCHEMA_VERSION
        ):
            raise ValueError("unsupported state schema")

        payload = document["payload"]

        if (
            type(payload) is not dict
            or set(payload) != PAYLOAD_FIELDS
        ):
            raise ValueError("invalid payload")

        expected = hashlib.sha256(
            canonical(payload)
        ).hexdigest()

        digest = document["sha256"]

        if (
            not isinstance(digest, str)
            or not hmac.compare_digest(digest, expected)
        ):
            raise ValueError("integrity mismatch")

        previous_interval = payload[
            "max_interval_seconds"
        ]

        if (
            type(previous_interval) is not int
            or previous_interval <= 0
        ):
            raise ValueError("invalid interval")

        failed = payload["failed_captures"]

        if type(failed) is not int or failed < 0:
            raise ValueError("invalid failure counter")

        baseline = payload["baseline"]
        last_seen = payload["last_seen"]

        baseline_time = None
        last_seen_time = None

        if baseline is not None:

            baseline, baseline_time = validate_sample(
                baseline
            )

            if baseline["status"] != "ok":
                raise ValueError("invalid baseline")

        if last_seen is not None:

            last_seen, last_seen_time = validate_sample(
                last_seen
            )

        if baseline is None:

            if failed != 0:
                raise ValueError("inconsistent failures")

        else:

            if (
                last_seen is None
                or baseline_time > last_seen_time
            ):
                raise ValueError("inconsistent ordering")

            if last_seen["status"] == "ok":

                if baseline != last_seen or failed != 0:
                    raise ValueError("inconsistent baseline")

            else:

                if (
                    failed < 1
                    or baseline_time >= last_seen_time
                ):
                    raise ValueError("inconsistent error state")

        if previous_interval != max_interval_seconds:
            raise PolicyChanged()

        processor = DeltaProcessor(
            max_interval_seconds=max_interval_seconds
        )

        processor._baseline = baseline
        processor._baseline_time = baseline_time
        processor._last_seen = last_seen
        processor._last_seen_time = last_seen_time
        processor._failed_captures = failed

        return processor

    except PolicyChanged:
        raise

    except Exception:
        raise CorruptState() from None


def read_state(directory_fd):

    flags = (
        os.O_RDONLY
        | os.O_NOFOLLOW
        | os.O_NONBLOCK
        | os.O_CLOEXEC
    )

    fd = os.open(
        STATE_NAME,
        flags,
        dir_fd=directory_fd,
    )

    try:

        verify_file(fd)

        if os.fstat(fd).st_size > MAX_STATE_BYTES:
            raise CorruptState()

        with os.fdopen(fd, "rb", closefd=False) as source:

            raw = source.read(MAX_STATE_BYTES + 1)

        if len(raw) > MAX_STATE_BYTES:
            raise CorruptState()

        return raw

    finally:

        os.close(fd)


def write_state(directory_fd, processor):

    encoded = encode_state(processor)

    temporary = (
        ".state-" + secrets.token_hex(16) + ".tmp"
    )

    created = False

    try:

        fd = os.open(
            temporary,
            (
                os.O_WRONLY
                | os.O_CREAT
                | os.O_EXCL
                | os.O_NOFOLLOW
                | os.O_CLOEXEC
            ),
            0o600,
            dir_fd=directory_fd,
        )

        created = True

        with os.fdopen(fd, "wb") as output:

            verify_file(output.fileno())

            output.write(encoded)
            output.flush()

            os.fsync(output.fileno())

        os.replace(
            temporary,
            STATE_NAME,
            src_dir_fd=directory_fd,
            dst_dir_fd=directory_fd,
        )

        created = False

        os.fsync(directory_fd)

    finally:

        if created:

            try:
                os.unlink(
                    temporary,
                    dir_fd=directory_fd,
                )

            except FileNotFoundError:
                pass


def acquire_lock(directory_fd):

    fd = os.open(
        LOCK_NAME,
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

            raise StateBusy() from None

        return fd

    except BaseException:

        os.close(fd)
        raise


def process_locked(
    directory_fd,
    sample,
    max_interval_seconds,
):

    state_status = "restored"

    try:

        raw = read_state(directory_fd)

        processor = decode_state(
            raw,
            max_interval_seconds,
        )

    except FileNotFoundError:

        processor = DeltaProcessor(
            max_interval_seconds
        )

        state_status = "new"

    except CorruptState:

        processor = DeltaProcessor(
            max_interval_seconds
        )

        state_status = "corrupt_reinitialized"

    except PolicyChanged:

        processor = DeltaProcessor(
            max_interval_seconds
        )

        state_status = "policy_reinitialized"

    result = processor.process(sample)

    # Only return the processed result after the
    # updated state has been saved successfully.

    write_state(directory_fd, processor)

    return {
        "state_schema_version": STATE_SCHEMA_VERSION,
        "state_status": state_status,
        "result": result,
    }


def state_error(code):

    return {
        "state_schema_version": STATE_SCHEMA_VERSION,
        "state_status": "error",
        "error_code": code,
    }


def process_persistent(
    directory,
    sample,
    max_interval_seconds=DEFAULT_MAX_INTERVAL,
):

    if (
        type(max_interval_seconds) is not int
        or max_interval_seconds <= 0
    ):
        return state_error("invalid_policy")

    directory_fd = None
    lock_fd = None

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

        lock_fd = acquire_lock(directory_fd)

        return process_locked(
            directory_fd,
            sample,
            max_interval_seconds,
        )

    except StateBusy:

        return state_error("state_busy")

    except UnsafeState:

        return state_error("unsafe_state")

    except OSError:

        return state_error("state_io_failed")

    except Exception:

        # Never export raw exception messages or paths.

        return state_error("state_processing_failed")

    finally:

        if lock_fd is not None:
            os.close(lock_fd)

        if directory_fd is not None:
            os.close(directory_fd)
