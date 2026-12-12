"""Persistent host supervisor and local transactional outbox.

No Docker, Redis or network access is required.

The state directory must be private, trusted and separate
from the Redis monitoring runner state directory.
"""

import copy
import errno
import hashlib
import hmac
import json
import os
import re
import secrets
import uuid

from redis_metrics_alerts import AlertEngine
from redis_metrics_delta import parse_timestamp

from redis_metrics_state import (
    UnsafeState,
    CorruptState,
    StateBusy,
    acquire_lock,
    verify_directory,
    verify_file,
    canonical,
    unique_object,
    reject_constant,
)

from redis_host_supervisor import (
    Supervisor,
    RULES,
    validate_host,
    validate_heartbeat,
)


SCHEMA_VERSION = "1.0"

STATE_NAME = "supervisor-state.json"

MAX_STATE_BYTES = 256 * 1024

MAX_PENDING = 128

STATES = {
    "unknown",
    "normal",
    "warning",
    "critical",
}

MEMORY_STATES = {
    "normal",
    "warning",
    "critical",
}

COUNT_NAMES = {
    "warning",
    "critical",
    "warning_clear",
    "critical_clear",
}

SNAPSHOT_FIELDS = {
    "states",
    "first_time",
    "last_time",
    "last_host",
    "last_ok_host",
    "last_running_host",
    "last_heartbeat",
    "host_failures",
    "host_successes",
    "memory_state",
    "memory_counts",
}

EVENT_RULES = {
    "host_timestamp_collision": "warning",
    "docker_container_restart": "critical",
    "docker_oom_kill": "critical",
    "docker_oom_pressure": "critical",
    "host_counter_discontinuity": "warning",
    "host_comparison_gap": "warning",
}

ERROR_CODES = {
    "invalid_policy",
    "invalid_supervisor_clock",
    "invalid_publisher",
    "unsafe_state",
    "state_busy",
    "state_corrupt",
    "state_io_failed",
    "state_processing_failed",
    "policy_mismatch",
    "state_directory_conflict",
    "state_capacity_exceeded",
    "outbox_full",
    "publication_failed",
    "commit_uncertain",
}


class Rejected(Exception):
    pass


def require(condition):

    if not condition:
        raise CorruptState()


def success(**fields):

    return {
        "supervisor_state_schema_version": SCHEMA_VERSION,
        "status": "ok",
        **fields,
    }


def failure(code):

    if code not in ERROR_CODES:
        code = "state_processing_failed"

    return {
        "supervisor_state_schema_version": SCHEMA_VERSION,
        "status": "error",
        "error_code": code,
    }


def digest(value):

    return hashlib.sha256(
        canonical(value)
    ).hexdigest()


def stamp(value):

    if value is None:
        return None

    return value.isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")


def unsigned(value, maximum=None):

    require(type(value) is int and value >= 0)

    if maximum is not None:
        require(value <= maximum)

    return value


def export_supervisor(supervisor):

    return {
        "states": dict(supervisor.states),

        "first_time": stamp(supervisor.first_time),

        "last_time": stamp(supervisor.last_time),

        "last_host": copy.deepcopy(
            supervisor.last_host
        ),

        "last_ok_host": copy.deepcopy(
            supervisor.last_ok_host
        ),

        "last_running_host": copy.deepcopy(
            supervisor.last_running_host
        ),

        "last_heartbeat": copy.deepcopy(
            supervisor.last_heartbeat
        ),

        "host_failures": supervisor.host_failures,

        "host_successes": supervisor.host_successes,

        "memory_state": supervisor.memory_state,

        "memory_counts": dict(
            supervisor.memory_counts
        ),
    }


