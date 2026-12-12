"""Standalone Redis metrics collector for HeyKids!."""

import hashlib
import json
import logging
import math
import os
import re
import time

from datetime import datetime, timezone


SCHEMA_VERSION = "1.0"

MONITOR_USERNAME = "heykids_redis_monitor"

SECTIONS = (
    "clients",
    "memory",
    "stats",
    "cpu",
    "commandstats",
    "latencystats",
    "errorstats",
)

GAUGES = {
    "clients": (
        "connected_clients",
        "maxclients",
        "blocked_clients",
    ),
    "memory": (
        "used_memory",
        "used_memory_rss",
        "maxmemory",
        "mem_clients_normal",
    ),
    "stats": (
        "instantaneous_ops_per_sec",
    ),
}

COUNTERS = {
    "stats": (
        "rejected_connections",
        "evicted_clients",
        "evicted_keys",
        "acl_access_denied_auth",
        "acl_access_denied_cmd",
        "acl_access_denied_key",
        "acl_access_denied_channel",
        "client_query_buffer_limit_disconnections",
        "client_output_buffer_limit_disconnections",
        "total_error_replies",
    ),
    "cpu": (
        "used_cpu_sys",
        "used_cpu_user",
    ),
}

COMMANDS = (
    "ping",
    "get",
    "set",
    "getdel",
    "eval",
    "del",
    "expire",
    "pexpireat",
    "time",
    "zadd",
    "zcard",
    "zcount",
    "zrange",
    "zrem",
    "zremrangebyscore",
    "zscore",
    "bzpopmin",
    "zpopmin",
    "multi",
    "exec",
)

PERCENTILES = (
    "p50",
    "p99",
    "p99.9",
)

LATENCY_EVENTS = (
    "command",
    "fast-command",
    "fork",
    "expire-cycle",
    "eviction-cycle",
    "eviction-del",
    "active-defrag-cycle",
)

ERROR_CODES = {
    "invalid_metrics",
    "epoch_changed",
    "ping_failed",
}


class SampleError(Exception):
    """Internal collection error with a controlled code."""


def utc_now():
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def integer(value):
    if type(value) is not int or value < 0:
        raise SampleError("invalid_metrics")

    return value


def number(value):
    if (
        type(value) not in (int, float)
        or not math.isfinite(value)
        or value < 0
    ):
        raise SampleError("invalid_metrics")

    return value


def mapping(value):
    if not isinstance(value, dict):
        raise SampleError("invalid_metrics")

    return value


def server_identity(server):
    server = mapping(server)

    run_id = server.get("run_id")

    if (
        not isinstance(run_id, str)
        or not re.fullmatch(r"[a-fA-F0-9]{40}", run_id)
    ):
        raise SampleError("invalid_metrics")

    epoch = hashlib.sha256(
        run_id.encode("ascii")
    ).hexdigest()

    uptime = integer(
        server.get("uptime_in_seconds")
    )

    return epoch, uptime


def select_fields(observations, specification):
    result = {}

    for section, names in specification.items():

        data = mapping(observations[section])

        for name in names:

            validator = (
                number if section == "cpu"
                else integer
            )

            result[name] = validator(
                data.get(name)
            )

    return result


def select_commandstats(data):
    data = mapping(data)

    selected = {}

    for command in COMMANDS:

        name = "cmdstat_" + command

        if name not in data:
            continue

        entry = mapping(data[name])

        selected[command] = {
            "calls": integer(entry.get("calls")),
            "usec": integer(entry.get("usec")),
        }

        for optional in (
            "rejected_calls",
            "failed_calls",
        ):
            if optional in entry:

                selected[command][optional] = integer(
                    entry[optional]
                )

    return selected


def select_percentiles(data):
    data = mapping(data)

    selected = {}

    for command in COMMANDS:

        name = "latency_percentiles_usec_" + command

        if name not in data:
            continue

        entry = mapping(data[name])

        values = {
            percentile: number(entry.get(percentile))
            for percentile in PERCENTILES
        }

        if not (
            values["p50"]
            <= values["p99"]
            <= values["p99.9"]
        ):
            raise SampleError("invalid_metrics")

        selected[command] = values

    return selected


