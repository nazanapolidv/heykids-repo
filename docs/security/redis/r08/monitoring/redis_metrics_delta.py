"""Stateful processing of sanitized Redis metric samples.

No Redis connection, credentials or external dependencies
are required.
"""

import copy
import re

from datetime import datetime

from redis_metrics_collector import (
    GAUGES,
    COUNTERS,
    COMMANDS,
    PERCENTILES,
    ERROR_CODES,
    integer,
    number,
    mapping,
    select_latency_events,
)


DELTA_SCHEMA_VERSION = "1.0"

DEFAULT_MAX_INTERVAL = 90

VALID_ERROR_CODES = ERROR_CODES | {
    "collection_failed",
}

GAUGE_FIELDS = {
    name
    for names in GAUGES.values()
    for name in names
} | {"uptime_in_seconds"}

COUNTER_FIELDS = {
    name
    for names in COUNTERS.values()
    for name in names
} | {"oom_errors"}

CPU_FIELDS = set(COUNTERS["cpu"])

SUCCESS_FIELDS = {
    "schema_version",
    "collected_at",
    "status",
    "redis_epoch",
    "availability",
    "gauges",
    "counters",
    "commandstats",
    "latency_percentiles_us",
    "latency_events",
}

ERROR_FIELDS = {
    "schema_version",
    "collected_at",
    "status",
    "error_code",
}

COMMAND_COUNTER_FIELDS = {
    "calls",
    "usec",
    "rejected_calls",
    "failed_calls",
}

EVENT_FIELDS = {
    "event",
    "timestamp_unix",
    "latest_ms",
    "maximum_ms",
}


def parse_timestamp(value):

    if not isinstance(value, str):
        raise ValueError("invalid timestamp")

    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",
        value,
    ):
        raise ValueError("invalid timestamp")

    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )


def counter_value(name, value):

    if name in CPU_FIELDS:
        return number(value)

    return integer(value)


def validate_sample(sample):

    sample = mapping(sample)

    if sample.get("schema_version") != "1.0":
        raise ValueError("unsupported sample schema")

    timestamp = parse_timestamp(
        sample.get("collected_at")
    )

    status = sample.get("status")

    if status == "error":

        if set(sample) != ERROR_FIELDS:
            raise ValueError("invalid error sample")

        if sample["error_code"] not in VALID_ERROR_CODES:
            raise ValueError("invalid error code")

        return copy.deepcopy(sample), timestamp

    if status != "ok":
        raise ValueError("invalid status")

    if set(sample) != SUCCESS_FIELDS:
        raise ValueError("invalid sample fields")

    epoch = sample["redis_epoch"]

    if (
        not isinstance(epoch, str)
        or not re.fullmatch(r"[a-f0-9]{64}", epoch)
    ):
        raise ValueError("invalid epoch")

    availability = mapping(sample["availability"])

    if set(availability) != {"ping", "ping_rtt_ms"}:
        raise ValueError("invalid availability")

    if availability["ping"] is not True:
        raise ValueError("invalid ping")

    number(availability["ping_rtt_ms"])

    gauges = mapping(sample["gauges"])

    if set(gauges) != GAUGE_FIELDS:
        raise ValueError("invalid gauge fields")

    for value in gauges.values():
        integer(value)

    counters = mapping(sample["counters"])

    if set(counters) != COUNTER_FIELDS:
        raise ValueError("invalid counter fields")

    for name, value in counters.items():
        counter_value(name, value)

    commandstats = mapping(sample["commandstats"])

    for command, fields in commandstats.items():

        if command not in COMMANDS:
            raise ValueError("invalid command")

        fields = mapping(fields)

        if not {"calls", "usec"}.issubset(fields):
            raise ValueError("missing command counters")

        if not set(fields).issubset(
            COMMAND_COUNTER_FIELDS
        ):
            raise ValueError("invalid command counters")

        for value in fields.values():
            integer(value)

    percentiles = mapping(
        sample["latency_percentiles_us"]
    )

    for command, fields in percentiles.items():

        if command not in COMMANDS:
            raise ValueError("invalid latency command")

        fields = mapping(fields)

        if set(fields) != set(PERCENTILES):
            raise ValueError("invalid percentile fields")

        for value in fields.values():
            number(value)

        if not (
            fields["p50"]
            <= fields["p99"]
            <= fields["p99.9"]
        ):
            raise ValueError("invalid percentile order")

    events = sample["latency_events"]

    if not isinstance(events, list):
        raise ValueError("invalid event collection")

    rows = []

    for event in events:

        event = mapping(event)

        if set(event) != EVENT_FIELDS:
            raise ValueError("invalid event fields")

        rows.append([
            event["event"],
            event["timestamp_unix"],
            event["latest_ms"],
            event["maximum_ms"],
        ])

    if select_latency_events(rows) != events:
        raise ValueError("invalid latency events")

    return copy.deepcopy(sample), timestamp


