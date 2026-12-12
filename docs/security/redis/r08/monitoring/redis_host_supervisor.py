"""Independent host monitoring evaluator.

This module performs no Docker operations, network
requests, file writes or credential access.

Persistent execution and publication are deliberately
outside the scope of this evaluator.
"""

import copy
import re

from redis_metrics_delta import parse_timestamp

from redis_metrics_alerts import AlertEngine

from redis_host_metrics_collector import CONTAINER_STATES


SCHEMA_VERSION = "1.0"

HOST_OK_FIELDS = {
    "host_schema_version",
    "collected_at",
    "status",
    "container_state",
    "container_epoch",
    "restart_count",
    "oom_killed",
    "configured_memory_bytes",
    "memory_limit_matches_configuration",
    "metrics",
}

HOST_ERROR_FIELDS = {
    "host_schema_version",
    "collected_at",
    "status",
    "error_code",
}

MEMORY_FIELDS = {
    "memory_current_bytes",
    "memory_limit_bytes",
    "memory_max_events",
    "oom_events",
    "oom_kill_events",
}

HEARTBEAT_FIELDS = {
    "heartbeat_schema_version",
    "completed_at",
    "runner_exit_code",
}

RULES = (
    "host_collection",
    "container_availability",
    "docker_memory",
    "docker_memory_limit",
    "monitoring_progress",
    "monitoring_integration",
)


def require(condition):

    if not condition:
        raise ValueError("invalid supervisor input")


def unsigned(value):

    require(type(value) is int and value >= 0)

    return value


def validate_host(sample):

    require(type(sample) is dict)

    require(
        sample.get("host_schema_version") == "1.0"
    )

    timestamp = parse_timestamp(
        sample.get("collected_at")
    )

    status = sample.get("status")

    if status == "error":

        require(set(sample) == HOST_ERROR_FIELDS)

        require(
            sample["error_code"]
            == "host_collection_failed"
        )

        return copy.deepcopy(sample), timestamp

    require(status == "ok")
    require(set(sample) == HOST_OK_FIELDS)

    require(
        sample["container_state"] in CONTAINER_STATES
    )

    epoch = sample["container_epoch"]

    require(
        isinstance(epoch, str)
        and re.fullmatch(r"[a-f0-9]{64}", epoch)
    )

    unsigned(sample["restart_count"])

    configured = unsigned(
        sample["configured_memory_bytes"]
    )

    require(type(sample["oom_killed"]) is bool)

    metrics = sample["metrics"]

    match = sample[
        "memory_limit_matches_configuration"
    ]

    if sample["container_state"] != "running":

        require(metrics is None)
        require(match is None)

    else:

        require(type(metrics) is dict)
        require(set(metrics) == MEMORY_FIELDS)

        for name in MEMORY_FIELDS:

            if name == "memory_limit_bytes":
                continue

            unsigned(metrics[name])

        limit = metrics["memory_limit_bytes"]

        if limit is not None:
            require(unsigned(limit) > 0)

        expected = (
            None if configured == 0 else configured
        )

        require(type(match) is bool)
        require(match == (limit == expected))

    return copy.deepcopy(sample), timestamp


def validate_heartbeat(value):

    require(type(value) is dict)
    require(set(value) == HEARTBEAT_FIELDS)

    require(
        value["heartbeat_schema_version"] == "1.0"
    )

    code = value["runner_exit_code"]

    require(
        type(code) is int
        and code in (0, 1, 2)
    )

    timestamp = parse_timestamp(
        value["completed_at"]
    )

    return copy.deepcopy(value), timestamp