def restore_supervisor(policy, snapshot):

    require(type(snapshot) is dict)

    require(
        set(snapshot) == SNAPSHOT_FIELDS
    )

    supervisor = Supervisor(policy)

    states = snapshot["states"]

    require(type(states) is dict)

    require(set(states) == set(RULES))

    require(
        all(value in STATES for value in states.values())
    )

    supervisor.states = dict(states)

    first = parse_timestamp(
        snapshot["first_time"]
    )

    last = parse_timestamp(
        snapshot["last_time"]
    )

    require(first <= last)

    supervisor.first_time = first
    supervisor.last_time = last

    host_times = {}

    for name in (
        "last_host",
        "last_ok_host",
        "last_running_host",
    ):

        value = snapshot[name]

        if value is None:

            host_times[name] = None
            continue

        value, observed = validate_host(value)

        require(observed <= last)

        if name != "last_host":
            require(value["status"] == "ok")

        if name == "last_running_host":

            require(
                value["container_state"] == "running"
            )

        setattr(supervisor, name, value)

        host_times[name] = observed

    supervisor.last_host_time = host_times["last_host"]

    if host_times["last_ok_host"] is not None:

        require(
            supervisor.last_host_time is not None
        )

        require(
            host_times["last_ok_host"]
            <= supervisor.last_host_time
        )

    if host_times["last_running_host"] is not None:

        require(
            host_times["last_ok_host"] is not None
        )

        require(
            host_times["last_running_host"]
            <= host_times["last_ok_host"]
        )

        require(
            supervisor.last_running_host["container_epoch"]
            == supervisor.last_ok_host["container_epoch"]
        )

    heartbeat = snapshot["last_heartbeat"]

    if heartbeat is not None:

        heartbeat, observed = validate_heartbeat(
            heartbeat
        )

        require(observed <= last)

        supervisor.last_heartbeat = heartbeat

        supervisor.last_heartbeat_time = observed

    availability = policy["availability"]

    supervisor.host_failures = unsigned(
        snapshot["host_failures"],
        availability["critical_consecutive_failures"],
    )

    supervisor.host_successes = unsigned(
        snapshot["host_successes"],
        availability["recovery_consecutive_successes"],
    )

    require(
        not (
            supervisor.host_failures
            and supervisor.host_successes
        )
    )

    memory_state = snapshot["memory_state"]

    require(memory_state in MEMORY_STATES)

    supervisor.memory_state = memory_state

    counts = snapshot["memory_counts"]

    require(type(counts) is dict)

    require(set(counts) == COUNT_NAMES)

    utilization = policy["utilization"]

    maximum = max(
        utilization["warning_consecutive_samples"],
        utilization["critical_consecutive_samples"],
        utilization["recovery_consecutive_samples"],
    )

    supervisor.memory_counts = {
        name: unsigned(value, maximum)

        for name, value in counts.items()
    }

    return supervisor


def validate_event(event):

    require(type(event) is dict)

    common = {
        "rule",
        "kind",
        "severity",
        "collected_at",
    }

    require(common.issubset(event))

    parse_timestamp(event["collected_at"])

    rule = event["rule"]
    kind = event["kind"]
    severity = event["severity"]

    if kind == "transition":

        require(rule in RULES)

        require(
            set(event)
            == common | {
                "previous_state",
                "state",
            }
        )

        previous = event["previous_state"]

        current = event["state"]

        require(previous in STATES)
        require(current in MEMORY_STATES)
        require(previous != current)

        require(
            severity == (
                "recovery"
                if current == "normal"
                else current
            )
        )

        if current == "normal":
            require(previous != "unknown")

    elif kind == "event":

        require(rule in EVENT_RULES)

        require(
            severity == EVENT_RULES[rule]
        )

        if rule == "docker_oom_pressure":

            require(
                set(event) == common | {"value"}
            )

            require(unsigned(event["value"]) > 0)

        elif rule == "docker_oom_kill":

            require(
                set(event) in (
                    common,
                    common | {"value"},
                )
            )

            if "value" in event:

                require(
                    unsigned(event["value"]) > 0
                )

        else:

            require(set(event) == common)

    else:

        raise CorruptState()

    return copy.deepcopy(event)


def validate_outbox(outbox):

    require(type(outbox) is list)

    require(len(outbox) <= MAX_PENDING)

    ids = set()

    for entry in outbox:

        require(type(entry) is dict)

        require(
            set(entry) == {
                "event_id",
                "event",
            }
        )

        event_id = entry["event_id"]

        require(
            isinstance(event_id, str)
            and re.fullmatch(r"[a-f0-9]{32}", event_id)
        )

        require(event_id not in ids)

        parsed = uuid.UUID(hex=event_id)

        require(parsed.version == 4)

        require(parsed.variant == uuid.RFC_4122)

        ids.add(event_id)

        validate_event(entry["event"])

    return copy.deepcopy(outbox)