def command_discontinuity(previous, current):

    for command, old_fields in previous.items():

        if command not in current:
            return True

        new_fields = current[command]

        if set(old_fields) != set(new_fields):
            return True

        if any(
            new_fields[name] < old_fields[name]
            for name in old_fields
        ):
            return True

    return False


class DeltaProcessor:

    def __init__(
        self,
        max_interval_seconds=DEFAULT_MAX_INTERVAL,
    ):

        if (
            type(max_interval_seconds) is not int
            or max_interval_seconds <= 0
        ):
            raise ValueError("invalid maximum interval")

        self.max_interval_seconds = (
            max_interval_seconds
        )

        self._last_seen = None
        self._last_seen_time = None

        self._baseline = None
        self._baseline_time = None

        self._failed_captures = 0

    def _clear_baseline(self):

        self._baseline = None
        self._baseline_time = None

        self._failed_captures = 0

    def _set_baseline(self, sample, timestamp):

        self._baseline = sample
        self._baseline_time = timestamp

        self._failed_captures = 0

    def _result(
        self,
        status,
        reason,
        sample=None,
        **fields,
    ):

        result = {
            "delta_schema_version": (
                DELTA_SCHEMA_VERSION
            ),
            "status": status,
            "reason": reason,
        }

        if sample is not None:
            result["collected_at"] = (
                sample["collected_at"]
            )

        result.update(fields)

        return result

    def process(self, sample):

        try:
            sample, timestamp = validate_sample(sample)

        except Exception:

            # Never return untrusted input or exception
            # details. Rebaseline after invalid input.
            self._clear_baseline()

            return self._result(
                "invalid",
                "invalid_sample",
            )

        if self._last_seen_time is not None:

            if timestamp < self._last_seen_time:

                return self._result(
                    "ignored",
                    "out_of_order",
                    sample,
                )

            if timestamp == self._last_seen_time:

                if sample == self._last_seen:

                    return self._result(
                        "ignored",
                        "duplicate",
                        sample,
                    )

                # Collector timestamps have one-second
                # resolution. Ordering is ambiguous.
                self._clear_baseline()

                return self._result(
                    "discontinuity",
                    "timestamp_collision",
                    sample,
                )

        self._last_seen = sample
        self._last_seen_time = timestamp

        if sample["status"] == "error":

            if self._baseline is not None:
                self._failed_captures += 1

            return self._result(
                "error",
                "collection_error",
                sample,
                error_code=sample["error_code"],
                baseline_retained=(
                    self._baseline is not None
                ),
            )

        previous = self._baseline

        if previous is None:

            self._set_baseline(sample, timestamp)

            return self._result(
                "baseline",
                "initial_or_rebaseline",
                sample,
            )

        interval = (
            timestamp - self._baseline_time
        ).total_seconds()

        failed_captures = self._failed_captures

        reason = None

        if sample["redis_epoch"] != previous["redis_epoch"]:

            reason = "redis_epoch_changed"

        elif (
            sample["gauges"]["uptime_in_seconds"]
            < previous["gauges"]["uptime_in_seconds"]
        ):

            reason = "uptime_regressed"

        elif interval > self.max_interval_seconds:

            reason = "interval_exceeded"

        elif any(
            sample["counters"][name]
            < previous["counters"][name]
            for name in COUNTER_FIELDS
        ):

            reason = "counter_regressed"

        elif command_discontinuity(
            previous["commandstats"],
            sample["commandstats"],
        ):

            reason = "commandstats_discontinuity"

        if reason is not None:

            self._set_baseline(sample, timestamp)

            return self._result(
                "discontinuity",
                reason,
                sample,
                interval_seconds=interval,
                failed_captures=failed_captures,
            )

        assert interval > 0

        counter_deltas = {
            name: (
                sample["counters"][name]
                - previous["counters"][name]
            )
            for name in sorted(COUNTER_FIELDS)
        }

        counter_rates = {
            name: delta / interval
            for name, delta in counter_deltas.items()
        }

        old_commands = previous["commandstats"]
        new_commands = sample["commandstats"]

        newly_observed = sorted(
            set(new_commands) - set(old_commands)
        )

        command_deltas = {}

        for command, fields in new_commands.items():

            old_fields = old_commands.get(command, {})

            command_deltas[command] = {
                name: (
                    value - old_fields.get(name, 0)
                )
                for name, value in fields.items()
            }

        self._set_baseline(sample, timestamp)

        return self._result(
            "delta",
            "comparable_samples",
            sample,
            interval_seconds=interval,
            failed_captures=failed_captures,
            observation_gap=failed_captures > 0,
            counter_deltas=counter_deltas,
            counter_rates_per_second=counter_rates,
            command_deltas=command_deltas,
            newly_observed_commands=newly_observed,
        )
