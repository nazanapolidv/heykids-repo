"""Operational Redis alert evaluation.

The engine consumes sanitized collector samples and trusted
internal delta processor results. No network or credentials
are required.

State is currently maintained in memory.
"""

import copy
import json
import math

from pathlib import Path

from redis_metrics_collector import (
    LATENCY_EVENTS,
    number,
)

from redis_metrics_delta import (
    COUNTER_FIELDS,
    counter_value,
    validate_sample,
)

from redis_metrics_state import (
    unique_object,
    reject_constant,
)


ALERT_SCHEMA_VERSION = "1.0"

RESOURCE_NAMES = (
    "redis_connections",
    "redis_memory",
    "redis_client_memory",
    "ping_rtt_ms",
)

COUNTER_RULES = {
    "oom_errors",
    "evicted_keys",
    "evicted_clients",
    "rejected_connections",
    "acl_access_denied_auth",
    "acl_access_denied_cmd",
    "acl_access_denied_key",
    "acl_access_denied_channel",
    "client_query_buffer_limit_disconnections",
    "client_output_buffer_limit_disconnections",
}

DISCONTINUITY_RULES = {
    "redis_epoch_changed",
    "uptime_regressed",
    "counter_regressed",
    "commandstats_discontinuity",
    "interval_exceeded",
    "timestamp_collision",
    "invalid_sample",
}

STATE_RULES = {
    "corrupt_reinitialized",
    "policy_reinitialized",
    "state_busy",
    "unsafe_state",
    "state_io_failed",
    "state_processing_failed",
    "invalid_policy",
}

REINITIALIZATION_STATES = {
    "corrupt_reinitialized",
    "policy_reinitialized",
}


def require(condition):

    if not condition:
        raise ValueError("invalid alert policy or input")


def positive_integer(value):

    require(type(value) is int and value > 0)

    return value


def severity_map(data, expected):

    require(type(data) is dict)
    require(set(data) == expected)

    require(all(
        value in ("warning", "critical")
        for value in data.values()
    ))


