"""Independent one-shot monitoring cycles.

Redis producer, privileged host producer and
unprivileged supervisor are separate entry points.

Installation and identity provisioning are outside
the scope of this module.
"""

import errno
import fcntl
import json
import os
import secrets
import stat
import subprocess
import sys

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from redis_metrics_alerts import load_policy

from redis_metrics_delta import (
    parse_timestamp,
    validate_sample,
)

from redis_metrics_state import (
    canonical,
    unique_object,
    reject_constant,
    verify_file,
)

from redis_metrics_runner import (
    publish_stdout,
    ALLOWED_ERRORS as RUNNER_ERRORS,
)

from redis_host_supervisor import (
    validate_host,
    validate_heartbeat,
)

from redis_host_supervisor_state import (
    cycle as evaluate_supervisor,
    ERROR_CODES as SUPERVISOR_ERRORS,
)


SCHEMA_VERSION = "1.0"

ROOT = Path(__file__).resolve().parent

REDIS_COLLECTOR = ROOT / "redis_metrics_collector.py"

REDIS_RUNNER = ROOT / "redis_metrics_runner.py"

HOST_COLLECTOR = ROOT / "redis_host_metrics_collector.py"

HEARTBEAT_NAME = "heartbeat.json"
HOST_SAMPLE_NAME = "host-sample.json"

MAX_INPUT_BYTES = 256 * 1024
MAX_MAILBOX_BYTES = 16 * 1024

CHILD_TIMEOUT_SECONDS = 12

MAX_SAMPLE_AGE_SECONDS = 45

MAILBOX_DIRECTORY_MODE = 0o2750
MAILBOX_FILE_MODE = 0o640

COMPONENTS = {
    "redis",
    "host",
    "supervisor",
    "orchestration",
}

ERRORS = {
    "invalid_arguments",
    "collector_failed",
    "collector_timeout",
    "runner_failed",
    "runner_timeout",
    "redis_collection_error",
    "host_collection_error",
    "mailbox_failed",
    "mailbox_commit_uncertain",
    "producer_busy",
    "input_invalid",
    "invalid_policy",
    "supervisor_failed",
}

ERRORS.update(
    "runner_" + code
    for code in RUNNER_ERRORS
)

ERRORS.update(
    "supervisor_" + code
    for code in SUPERVISOR_ERRORS
)


class MailboxError(Exception):
    pass


class MailboxCommitUncertain(MailboxError):
    pass


class ProducerBusy(MailboxError):
    pass


def require(condition):

    if not condition:
        raise MailboxError()


def now():

    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def diagnostic(component, code):

    if component not in COMPONENTS:
        component = "orchestration"

    if code not in ERRORS:
        code = "mailbox_failed"

    payload = {
        "orchestration_schema_version":
            SCHEMA_VERSION,

        "status": "error",

        "component": component,

        "error_code": code,
    }

    try:

        os.write(
            2,
            canonical(payload) + b"\n",
        )

    except OSError:
        pass


def parse_json(raw, maximum):

    require(type(raw) is bytes)
    require(0 < len(raw) <= maximum)

    return json.loads(
        raw.decode("utf-8"),

        object_pairs_hook=unique_object,

        parse_constant=reject_constant,
    )


def validate_mailbox_value(name, value):

    if name == HEARTBEAT_NAME:

        validated, _ = validate_heartbeat(value)

    elif name == HOST_SAMPLE_NAME:

        validated, _ = validate_host(value)

    else:

        raise MailboxError()

    return validated


def open_mailbox(directory, owner):

    fd = os.open(
        directory,

        os.O_RDONLY
        | os.O_DIRECTORY
        | os.O_NOFOLLOW
        | os.O_CLOEXEC,
    )

    try:

        info = os.fstat(fd)

        require(stat.S_ISDIR(info.st_mode))

        require(info.st_uid == owner)

        require(
            stat.S_IMODE(info.st_mode)
            == MAILBOX_DIRECTORY_MODE
        )

        return fd

    except BaseException:

        os.close(fd)
        raise


def verify_mailbox_file(fd, directory_fd):

    info = os.fstat(fd)

    directory = os.fstat(directory_fd)

    require(stat.S_ISREG(info.st_mode))

    require(info.st_nlink == 1)

    require(info.st_uid == directory.st_uid)

    require(info.st_gid == directory.st_gid)

    require(
        stat.S_IMODE(info.st_mode)
        == MAILBOX_FILE_MODE
    )

    require(
        info.st_size <= MAX_MAILBOX_BYTES
    )


@contextmanager
def producer_lock(directory):

    directory_fd = open_mailbox(
        directory,
        os.geteuid(),
    )

    lock_fd = None

    try:

        lock_fd = os.open(
            "producer.lock",

            os.O_RDWR
            | os.O_CREAT
            | os.O_NOFOLLOW
            | os.O_NONBLOCK
            | os.O_CLOEXEC,

            0o600,

            dir_fd=directory_fd,
        )

        verify_file(lock_fd)

        try:

            fcntl.flock(
                lock_fd,
                fcntl.LOCK_EX | fcntl.LOCK_NB,
            )

        except BlockingIOError:

            raise ProducerBusy() from None

        yield directory_fd

    finally:

        if lock_fd is not None:
            os.close(lock_fd)

        os.close(directory_fd)