def select_latency_events(rows):
    if not isinstance(rows, (list, tuple)):
        raise SampleError("invalid_metrics")

    selected = {}

    for row in rows:

        if (
            not isinstance(row, (list, tuple))
            or len(row) != 4
        ):
            raise SampleError("invalid_metrics")

        event, timestamp, latest, maximum = row

        if not isinstance(event, str):
            raise SampleError("invalid_metrics")

        # Unknown names are never exported.
        if event not in LATENCY_EVENTS:
            continue

        if event in selected:
            raise SampleError("invalid_metrics")

        latest = integer(latest)
        maximum = integer(maximum)

        if latest > maximum:
            raise SampleError("invalid_metrics")

        selected[event] = {
            "event": event,
            "timestamp_unix": integer(timestamp),
            "latest_ms": latest,
            "maximum_ms": maximum,
        }

    return [
        selected[event]
        for event in sorted(selected)
    ]


def select_oom_errors(data):
    data = mapping(data)

    # Redis does not list an error category until
    # errors of that category have occurred.

    if "errorstat_OOM" not in data:
        return 0

    return integer(
        mapping(data["errorstat_OOM"]).get("count")
    )


def collect(client):

    started = time.monotonic()

    if client.ping() is not True:
        raise SampleError("ping_failed")

    ping_rtt_ms = (
        time.monotonic() - started
    ) * 1000

    epoch_before, uptime_before = server_identity(
        client.info("server")
    )

    observations = {
        section: mapping(client.info(section))
        for section in SECTIONS
    }

    latest = client.execute_command(
        "LATENCY", "LATEST"
    )

    epoch_after, uptime_after = server_identity(
        client.info("server")
    )

    # Reject samples spanning an observed restart.
    if (
        epoch_before != epoch_after
        or uptime_after < uptime_before
    ):
        raise SampleError("epoch_changed")

    gauges = select_fields(
        observations, GAUGES
    )

    gauges["uptime_in_seconds"] = uptime_after

    counters = select_fields(
        observations, COUNTERS
    )

    counters["oom_errors"] = select_oom_errors(
        observations["errorstats"]
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "collected_at": utc_now(),
        "status": "ok",
        "redis_epoch": epoch_after,
        "availability": {
            "ping": True,
            "ping_rtt_ms": round(ping_rtt_ms, 3),
        },
        "gauges": gauges,
        "counters": counters,
        "commandstats": select_commandstats(
            observations["commandstats"]
        ),
        "latency_percentiles_us": select_percentiles(
            observations["latencystats"]
        ),
        "latency_events": select_latency_events(
            latest
        ),
    }


def error_sample(code):
    return {
        "schema_version": SCHEMA_VERSION,
        "collected_at": utc_now(),
        "status": "error",
        "error_code": code,
    }


def safe_collect(client):
    try:
        return collect(client)

    except SampleError as exc:

        code = exc.args[0] if exc.args else None

        if code not in ERROR_CODES:
            code = "collection_failed"

        return error_sample(code)

    except Exception:

        # Never expose exception messages,
        # credentials, URLs or tracebacks.
        return error_sample("collection_failed")


def serialize(sample):
    return json.dumps(
        sample,
        ensure_ascii=True,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def main():

    # Prevent dependency logging from bypassing
    # the controlled collector output.
    logging.disable(logging.CRITICAL)

    try:
        from redis import Redis
        from redis.backoff import NoBackoff
        from redis.retry import Retry
        from redis.maint_notifications import (
            MaintNotificationsConfig,
        )

        username = os.environ["REDIS_MONITOR_USERNAME"]
        password = os.environ["REDIS_MONITOR_PASSWORD"]

        if username != MONITOR_USERNAME or not password:
            raise ValueError("invalid configuration")

        with Redis(
            host="redis",
            port=6379,
            db=0,
            username=username,
            password=password,
            protocol=2,
            decode_responses=True,
            socket_connect_timeout=1,
            socket_timeout=1,
            socket_keepalive=True,
            health_check_interval=0,
            max_connections=1,
            retry=Retry(NoBackoff(), 0),
            maint_notifications_config=(
                MaintNotificationsConfig(enabled=False)
            ),
        ) as client:

            sample = safe_collect(client)

    except Exception:

        sample = error_sample("collection_failed")

    print(serialize(sample))

    return 0 if sample["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