def validate_policy(policy):

    policy = copy.deepcopy(policy)

    require(policy["policy_version"] == "1.0")
    require(policy["status"] == "provisional_qa")

    sampling = policy["sampling"]

    for name in (
        "interval_seconds",
        "max_comparison_interval_seconds",
        "max_consecutive_gap_seconds",
        "stale_after_seconds",
    ):
        positive_integer(sampling[name])

    require(
        sampling["interval_seconds"]
        < sampling["max_consecutive_gap_seconds"]
        <= sampling["max_comparison_interval_seconds"]
    )

    utilization = policy["utilization"]

    require(
        0
        < number(utilization["warning_clear_percent"])
        < number(utilization["warning_percent"])
        < number(utilization["critical_clear_percent"])
        < number(utilization["critical_percent"])
        <= 100
    )

    for name in (
        "warning_consecutive_samples",
        "critical_consecutive_samples",
        "recovery_consecutive_samples",
    ):
        positive_integer(utilization[name])

    resources = utilization["resources"]

    expected_resources = {
        "redis_connections": (
            "connected_clients",
            "maxclients",
        ),
        "redis_memory": (
            "used_memory",
            "maxmemory",
        ),
    }

    for name, (metric, limit_metric) in (
        expected_resources.items()
    ):

        rule = resources[name]

        require(rule["source"] == "redis")
        require(rule["metric"] == metric)
        require(rule["limit_metric"] == limit_metric)

    client_memory = resources["redis_client_memory"]

    require(client_memory["source"] == "redis")
    require(client_memory["metric"] == "mem_clients_normal")

    limits = policy["expected_limits"]

    for name in (
        "redis_maxclients",
        "redis_maxmemory_bytes",
        "redis_maxmemory_clients_bytes",
        "docker_memory_limit_bytes",
    ):
        positive_integer(limits[name])

    require(
        client_memory["configured_limit_bytes"]
        == limits["redis_maxmemory_clients_bytes"]
    )

    require(
        resources["docker_memory"]["status"]
        == "pending_host_collector"
    )

    require(
        policy["host_events"]["docker_oom_kill"]["status"]
        == "pending_host_collector"
    )

    counters = policy["counter_events"]

    require(set(counters) == COUNTER_RULES)
    require(set(counters).issubset(COUNTER_FIELDS))

    for rule in counters.values():

        critical = positive_integer(
            rule["critical_delta"]
        )

        warning = rule["warning_delta"]

        if warning is not None:

            require(
                positive_integer(warning) < critical
            )

    availability = policy["availability"]

    require(
        positive_integer(
            availability["warning_consecutive_failures"]
        )
        < positive_integer(
            availability["critical_consecutive_failures"]
        )
    )

    positive_integer(
        availability["recovery_consecutive_successes"]
    )

    require(
        availability["stale_detection_source"]
        == "external_supervisor"
    )

    rtt = policy["latency"]["ping_rtt_ms"]

    require(
        0
        < number(rtt["warning_clear"])
        < number(rtt["warning"])
        < number(rtt["critical_clear"])
        < number(rtt["critical"])
    )

    for name in (
        "warning_consecutive_samples",
        "critical_consecutive_samples",
        "recovery_consecutive_samples",
    ):
        positive_integer(rtt[name])

    server_events = policy["latency"]["server_events"]

    require(
        0
        < positive_integer(server_events["warning_ms"])
        < positive_integer(server_events["critical_ms"])
    )

    positive_integer(
        server_events["max_event_age_seconds"]
    )

    require(
        server_events["severity_value"] == "latest_ms"
    )

    require(
        set(server_events["allowed_events"])
        == set(LATENCY_EVENTS)
    )

    require(
        policy["latency"]["command_percentiles"]["mode"]
        == "diagnostic_only"
    )

    severity_map(
        policy["discontinuities"],
        DISCONTINUITY_RULES,
    )

    severity_map(
        policy["state_events"],
        STATE_RULES,
    )

    notifications = policy["notification"]

    require(
        notifications["mode"] == "local_structured_events"
    )

    require(
        notifications["external_delivery_enabled"]
        is False
    )

    for name in (
        "emit_on_state_transition",
        "emit_on_new_counter_delta",
        "emit_on_new_latency_event",
    ):
        require(notifications[name] is True)

    return policy


def load_policy(path):

    raw = Path(path).read_bytes()

    require(len(raw) <= 65536)

    policy = json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique_object,
        parse_constant=reject_constant,
    )

    return validate_policy(policy)


def make_event(
    rule,
    severity,
    kind,
    timestamp=None,
    **fields,
):

    event = {
        "rule": rule,
        "severity": severity,
        "kind": kind,
    }

    if timestamp is not None:
        event["collected_at"] = timestamp

    event.update(fields)

    return event


class ThresholdTrack:

    """Confirmed severity and consecutive observations."""

    def __init__(self):

        self.state = "normal"

        self.break_sequence()

    def break_sequence(self):

        self.warning_count = 0
        self.critical_count = 0
        self.warning_clear_count = 0
        self.critical_clear_count = 0

    def update(self, value, rule):

        self.warning_count = (
            self.warning_count + 1
            if value >= rule["warning"]
            else 0
        )

        self.critical_count = (
            self.critical_count + 1
            if value >= rule["critical"]
            else 0
        )

        self.warning_clear_count = (
            self.warning_clear_count + 1
            if value <= rule["warning_clear"]
            else 0
        )

        self.critical_clear_count = (
            self.critical_clear_count + 1
            if value <= rule["critical_clear"]
            else 0
        )

        previous = self.state

        recovery_count = rule[
            "recovery_consecutive_samples"
        ]

        if (
            self.state != "critical"
            and self.critical_count
            >= rule["critical_consecutive_samples"]
        ):

            self.state = "critical"

        elif self.state == "critical":

            if self.warning_clear_count >= recovery_count:

                self.state = "normal"

            elif self.critical_clear_count >= recovery_count:

                self.state = "warning"

        elif self.state == "warning":

            if self.warning_clear_count >= recovery_count:

                self.state = "normal"

        elif (
            self.warning_count
            >= rule["warning_consecutive_samples"]
        ):

            self.state = "warning"

        if self.state != previous:

            self.break_sequence()

            return previous, self.state

        return None