def open_existing(directory_fd, name):

    fd = os.open(
        name,

        os.O_RDONLY
        | os.O_NOFOLLOW
        | os.O_NONBLOCK
        | os.O_CLOEXEC,

        dir_fd=directory_fd,
    )

    try:

        verify_mailbox_file(
            fd,
            directory_fd,
        )

        return fd

    except BaseException:

        os.close(fd)
        raise


def write_mailbox(directory_fd, name, value):

    value = validate_mailbox_value(
        name,
        value,
    )

    raw = canonical(value) + b"\n"

    require(len(raw) <= MAX_MAILBOX_BYTES)

    # Refuse to replace an existing unsafe target.

    try:

        existing_fd = open_existing(
            directory_fd,
            name,
        )

    except FileNotFoundError:
        pass

    else:
        os.close(existing_fd)

    temporary = (
        ".mailbox-"
        + secrets.token_hex(16)
        + ".tmp"
    )

    created = False

    try:

        fd = os.open(
            temporary,

            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | os.O_NOFOLLOW
            | os.O_CLOEXEC,

            0o600,

            dir_fd=directory_fd,
        )

        created = True

        with os.fdopen(fd, "wb") as output:

            # Inherit the directory group via setgid.
            os.fchmod(
                output.fileno(),
                MAILBOX_FILE_MODE,
            )

            verify_mailbox_file(
                output.fileno(),
                directory_fd,
            )

            output.write(raw)

            output.flush()

            os.fsync(output.fileno())

        os.replace(
            temporary,
            name,

            src_dir_fd=directory_fd,
            dst_dir_fd=directory_fd,
        )

        created = False

        try:

            os.fsync(directory_fd)

        except OSError:

            raise MailboxCommitUncertain() from None

    finally:

        if created:

            try:

                os.unlink(
                    temporary,
                    dir_fd=directory_fd,
                )

            except FileNotFoundError:
                pass


def read_mailbox(directory, name, expected_owner):

    require(
        name in {
            HEARTBEAT_NAME,
            HOST_SAMPLE_NAME,
        }
    )

    directory_fd = open_mailbox(
        directory,
        expected_owner,
    )

    try:

        try:

            fd = open_existing(
                directory_fd,
                name,
            )

        except FileNotFoundError:

            return None

        with os.fdopen(fd, "rb") as source:

            raw = source.read(
                MAX_MAILBOX_BYTES + 1
            )

        value = parse_json(
            raw,
            MAX_MAILBOX_BYTES,
        )

        return validate_mailbox_value(
            name,
            value,
        )

    finally:

        os.close(directory_fd)


def require_fresh(timestamp):

    elapsed = (
        parse_timestamp(now())
        - parse_timestamp(timestamp)
    ).total_seconds()

    require(
        0 <= elapsed <= MAX_SAMPLE_AGE_SECONDS
    )


def run_child(
    script,
    arguments=(),
    data=None,
    capture_stdout=True,
):

    # Trusted local scripts only. Never invoke a shell.

    return subprocess.run(
        [
            sys.executable,
            "-B",
            str(script),
            *map(str, arguments),
        ],

        input=data,

        stdin=(
            subprocess.DEVNULL
            if data is None
            else None
        ),

        stdout=(
            subprocess.PIPE
            if capture_stdout
            else None
        ),

        stderr=subprocess.PIPE,

        timeout=CHILD_TIMEOUT_SECONDS,

        cwd=ROOT,

        check=False,
    )


def runner_error(completed):

    try:

        value = parse_json(
            completed.stderr.strip(),
            MAX_INPUT_BYTES,
        )

        require(
            set(value) == {
                "runner_schema_version",
                "status",
                "error_code",
            }
        )

        require(
            value["runner_schema_version"]
            == "1.0"
        )

        require(value["status"] == "error")

        require(
            value["error_code"]
            in RUNNER_ERRORS
        )

        return "runner_" + value["error_code"]

    except Exception:

        return "runner_failed"