def decode(raw, policy):

    try:

        require(len(raw) <= MAX_STATE_BYTES)

        document = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
        )

        require(type(document) is dict)

        require(
            set(document) == {
                "schema_version",
                "payload",
                "sha256",
            }
        )

        require(
            document["schema_version"]
            == SCHEMA_VERSION
        )

        payload = document["payload"]

        require(type(payload) is dict)

        require(
            set(payload) == {
                "policy_sha256",
                "supervisor",
                "collision_at",
                "outbox",
            }
        )

        require(
            isinstance(document["sha256"], str)
        )

        require(
            hmac.compare_digest(
                document["sha256"],
                digest(payload),
            )
        )

        policy_hash = payload["policy_sha256"]

        require(
            isinstance(policy_hash, str)
            and re.fullmatch(r"[a-f0-9]{64}", policy_hash)
        )

        if policy_hash != digest(policy):

            raise Rejected("policy_mismatch")

        supervisor = restore_supervisor(
            policy,
            payload["supervisor"],
        )

        collision = payload["collision_at"]

        if collision is not None:

            collision = parse_timestamp(collision)

            require(
                supervisor.last_host_time is not None
            )

            require(
                collision <= supervisor.last_host_time
            )

        outbox = validate_outbox(
            payload["outbox"]
        )

        for entry in outbox:

            observed = parse_timestamp(
                entry["event"]["collected_at"]
            )

            require(
                supervisor.first_time
                <= observed
                <= supervisor.last_time
            )

        return supervisor, collision, outbox

    except Rejected:
        raise

    except Exception:
        raise CorruptState() from None


def encode(supervisor, collision, outbox, policy):

    payload = {
        "policy_sha256": digest(policy),

        "supervisor": export_supervisor(supervisor),

        "collision_at": stamp(collision),

        "outbox": validate_outbox(outbox),
    }

    document = {
        "schema_version": SCHEMA_VERSION,

        "payload": payload,

        "sha256": digest(payload),
    }

    raw = canonical(document) + b"\n"

    if len(raw) > MAX_STATE_BYTES:

        raise Rejected(
            "state_capacity_exceeded"
        )

    # Validate complete serialization before writing.

    decode(raw, policy)

    return raw


def read_document(directory_fd):

    fd = os.open(
        STATE_NAME,

        os.O_RDONLY
        | os.O_NOFOLLOW
        | os.O_NONBLOCK
        | os.O_CLOEXEC,

        dir_fd=directory_fd,
    )

    try:

        verify_file(fd)

        require(
            os.fstat(fd).st_size <= MAX_STATE_BYTES
        )

        with os.fdopen(
            fd, "rb", closefd=False
        ) as source:

            raw = source.read(
                MAX_STATE_BYTES + 1
            )

        require(len(raw) <= MAX_STATE_BYTES)

        return raw

    finally:

        os.close(fd)