class AlertEngine:

    def __init__(self, policy):

        self.policy = validate_policy(policy)

        self.tracks = {
            name: ThresholdTrack()
            for name in RESOURCE_NAMES
        }

        self.resource_states = {
            name: "unknown"
            for name in RESOURCE_NAMES
        }

        self.availability_state = "normal"
        self.availability_observed = False

        self.failures = 0
        self.successes = 0

        self.last_time = None
        self.last_collision = None

        self.epoch = None

        # At most one timestamp per allowed event type.
        self.latency_seen = {}

    def break_sequences(self):

        for track in self.tracks.values():
            track.break_sequence()

        self.failures = 0
        self.successes = 0

    def unknown_resources(self):

        for name, track in self.tracks.items():

            track.break_sequence()

            self.resource_states[name] = "unknown"

    def output(self, events, status="evaluated", **extra):

        result = {
            "alert_schema_version": ALERT_SCHEMA_VERSION,
            "status": status,
            "events": events,
            "resource_states": dict(self.resource_states),
            "availability_state": (
                self.availability_state
                if self.availability_observed
                else "unknown"
            ),
            "host_monitoring": "pending",
        }

        result.update(extra)

        return result

    def invalid_input(self):

        self.break_sequences()
        self.unknown_resources()

        self.availability_observed = False

        return self.output(
            [
                make_event(
                    "invalid_sample",
                    self.policy["discontinuities"][
                        "invalid_sample"
                    ],
                    "discontinuity",
                )
            ],
            status="invalid",
        )

    def state_failure(self, code):

        if (
            code not in STATE_RULES
            or code in REINITIALIZATION_STATES
        ):
            code = "state_processing_failed"

        self.break_sequences()
        self.unknown_resources()

        self.availability_observed = False

        return self.output(
            [
                make_event(
                    code,
                    self.policy["state_events"][code],
                    "state",
                )
            ],
            status="state_error",
        )

    def evaluate_availability(
        self,
        successful,
        timestamp,
        events,
    ):

        rule = self.policy["availability"]

        previous = self.availability_state

        self.availability_observed = True

        if successful:

            self.failures = 0
            self.successes += 1

            if (
                self.successes
                >= rule["recovery_consecutive_successes"]
            ):
                self.availability_state = "normal"

        else:

            self.successes = 0
            self.failures += 1

            if (
                self.failures
                >= rule["critical_consecutive_failures"]
            ):

                self.availability_state = "critical"

            elif (
                previous == "normal"
                and self.failures
                >= rule["warning_consecutive_failures"]
            ):

                self.availability_state = "warning"

        if previous != self.availability_state:

            events.append(make_event(
                "collection_availability",
                (
                    "recovery"
                    if self.availability_state == "normal"
                    else self.availability_state
                ),
                "transition",
                timestamp,
                previous_state=previous,
                state=self.availability_state,
            ))

    def evaluate_resources(self, sample, events):

        gauges = sample["gauges"]
        limits = self.policy["expected_limits"]

        utilization = self.policy["utilization"]

        rule = {
            "warning": utilization["warning_percent"],
            "critical": utilization["critical_percent"],
            "warning_clear":
                utilization["warning_clear_percent"],
            "critical_clear":
                utilization["critical_clear_percent"],
        }

        for name in (
            "warning_consecutive_samples",
            "critical_consecutive_samples",
            "recovery_consecutive_samples",
        ):
            rule[name] = utilization[name]

        inputs = {
            "redis_connections": (
                gauges["connected_clients"],
                gauges["maxclients"],
                limits["redis_maxclients"],
            ),

            "redis_memory": (
                gauges["used_memory"],
                gauges["maxmemory"],
                limits["redis_maxmemory_bytes"],
            ),

            "redis_client_memory": (
                gauges["mem_clients_normal"],
                limits["redis_maxmemory_clients_bytes"],
                limits["redis_maxmemory_clients_bytes"],
            ),
        }

        mismatches = []

        values = {}

        for name, (value, limit, expected) in inputs.items():

            if limit <= 0 or limit != expected:

                self.tracks[name].break_sequence()
                self.resource_states[name] = "unknown"

                mismatches.append(name)

                continue

            values[name] = (
                value * 100 / limit,
                rule,
            )

        values["ping_rtt_ms"] = (
            sample["availability"]["ping_rtt_ms"],
            self.policy["latency"]["ping_rtt_ms"],
        )

        for name, (value, threshold) in values.items():

            transition = self.tracks[name].update(
                value,
                threshold,
            )

            self.resource_states[name] = (
                self.tracks[name].state
            )

            if transition is None:
                continue

            previous, current = transition

            events.append(make_event(
                name,
                (
                    "recovery"
                    if current == "normal"
                    else current
                ),
                "transition",
                sample["collected_at"],
                previous_state=previous,
                state=current,
                value=round(value, 3),
            ))

        return mismatches

    def evaluate_counters(self, delta, timestamp, events):

        rules = self.policy["counter_events"]

        for name in sorted(rules):

            rule = rules[name]

            value = delta["counter_deltas"][name]

            warning = rule["warning_delta"]

            severity = None

            if value >= rule["critical_delta"]:

                severity = "critical"

            elif warning is not None and value >= warning:

                severity = "warning"

            if severity is not None:

                events.append(make_event(
                    name,
                    severity,
                    "counter",
                    timestamp,
                    value=value,
                    interval_seconds=delta[
                        "interval_seconds"
                    ],
                    observation_gap=delta[
                        "observation_gap"
                    ],
                ))

    def evaluate_latency(
        self,
        sample,
        timestamp,
        events,
    ):

        rule = self.policy["latency"]["server_events"]

        now = int(timestamp.timestamp())

        for event in sample["latency_events"]:

            name = event["event"]
            event_time = event["timestamp_unix"]

            age = now - event_time

            if not (
                0 <= age <= rule["max_event_age_seconds"]
            ):
                continue

            if (
                event_time
                <= self.latency_seen.get(name, -1)
            ):
                continue

            self.latency_seen[name] = event_time

            value = event["latest_ms"]

            if value >= rule["critical_ms"]:

                severity = "critical"

            elif value >= rule["warning_ms"]:

                severity = "warning"

            else:

                continue

            events.append(make_event(
                "latency_" + name,
                severity,
                "latency",
                sample["collected_at"],
                value=value,
                event_timestamp_unix=event_time,
            ))

    def evaluate(self, sample, envelope):

        """Evaluate trusted output from the delta/state layer.

        This is not yet a persistent service entry point.
        """

        try:

            require(type(envelope) is dict)

            state_status = envelope["state_status"]

            if state_status == "error":

                code = envelope.get("error_code")

                require(isinstance(code, str))

                return self.state_failure(code)

            require(state_status in {
                "new",
                "restored",
                *REINITIALIZATION_STATES,
            })

            delta = envelope["result"]

            require(type(delta) is dict)
            require(delta["delta_schema_version"] == "1.0")

            status = delta["status"]

            if status == "invalid":
                return self.invalid_input()

            sample, timestamp = validate_sample(sample)

            stamp = sample["collected_at"]

            require(delta.get("collected_at") == stamp)

            reason = delta["reason"]

            if status == "ignored":

                require(reason in {
                    "duplicate",
                    "out_of_order",
                })

                return self.output([], status="ignored")

            if status == "discontinuity":

                require(reason in DISCONTINUITY_RULES)
                require(reason != "invalid_sample")

            elif status == "delta":

                require(reason == "comparable_samples")
                require(sample["status"] == "ok")

                interval = number(delta["interval_seconds"])

                require(
                    0 < interval
                    <= self.policy["sampling"][
                        "max_comparison_interval_seconds"
                    ]
                )

                values = delta["counter_deltas"]

                require(type(values) is dict)
                require(set(values) == COUNTER_FIELDS)

                for name, value in values.items():
                    counter_value(name, value)

                require(
                    type(delta["observation_gap"]) is bool
                )

            elif status == "baseline":

                require(reason == "initial_or_rebaseline")
                require(sample["status"] == "ok")

            elif status == "error":

                require(reason == "collection_error")
                require(sample["status"] == "error")

                require(
                    delta["error_code"]
                    == sample["error_code"]
                )

            else:

                raise ValueError("invalid delta status")

            # Timestamp collisions are handled separately.
            # Do not use either observation to confirm a
            # resource or availability transition.

            if (
                status == "discontinuity"
                and reason == "timestamp_collision"
            ):

                if (
                    self.last_time is not None
                    and timestamp < self.last_time
                ):
                    return self.output([], status="ignored")

                if timestamp == self.last_collision:

                    return self.output([], status="ignored")

                self.last_collision = timestamp
                self.last_time = timestamp

                self.break_sequences()
                self.unknown_resources()

                self.availability_observed = False

                return self.output([
                    make_event(
                        reason,
                        self.policy["discontinuities"][reason],
                        "discontinuity",
                        stamp,
                    )
                ])

            if (
                self.last_time is not None
                and timestamp <= self.last_time
            ):
                return self.output([], status="ignored")

            if self.last_time is not None:

                gap = (
                    timestamp - self.last_time
                ).total_seconds()

                if (
                    gap
                    > self.policy["sampling"][
                        "max_consecutive_gap_seconds"
                    ]
                ):
                    self.break_sequences()

            self.last_time = timestamp

            events = []

            if state_status in REINITIALIZATION_STATES:

                self.break_sequences()
                self.unknown_resources()

                events.append(make_event(
                    state_status,
                    self.policy["state_events"][state_status],
                    "state",
                    stamp,
                ))

            if sample["status"] == "error":

                self.unknown_resources()

                self.evaluate_availability(
                    False,
                    stamp,
                    events,
                )

                return self.output(events)

            epoch_changed = (
                self.epoch is not None
                and self.epoch != sample["redis_epoch"]
            )

            if epoch_changed or (
                status == "discontinuity"
                and reason == "redis_epoch_changed"
            ):

                # Never treat a restart as a recovery.
                self.tracks = {
                    name: ThresholdTrack()
                    for name in RESOURCE_NAMES
                }

                self.unknown_resources()
                self.break_sequences()

                self.latency_seen.clear()

                events.append(make_event(
                    "redis_epoch_changed",
                    self.policy["discontinuities"][
                        "redis_epoch_changed"
                    ],
                    "discontinuity",
                    stamp,
                ))

            elif status == "discontinuity":

                self.break_sequences()

                events.append(make_event(
                    reason,
                    self.policy["discontinuities"][reason],
                    "discontinuity",
                    stamp,
                ))

            self.epoch = sample["redis_epoch"]

            self.evaluate_availability(
                True,
                stamp,
                events,
            )

            mismatches = self.evaluate_resources(
                sample,
                events,
            )

            if (
                status == "delta"
                and not epoch_changed
                and state_status
                not in REINITIALIZATION_STATES
            ):

                self.evaluate_counters(
                    delta,
                    stamp,
                    events,
                )

            self.evaluate_latency(
                sample,
                timestamp,
                events,
            )

            return self.output(
                events,
                limit_mismatches=mismatches,
            )

        except Exception:

            # Never expose unvalidated input or tracebacks.
            return self.invalid_input()