def execute_redis(state, policy):

    try:

        collected = run_child(
            REDIS_COLLECTOR
        )

        require(not collected.stderr)

        sample = parse_json(
            collected.stdout,
            MAX_INPUT_BYTES,
        )

        sample, _ = validate_sample(sample)

        require_fresh(
            sample["collected_at"]
        )

        expected_collector_code = (
            0 if sample["status"] == "ok"
            else 1
        )

        require(
            collected.returncode
            == expected_collector_code
        )

    except subprocess.TimeoutExpired:

        diagnostic(
            "redis",
            "collector_timeout",
        )

        return 1

    except Exception:

        diagnostic(
            "redis",
            "collector_failed",
        )

        return 1

    try:

        completed = run_child(
            REDIS_RUNNER,

            arguments=(state, policy),

            data=canonical(sample) + b"\n",

            capture_stdout=False,
        )

    except subprocess.TimeoutExpired:

        diagnostic(
            "redis",
            "runner_timeout",
        )

        return 1

    except Exception:

        diagnostic(
            "redis",
            "runner_failed",
        )

        return 1

    expected = (
        0 if sample["status"] == "ok"
        else 2
    )

    if completed.returncode != expected:

        diagnostic(
            "redis",
            runner_error(completed),
        )

        return 1

    if expected == 0:

        if completed.stderr:

            diagnostic(
                "redis",
                "runner_failed",
            )

            return 1

    else:

        if runner_error(completed) != (
            "runner_collection_error"
        ):

            diagnostic(
                "redis",
                "runner_failed",
            )

            return 1

        diagnostic(
            "redis",
            "redis_collection_error",
        )

    return expected


def redis_cycle(state, policy, mailbox):

    try:

        with producer_lock(mailbox) as fd:

            code = execute_redis(
                state,
                policy,
            )

            heartbeat = {
                "heartbeat_schema_version":
                    SCHEMA_VERSION,

                "completed_at": now(),

                "runner_exit_code": code,
            }

            write_mailbox(
                fd,
                HEARTBEAT_NAME,
                heartbeat,
            )

            return code

    except ProducerBusy:

        diagnostic("redis", "producer_busy")

    except MailboxCommitUncertain:

        diagnostic(
            "redis",
            "mailbox_commit_uncertain",
        )

    except Exception:

        diagnostic("redis", "mailbox_failed")

    return 1


def host_cycle(container_id, mailbox):

    try:

        with producer_lock(mailbox) as fd:

            try:

                completed = run_child(
                    HOST_COLLECTOR,

                    arguments=(container_id,),
                )

                require(not completed.stderr)

                sample = parse_json(
                    completed.stdout,
                    MAX_INPUT_BYTES,
                )

                sample, _ = validate_host(sample)

                require_fresh(
                    sample["collected_at"]
                )

                expected = (
                    0 if sample["status"] == "ok"
                    else 1
                )

                require(
                    completed.returncode
                    == expected
                )

            except subprocess.TimeoutExpired:

                diagnostic(
                    "host",
                    "collector_timeout",
                )

                return 1

            except Exception:

                diagnostic(
                    "host",
                    "collector_failed",
                )

                return 1

            write_mailbox(
                fd,
                HOST_SAMPLE_NAME,
                sample,
            )

            if sample["status"] == "error":

                diagnostic(
                    "host",
                    "host_collection_error",
                )

                return 2

            return 0

    except ProducerBusy:

        diagnostic("host", "producer_busy")

    except MailboxCommitUncertain:

        diagnostic(
            "host",
            "mailbox_commit_uncertain",
        )

    except Exception:

        diagnostic("host", "mailbox_failed")

    return 1


def supervisor_cycle(
    state,
    policy_path,
    heartbeat_directory,
    heartbeat_owner,
    host_directory,
    host_owner,
    publish=publish_stdout,
):

    try:

        policy = load_policy(policy_path)

    except Exception:

        diagnostic(
            "supervisor",
            "invalid_policy",
        )

        return 1

    invalid = False

    try:

        heartbeat = read_mailbox(
            heartbeat_directory,
            HEARTBEAT_NAME,
            heartbeat_owner,
        )

    except Exception:

        heartbeat = {}

        invalid = True

    try:

        host = read_mailbox(
            host_directory,
            HOST_SAMPLE_NAME,
            host_owner,
        )

    except Exception:

        host = {}

        invalid = True

    try:

        result = evaluate_supervisor(
            state,
            policy,
            host,
            heartbeat,
            now(),
            publish,
        )

    except Exception:

        diagnostic(
            "supervisor",
            "supervisor_failed",
        )

        return 1

    if result["status"] != "ok":

        code = result.get("error_code")

        diagnostic(
            "supervisor",

            "supervisor_" + code
            if code in SUPERVISOR_ERRORS
            else "supervisor_failed",
        )

        return 1

    if invalid:

        diagnostic(
            "supervisor",
            "input_invalid",
        )

        return 1

    return 0


def main():

    os.umask(0o077)

    args = sys.argv[1:]

    try:

        if len(args) == 4 and args[0] == "redis":

            return redis_cycle(
                args[1],
                args[2],
                args[3],
            )

        if len(args) == 3 and args[0] == "host":

            return host_cycle(
                args[1],
                args[2],
            )

        if (
            len(args) == 7
            and args[0] == "supervisor"
        ):

            heartbeat_owner = int(args[4])
            host_owner = int(args[6])

            require(heartbeat_owner >= 0)
            require(host_owner >= 0)

            return supervisor_cycle(
                args[1],
                args[2],
                args[3],
                heartbeat_owner,
                args[5],
                host_owner,
            )

    except Exception:
        pass

    diagnostic(
        "orchestration",
        "invalid_arguments",
    )

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