class Supervisor:

    def __init__(self, policy):

        self.policy = copy.deepcopy(
            AlertEngine(policy).policy
        )

        self.states = {
            name: "unknown"
            for name in RULES
        }

        self.first_time = None
        self.last_time = None

        self.last_host = None
        self.last_host_time = None

        self.last_ok_host = None
        self.last_running_host = None

        self.last_heartbeat = None
        self.last_heartbeat_time = None

        self.host_failures = 0
        self.host_successes = 0

        self.memory_state = "normal"

        self.reset_memory_counts()

    def reset_memory_counts(self):

        self.memory_counts = {
            "warning": 0,
            "critical": 0,
            "warning_clear": 0,
            "critical_clear": 0,
        }

    def transition(self, rule, state, events, now):

        previous = self.states[rule]

        if previous == state:
            return

        self.states[rule] = state

        # Unknown is an observation state, not a
        # successful recovery from an incident.

        if state == "unknown":
            return

        if state == "normal" and previous == "unknown":
            return

        events.append({
            "rule": rule,
            "kind": "transition",
            "severity": (
                "recovery"
                if state == "normal"
                else state
            ),
            "previous_state": previous,
            "state": state,
            "collected_at": now,
        })

    def event(
        self,
        events,
        now,
        rule,
        severity,
        value=None,
    ):

        result = {
            "rule": rule,
            "kind": "event",
            "severity": severity,
            "collected_at": now,
        }

        if value is not None:
            result["value"] = value

        events.append(result)

    def evaluate_memory(self, metrics):

        policy = self.policy["utilization"]

        current = metrics["memory_current_bytes"]
        limit = metrics["memory_limit_bytes"]

        # Integer comparisons avoid rounded percentages
        # affecting threshold boundaries.

        conditions = {
            "warning":
                current * 100
                >= limit * policy["warning_percent"],

            "critical":
                current * 100
                >= limit * policy["critical_percent"],

            "warning_clear":
                current * 100
                <= limit * policy["warning_clear_percent"],

            "critical_clear":
                current * 100
                <= limit * policy["critical_clear_percent"],
        }

        maximum = max(
            policy["warning_consecutive_samples"],
            policy["critical_consecutive_samples"],
            policy["recovery_consecutive_samples"],
        )

        for name, condition in conditions.items():

            self.memory_counts[name] = (
                min(
                    self.memory_counts[name] + 1,
                    maximum,
                )
                if condition
                else 0
            )

        counts = self.memory_counts

        warning_samples = policy[
            "warning_consecutive_samples"
        ]

        critical_samples = policy[
            "critical_consecutive_samples"
        ]

        recovery_samples = policy[
            "recovery_consecutive_samples"
        ]

        previous = self.memory_state
        current = previous

        if counts["critical"] >= critical_samples:

            current = "critical"

        elif previous == "critical":

            if counts["warning_clear"] >= recovery_samples:
                current = "normal"

            elif (
                counts["critical_clear"]
                >= recovery_samples
            ):
                current = "warning"

        elif previous == "warning":

            if counts["warning_clear"] >= recovery_samples:
                current = "normal"

        elif counts["warning"] >= warning_samples:

            current = "warning"

        if current != previous:

            self.memory_state = current
            self.reset_memory_counts()

        return self.memory_state

    def evaluate_host(
        self,
        sample,
        stamp,
        now,
        events,
        output,
    ):

        sampling = self.policy["sampling"]

        max_gap = sampling[
            "max_consecutive_gap_seconds"
        ]

        max_interval = sampling[
            "max_comparison_interval_seconds"
        ]

        availability = self.policy["availability"]

        if self.last_host_time is not None:

            if stamp < self.last_host_time:
                return

            if stamp == self.last_host_time:

                if sample != self.last_host:

                    self.reset_memory_counts()

                    self.event(
                        events,
                        now,
                        "host_timestamp_collision",
                        "warning",
                    )

                    return

                self.render_host(sample, output)
                return

            gap = (
                stamp - self.last_host_time
            ).total_seconds()

            if gap > max_gap:

                self.reset_memory_counts()

                self.host_failures = 0
                self.host_successes = 0

        self.last_host = sample
        self.last_host_time = stamp

        if sample["status"] == "error":

            self.host_successes = 0
            self.reset_memory_counts()

            critical = availability[
                "critical_consecutive_failures"
            ]

            self.host_failures = min(
                self.host_failures + 1,
                critical,
            )

            severity = (
                "critical"
                if self.host_failures >= critical
                else "warning"
            )

            if self.states["host_collection"] == "critical":
                severity = "critical"

            self.transition(
                "host_collection",
                severity,
                events,
                now,
            )

            output["host_collection"] = severity

            return

        self.host_failures = 0

        recovery = availability[
            "recovery_consecutive_successes"
        ]

        self.host_successes = min(
            self.host_successes + 1,
            recovery,
        )

        if (
            self.states["host_collection"] == "unknown"
            or self.host_successes >= recovery
        ):

            self.transition(
                "host_collection",
                "normal",
                events,
                now,
            )

        previous = self.last_ok_host

        epoch_changed = (
            previous is not None
            and previous["container_epoch"]
            != sample["container_epoch"]
        )

        restart_increased = (
            previous is not None
            and sample["restart_count"]
            > previous["restart_count"]
        )

        if epoch_changed or restart_increased:

            self.event(
                events,
                now,
                "docker_container_restart",
                "critical",
            )

            self.reset_memory_counts()

            self.last_running_host = None

        # Docker's OOMKilled flag may remain true.
        # Alert only on first observation or a new
        # transition/epoch, not on every sample.

        new_oom_flag = (
            sample["oom_killed"]
            and (
                previous is None
                or epoch_changed
                or not previous["oom_killed"]
            )
        )

        self.last_ok_host = sample

        running = (
            sample["container_state"] == "running"
        )

        self.transition(
            "container_availability",
            "normal" if running else "critical",
            events,
            now,
        )

        if not running:

            self.reset_memory_counts()

            if new_oom_flag:

                self.event(
                    events,
                    now,
                    "docker_oom_kill",
                    "critical",
                )

            self.render_host(sample, output)

            return

        metrics = sample["metrics"]

        expected = self.policy["expected_limits"][
            "docker_memory_limit_bytes"
        ]

        limit_valid = (
            sample["memory_limit_matches_configuration"]
            and sample["configured_memory_bytes"]
            == expected
            and metrics["memory_limit_bytes"] == expected
        )

        self.transition(
            "docker_memory_limit",
            "normal" if limit_valid else "warning",
            events,
            now,
        )

        if limit_valid:

            memory_state = self.evaluate_memory(
                metrics
            )

            self.transition(
                "docker_memory",
                memory_state,
                events,
                now,
            )

        else:

            self.reset_memory_counts()

        # Compare cgroup counters only within the
        # same observed container epoch and interval.

        previous_running = self.last_running_host

        kill_delta = 0
        oom_delta = 0

        if previous_running is not None:

            elapsed = (
                stamp
                - parse_timestamp(
                    previous_running["collected_at"]
                )
            ).total_seconds()

            before = previous_running["metrics"]

            counter_names = (
                "memory_max_events",
                "oom_events",
                "oom_kill_events",
            )

            comparable = (
                previous_running["container_epoch"]
                == sample["container_epoch"]
                and 0 < elapsed <= max_interval
            )

            if comparable:

                if any(
                    metrics[name] < before[name]
                    for name in counter_names
                ):

                    self.event(
                        events,
                        now,
                        "host_counter_discontinuity",
                        "warning",
                    )

                else:

                    kill_delta = (
                        metrics["oom_kill_events"]
                        - before["oom_kill_events"]
                    )

                    oom_delta = (
                        metrics["oom_events"]
                        - before["oom_events"]
                    )

            elif elapsed > max_interval:

                self.event(
                    events,
                    now,
                    "host_comparison_gap",
                    "warning",
                )

        if kill_delta > 0 or new_oom_flag:

            self.event(
                events,
                now,
                "docker_oom_kill",
                "critical",
                kill_delta if kill_delta > 0 else None,
            )

        elif oom_delta > 0:

            self.event(
                events,
                now,
                "docker_oom_pressure",
                "critical",
                oom_delta,
            )

        self.last_running_host = sample

        self.render_host(sample, output)

    def render_host(self, sample, output):

        output["host_collection"] = (
            self.states["host_collection"]
        )

        if sample["status"] != "ok":
            return

        output["container_availability"] = (
            self.states["container_availability"]
        )

        if sample["container_state"] != "running":
            return

        output["docker_memory_limit"] = (
            self.states["docker_memory_limit"]
        )

        if self.states["docker_memory_limit"] == "normal":

            output["docker_memory"] = (
                self.states["docker_memory"]
            )

    def evaluate_heartbeat(
        self,
        heartbeat,
        clock,
        now,
        events,
        output,
    ):

        stale_after = self.policy["sampling"][
            "stale_after_seconds"
        ]

        if heartbeat is None:

            reference = (
                self.last_heartbeat_time
                or self.first_time
            )

            age = (
                clock - reference
            ).total_seconds()

            if age > stale_after:

                self.transition(
                    "monitoring_progress",
                    "critical",
                    events,
                    now,
                )

                output["monitoring_progress"] = "critical"

            elif (
                self.states["monitoring_progress"]
                == "critical"
            ):

                output["monitoring_progress"] = "critical"

            return

        try:

            heartbeat, stamp = validate_heartbeat(
                heartbeat
            )

            require(stamp <= clock)

            if self.last_heartbeat_time is not None:

                require(
                    stamp >= self.last_heartbeat_time
                )

                if stamp == self.last_heartbeat_time:

                    require(
                        heartbeat == self.last_heartbeat
                    )

        except Exception:

            self.transition(
                "monitoring_progress",
                "critical",
                events,
                now,
            )

            output["monitoring_progress"] = "critical"

            return

        self.last_heartbeat = heartbeat
        self.last_heartbeat_time = stamp

        age = (clock - stamp).total_seconds()

        if age > stale_after:

            self.transition(
                "monitoring_progress",
                "critical",
                events,
                now,
            )

            output["monitoring_progress"] = "critical"

            return

        self.transition(
            "monitoring_progress",
            "normal",
            events,
            now,
        )

        output["monitoring_progress"] = "normal"

        integration = (
            "critical"
            if heartbeat["runner_exit_code"] == 1
            else "normal"
        )

        self.transition(
            "monitoring_integration",
            integration,
            events,
            now,
        )

        output["monitoring_integration"] = integration

    def evaluate(self, host, heartbeat, now):

        try:

            clock = parse_timestamp(now)

            if self.last_time is not None:

                require(clock >= self.last_time)

        except Exception:

            return {
                "supervisor_schema_version":
                    SCHEMA_VERSION,

                "status": "error",

                "error_code":
                    "invalid_supervisor_clock",
            }

        if self.first_time is None:

            self.first_time = clock

        self.last_time = clock

        events = []

        output = {
            name: "unknown"
            for name in RULES
        }

        stale_after = self.policy["sampling"][
            "stale_after_seconds"
        ]

        validated = None
        stamp = None

        try:

            validated, stamp = validate_host(host)

            require(stamp <= clock)

        except Exception:

            validated = None

        if validated is None:

            self.reset_memory_counts()

            self.host_failures = 0
            self.host_successes = 0

            reference = (
                self.last_host_time
                or self.first_time
            )

            age = (
                clock - reference
            ).total_seconds()

            severity = (
                "critical"
                if age > stale_after
                or self.states["host_collection"]
                == "critical"
                else "warning"
            )

            self.transition(
                "host_collection",
                severity,
                events,
                now,
            )

            output["host_collection"] = severity

        elif (
            clock - stamp
        ).total_seconds() > stale_after:

            self.reset_memory_counts()

            self.host_failures = 0
            self.host_successes = 0

            self.transition(
                "host_collection",
                "critical",
                events,
                now,
            )

            output["host_collection"] = "critical"

        else:

            self.evaluate_host(
                validated,
                stamp,
                now,
                events,
                output,
            )

        self.evaluate_heartbeat(
            heartbeat,
            clock,
            now,
            events,
            output,
        )

        return {
            "supervisor_schema_version":
                SCHEMA_VERSION,

            "status": "evaluated",

            "collected_at": now,

            "resource_states": output,

            "events": events,
        }