def write_document(
    directory_fd,
    supervisor,
    collision,
    outbox,
    policy,
):

    raw = encode(
        supervisor,
        collision,
        outbox,
        policy,
    )

    temporary = (
        ".supervisor-"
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

            verify_file(output.fileno())

            output.write(raw)

            output.flush()

            os.fsync(output.fileno())

        os.replace(
            temporary,
            STATE_NAME,

            src_dir_fd=directory_fd,
            dst_dir_fd=directory_fd,
        )

        created = False

        try:

            os.fsync(directory_fd)

        except OSError:

            # Replacement already occurred. Do not
            # claim that the old state was preserved.

            raise Rejected(
                "commit_uncertain"
            ) from None

    finally:

        if created:

            try:

                os.unlink(
                    temporary,
                    dir_fd=directory_fd,
                )

            except FileNotFoundError:
                pass


def load(directory_fd, policy):

    # Prevent sharing another monitoring state directory.

    for name in (
        "state.json",
        "monitor-state.json",
    ):

        try:

            os.stat(
                name,
                dir_fd=directory_fd,
                follow_symlinks=False,
            )

        except FileNotFoundError:
            continue

        raise Rejected(
            "state_directory_conflict"
        )

    try:

        raw = read_document(directory_fd)

    except FileNotFoundError:

        return Supervisor(policy), None, []

    restored = decode(raw, policy)

    # Require a successful directory sync before
    # publishing previously committed events.

    os.fsync(directory_fd)

    return restored


def drain(
    directory_fd,
    supervisor,
    collision,
    outbox,
    policy,
    publish,
):

    published = 0

    while outbox:

        entry = copy.deepcopy(outbox[0])

        try:

            accepted = publish(entry)

        except Exception:

            accepted = False

        if accepted is not True:

            raise Rejected(
                "publication_failed"
            )

        remaining = outbox[1:]

        write_document(
            directory_fd,
            supervisor,
            collision,
            remaining,
            policy,
        )

        outbox = remaining

        published += 1

    return outbox, published


def cycle(
    directory,
    policy,
    host,
    heartbeat,
    now,
    publish,
):

    if not callable(publish):

        return failure(
            "invalid_publisher"
        )

    try:

        policy = AlertEngine(policy).policy

    except Exception:

        return failure("invalid_policy")

    try:

        clock = parse_timestamp(now)

    except Exception:

        return failure(
            "invalid_supervisor_clock"
        )

    directory_fd = None
    lock_fd = None

    try:

        directory_fd = os.open(
            directory,

            os.O_RDONLY
            | os.O_DIRECTORY
            | os.O_NOFOLLOW
            | os.O_CLOEXEC,
        )

        verify_directory(directory_fd)

        lock_fd = acquire_lock(directory_fd)

        supervisor, collision, outbox = load(
            directory_fd,
            policy,
        )

        if supervisor.last_time is not None:

            if clock < supervisor.last_time:

                raise Rejected(
                    "invalid_supervisor_clock"
                )

        # Publish earlier pending events first.

        outbox, previously_published = drain(
            directory_fd,
            supervisor,
            collision,
            outbox,
            policy,
            publish,
        )

        evaluated = supervisor.evaluate(
            host,
            heartbeat,
            now,
        )

        if evaluated["status"] != "evaluated":

            raise Rejected(
                "invalid_supervisor_clock"
            )

        events = []

        for event in evaluated["events"]:

            event = validate_event(event)

            # Suppress repeated collision alerts for
            # the same host sample timestamp.

            if event["rule"] == "host_timestamp_collision":

                observed = supervisor.last_host_time

                require(observed is not None)

                if collision == observed:
                    continue

                collision = observed

            events.append(event)

        if len(outbox) + len(events) > MAX_PENDING:

            raise Rejected("outbox_full")

        for event in events:

            outbox.append({
                "event_id": uuid.uuid4().hex,
                "event": event,
            })

        # Persist state and newly generated events
        # within one filesystem transaction.

        write_document(
            directory_fd,
            supervisor,
            collision,
            outbox,
            policy,
        )

        outbox, newly_published = drain(
            directory_fd,
            supervisor,
            collision,
            outbox,
            policy,
            publish,
        )

        return success(
            generated_events=len(events),

            published_events=(
                previously_published
                + newly_published
            ),

            pending_events=len(outbox),

            resource_states=copy.deepcopy(
                evaluated["resource_states"]
            ),
        )

    except Rejected as exc:

        code = (
            exc.args[0]
            if exc.args
            else "state_processing_failed"
        )

        return failure(code)

    except StateBusy:

        return failure("state_busy")

    except UnsafeState:

        return failure("unsafe_state")

    except CorruptState:

        return failure("state_corrupt")

    except OSError as exc:

        if exc.errno in (
            errno.ELOOP,
            errno.ENOTDIR,
        ):

            return failure("unsafe_state")

        return failure("state_io_failed")

    except Exception:

        return failure(
            "state_processing_failed"
        )

    finally:

        if lock_fd is not None:
            os.close(lock_fd)

        if directory_fd is not None:
            os.close(directory_fd)
