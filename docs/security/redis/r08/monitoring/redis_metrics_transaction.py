"""Atomic local monitoring state and transactional outbox.

The caller must provide a dedicated, private Linux directory.
No network connections or Redis credentials are required.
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

from redis_metrics_collector import (
    LATENCY_EVENTS,
    integer,
    number,
)

from redis_metrics_delta import (
    DeltaProcessor,
    parse_timestamp,
)

from redis_metrics_alerts import (
    AlertEngine,
    RESOURCE_NAMES,
    COUNTER_RULES,
    DISCONTINUITY_RULES,
    STATE_RULES,
)

from redis_metrics_state import (
    MAX_STATE_BYTES,
    UnsafeState,
    CorruptState,
    StateBusy,
    acquire_lock,
    verify_directory,
    verify_file,
    canonical,
    unique_object,
    reject_constant,
    encode_state,
    decode_state,
)


TRANSACTION_SCHEMA_VERSION = "1.0"

STATE_NAME = "monitor-state.json"

MAX_PENDING = 128

STATES = {
    "normal",
    "warning",
    "critical",
}

TRACK_COUNTERS = (
    "warning_count",
    "critical_count",
    "warning_clear_count",
    "critical_clear_count",
)

ENGINE_FIELDS = {
    "tracks",
    "resource_states",
    "availability_state",
    "availability_observed",
    "failures",
    "successes",
    "last_time",
    "last_collision",
    "epoch",
    "latency_seen",
}

PAYLOAD_FIELDS = {
    "policy_sha256",
    "delta_state",
    "alert_state",
    "outbox",
}


class TransactionRejected(Exception):
    """Controlled transaction rejection."""


def require(condition):

    if not condition:
        raise CorruptState()


def success(**fields):

    return {
        "transaction_schema_version":
            TRANSACTION_SCHEMA_VERSION,
        "status": "ok",
        **fields,
    }


def failure(code):

    return {
        "transaction_schema_version":
            TRANSACTION_SCHEMA_VERSION,
        "status": "error",
        "error_code": code,
    }


def timestamp_string(value):

    if value is None:
        return None

    return value.isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")


def optional_timestamp(value):

    if value is None:
        return None

    return parse_timestamp(value)


def digest(value):

    return hashlib.sha256(
        canonical(value)
    ).hexdigest()


def export_engine(engine):

    return {
        "tracks": {
            name: {
                "state": track.state,
                **{
                    field: getattr(track, field)
                    for field in TRACK_COUNTERS
                },
            }
            for name, track in engine.tracks.items()
        },

        "resource_states":
            dict(engine.resource_states),

        "availability_state":
            engine.availability_state,

        "availability_observed":
            engine.availability_observed,

        "failures":
            engine.failures,

        "successes":
            engine.successes,

        "last_time":
            timestamp_string(engine.last_time),

        "last_collision":
            timestamp_string(engine.last_collision),

        "epoch":
            engine.epoch,

        "latency_seen":
            dict(engine.latency_seen),
    }


def restore_engine(policy, state):

    require(type(state) is dict)
    require(set(state) == ENGINE_FIELDS)

    engine = AlertEngine(policy)

    tracks = state["tracks"]

    require(type(tracks) is dict)
    require(set(tracks) == set(RESOURCE_NAMES))

    for name, fields in tracks.items():

        require(type(fields) is dict)

        require(
            set(fields)
            == {"state", *TRACK_COUNTERS}
        )

        require(fields["state"] in STATES)

        track = engine.tracks[name]

        track.state = fields["state"]

        for field in TRACK_COUNTERS:

            setattr(
                track,
                field,
                integer(fields[field]),
            )

    resources = state["resource_states"]

    require(type(resources) is dict)
    require(set(resources) == set(RESOURCE_NAMES))

    for name, value in resources.items():

        require(
            value == "unknown"
            or value == engine.tracks[name].state
        )

    engine.resource_states = dict(resources)

    require(
        state["availability_state"] in STATES
    )

    require(
        type(state["availability_observed"])
        is bool
    )

    engine.availability_state = (
        state["availability_state"]
    )

    engine.availability_observed = (
        state["availability_observed"]
    )

    engine.failures = integer(state["failures"])
    engine.successes = integer(state["successes"])

    require(
        not (engine.failures and engine.successes)
    )

    engine.last_time = optional_timestamp(
        state["last_time"]
    )

    engine.last_collision = optional_timestamp(
        state["last_collision"]
    )

    if engine.last_collision is not None:

        require(engine.last_time is not None)

        require(
            engine.last_collision
            <= engine.last_time
        )

    epoch = state["epoch"]

    require(
        epoch is None
        or (
            isinstance(epoch, str)
            and re.fullmatch(r"[a-f0-9]{64}", epoch)
        )
    )

    engine.epoch = epoch

    seen = state["latency_seen"]

    require(type(seen) is dict)

    require(
        set(seen).issubset(LATENCY_EVENTS)
    )

    for name, value in seen.items():

        value = integer(value)

        require(engine.epoch is not None)
        require(engine.last_time is not None)

        require(
            value <= int(engine.last_time.timestamp())
        )

        engine.latency_seen[name] = value

    return engine


def validate_event(event, policy):

    require(type(event) is dict)

    common = {
        "rule",
        "severity",
        "kind",
    }

    require(common.issubset(event))

    rule = event["rule"]
    severity = event["severity"]
    kind = event["kind"]

    require(
        severity in (
            "warning",
            "critical",
            "recovery",
        )
    )

    if "collected_at" in event:

        parse_timestamp(event["collected_at"])

        common.add("collected_at")

    elif not (
        kind == "discontinuity"
        and rule == "invalid_sample"
    ) and kind != "state":

        raise CorruptState()

    if kind == "transition":

        require(
            rule in {
                *RESOURCE_NAMES,
                "collection_availability",
            }
        )

        required = common | {
            "previous_state",
            "state",
        }

        if rule != "collection_availability":

            required.add("value")
            number(event["value"])

        require(set(event) == required)

        previous = event["previous_state"]
        current = event["state"]

        require(previous in STATES)
        require(current in STATES)
        require(previous != current)

        require(
            severity == (
                "recovery"
                if current == "normal"
                else current
            )
        )

    elif kind == "counter":

        require(rule in COUNTER_RULES)

        require(
            set(event) == common | {
                "value",
                "interval_seconds",
                "observation_gap",
            }
        )

        value = integer(event["value"])

        interval = number(
            event["interval_seconds"]
        )

        require(
            0 < interval
            <= policy["sampling"][
                "max_comparison_interval_seconds"
            ]
        )

        require(
            type(event["observation_gap"])
            is bool
        )

        thresholds = policy["counter_events"][rule]

        if value >= thresholds["critical_delta"]:

            require(severity == "critical")

        else:

            warning = thresholds["warning_delta"]

            require(warning is not None)
            require(value >= warning)
            require(severity == "warning")

    elif kind == "latency":

        require(
            rule in {
                "latency_" + name
                for name in LATENCY_EVENTS
            }
        )

        require(
            set(event) == common | {
                "value",
                "event_timestamp_unix",
            }
        )

        value = integer(event["value"])

        event_time = integer(
            event["event_timestamp_unix"]
        )

        thresholds = policy["latency"]["server_events"]

        stamp = parse_timestamp(
            event["collected_at"]
        )

        age = int(stamp.timestamp()) - event_time

        require(
            0 <= age
            <= thresholds["max_event_age_seconds"]
        )

        if value >= thresholds["critical_ms"]:

            require(severity == "critical")

        else:

            require(value >= thresholds["warning_ms"])
            require(severity == "warning")

    elif kind == "discontinuity":

        require(rule in DISCONTINUITY_RULES)
        require(set(event) == common)

        require(
            severity
            == policy["discontinuities"][rule]
        )

    elif kind == "state":

        require(rule in STATE_RULES)
        require(set(event) == common)

        require(
            severity
            == policy["state_events"][rule]
        )

    else:

        raise CorruptState()

    return copy.deepcopy(event)


def validate_outbox(outbox, policy):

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

        validate_event(entry["event"], policy)

    return copy.deepcopy(outbox)


def decode_document(raw, policy):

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
                "transaction_schema_version",
                "payload",
                "sha256",
            }
        )

        require(
            document["transaction_schema_version"]
            == TRANSACTION_SCHEMA_VERSION
        )

        payload = document["payload"]

        require(type(payload) is dict)
        require(set(payload) == PAYLOAD_FIELDS)

        require(
            isinstance(document["sha256"], str)
        )

        require(
            hmac.compare_digest(
                document["sha256"],
                digest(payload),
            )
        )

        policy_sha = payload["policy_sha256"]

        require(
            isinstance(policy_sha, str)
            and re.fullmatch(r"[a-f0-9]{64}", policy_sha)
        )

        if policy_sha != digest(policy):

            raise TransactionRejected(
                "policy_mismatch"
            )

        interval = policy["sampling"][
            "max_comparison_interval_seconds"
        ]

        delta = decode_state(
            canonical(payload["delta_state"]),
            interval,
        )

        engine = restore_engine(
            policy,
            payload["alert_state"],
        )

        outbox = validate_outbox(
            payload["outbox"],
            policy,
        )

        return delta, engine, outbox

    except TransactionRejected:
        raise

    except Exception:
        raise CorruptState() from None


def encode_document(delta, engine, outbox, policy):

    payload = {
        "policy_sha256": digest(policy),

        "delta_state": json.loads(
            encode_state(delta)
        ),

        "alert_state": export_engine(engine),

        "outbox": validate_outbox(
            outbox, policy
        ),
    }

    document = {
        "transaction_schema_version":
            TRANSACTION_SCHEMA_VERSION,

        "payload": payload,

        "sha256": digest(payload),
    }

    raw = canonical(document) + b"\n"

    if len(raw) > MAX_STATE_BYTES:

        raise TransactionRejected(
            "state_capacity_exceeded"
        )

    # Validate the complete serialized state before
    # committing it to disk.

    decode_document(raw, policy)

    return raw


def read_document(directory_fd):

    fd = os.open(
        STATE_NAME,
        (
            os.O_RDONLY
            | os.O_NOFOLLOW
            | os.O_NONBLOCK
            | os.O_CLOEXEC
        ),
        dir_fd=directory_fd,
    )

    try:

        verify_file(fd)

        if os.fstat(fd).st_size > MAX_STATE_BYTES:
            raise CorruptState()

        with os.fdopen(
            fd, "rb", closefd=False
        ) as source:

            raw = source.read(MAX_STATE_BYTES + 1)

        require(len(raw) <= MAX_STATE_BYTES)

        return raw

    finally:

        os.close(fd)


def write_document(
    directory_fd,
    delta,
    engine,
    outbox,
    policy,
):

    raw = encode_document(
        delta,
        engine,
        outbox,
        policy,
    )

    temporary = (
        ".monitor-"
        + secrets.token_hex(16)
        + ".tmp"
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


def load_or_initialize(directory_fd, policy):

    # Do not silently migrate a previous standalone
    # baseline or use the same state directory.

    try:

        os.stat(
            "state.json",
            dir_fd=directory_fd,
            follow_symlinks=False,
        )

    except FileNotFoundError:
        pass

    else:

        raise TransactionRejected(
            "legacy_state_present"
        )

    try:

        raw = read_document(directory_fd)

    except FileNotFoundError:

        return (
            DeltaProcessor(
                policy["sampling"][
                    "max_comparison_interval_seconds"
                ]
            ),
            AlertEngine(policy),
            [],
            "new",
        )

    delta, engine, outbox = decode_document(
        raw, policy
    )

    return delta, engine, outbox, "restored"


def with_transaction(directory, policy, operation):

    directory_fd = None
    lock_fd = None

    try:

        policy = AlertEngine(policy).policy

    except Exception:

        return failure("invalid_policy")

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

        delta, engine, outbox, state_status = (
            load_or_initialize(
                directory_fd,
                policy,
            )
        )

        return operation(
            directory_fd,
            policy,
            delta,
            engine,
            outbox,
            state_status,
        )

    except TransactionRejected as exc:

        code = exc.args[0] if exc.args else None

        allowed = {
            "policy_mismatch",
            "legacy_state_present",
            "outbox_full",
            "state_capacity_exceeded",
            "evaluation_failed",
        }

        return failure(
            code if code in allowed
            else "state_processing_failed"
        )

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


def process_sample(directory, policy, sample):

    def operation(
        fd,
        policy,
        delta,
        engine,
        outbox,
        state_status,
    ):

        result = delta.process(sample)

        evaluated = engine.evaluate(
            sample,
            {
                "state_status": state_status,
                "result": result,
            },
        )

        evaluation_status = evaluated["status"]

        # Unexpected evaluation failures must never
        # advance the persisted counter baseline.

        if evaluation_status == "invalid":

            if result["status"] != "invalid":

                raise TransactionRejected(
                    "evaluation_failed"
                )

        elif evaluation_status not in (
            "evaluated",
            "ignored",
        ):

            raise TransactionRejected(
                "evaluation_failed"
            )

        events = evaluated["events"]

        require(type(events) is list)

        if len(outbox) + len(events) > MAX_PENDING:

            raise TransactionRejected(
                "outbox_full"
            )

        for event in events:

            outbox.append({
                "event_id": uuid.uuid4().hex,

                "event": validate_event(
                    event, policy
                ),
            })

        # Baseline, alert state and pending events
        # are committed together.

        write_document(
            fd,
            delta,
            engine,
            outbox,
            policy,
        )

        return success(
            state_status=state_status,

            evaluation_status=evaluation_status,

            delta_status=result["status"],
            delta_reason=result["reason"],

            generated_events=len(events),
            pending_events=len(outbox),

            resource_states=dict(
                engine.resource_states
            ),

            availability_state=(
                evaluated["availability_state"]
            ),
        )

    return with_transaction(
        directory,
        policy,
        operation,
    )


def pending_events(directory, policy):

    def operation(
        fd,
        policy,
        delta,
        engine,
        outbox,
        state_status,
    ):

        return success(
            events=copy.deepcopy(outbox),
            pending_events=len(outbox),
        )

    return with_transaction(
        directory,
        policy,
        operation,
    )


def publish_pending(
    directory,
    policy,
    publish,
):

    """Publish in FIFO order.

    The callback must explicitly return True only
    when the selected sink has accepted the event.

    A failed acknowledgement can cause replay.
    Consumers must deduplicate using event_id.
    """

    if not callable(publish):

        return failure("invalid_publisher")

    def operation(
        fd,
        policy,
        delta,
        engine,
        outbox,
        state_status,
    ):

        published = 0

        while outbox:

            entry = copy.deepcopy(outbox[0])

            try:

                accepted = publish(entry)

            except Exception:

                accepted = False

            if accepted is not True:

                return {
                    **failure("publication_failed"),

                    "published_events":
                        published,

                    "pending_events":
                        len(outbox),
                }

            # Acknowledge only after successful
            # publication. Never remove an event
            # before calling the publisher.

            remaining = outbox[1:]

            write_document(
                fd,
                delta,
                engine,
                remaining,
                policy,
            )

            outbox = remaining

            published += 1

        return success(
            published_events=published,
            pending_events=0,
        )

    return with_transaction(
        directory,
        policy,
        operation,
    )
