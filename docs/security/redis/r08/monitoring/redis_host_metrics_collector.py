"""Read-only Docker and cgroup v2 metrics collector.

Linux host execution only. Requires authorized access to
the selected local Docker daemon.
"""

import hashlib
import json
import os
import re
import subprocess
import sys

from datetime import datetime, timezone
from pathlib import Path


SCHEMA_VERSION = "1.0"

CGROUP_ROOT = Path("/sys/fs/cgroup")

CONTAINER_ID_PATTERN = re.compile(r"[a-f0-9]{64}")

CONTAINER_STATES = {
    "created",
    "running",
    "paused",
    "restarting",
    "removing",
    "exited",
    "dead",
}

INSPECT_FIELDS = (
    "container_id",
    "state",
    "pid",
    "started_at",
    "oom_killed",
    "restart_count",
    "configured_memory_bytes",
)

INSPECT_TEMPLATE = (
    "{{.Id}}|"
    "{{.State.Status}}|"
    "{{.State.Pid}}|"
    "{{.State.StartedAt}}|"
    "{{.State.OOMKilled}}|"
    "{{.RestartCount}}|"
    "{{.HostConfig.Memory}}"
)


class CollectionFailure(Exception):
    pass


def require(condition):

    if not condition:
        raise CollectionFailure()


def timestamp():

    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def unsigned(value):

    require(
        isinstance(value, str)
        and re.fullmatch(r"[0-9]+", value)
    )

    return int(value)


def serialize(value):

    return json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )


def parse_inspect(raw, expected_id):

    parts = raw.strip().split("|")

    require(len(parts) == len(INSPECT_FIELDS))

    values = dict(zip(INSPECT_FIELDS, parts))

    require(values["container_id"] == expected_id)
    require(values["state"] in CONTAINER_STATES)

    require(
        values["oom_killed"] in ("true", "false")
    )

    require(
        re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T"
            r"\d{2}:\d{2}:\d{2}"
            r"(?:\.\d{1,9})?Z",
            values["started_at"],
        )
    )

    values["oom_killed"] = (
        values["oom_killed"] == "true"
    )

    for key in (
        "pid",
        "restart_count",
        "configured_memory_bytes",
    ):
        values[key] = unsigned(values[key])

    if values["state"] == "running":
        require(values["pid"] > 0)

    return values


def inspect_container(container_id):

    require(
        isinstance(container_id, str)
        and CONTAINER_ID_PATTERN.fullmatch(container_id)
    )

    # Explicitly select the local Unix socket.
    # Do not inherit remote Docker endpoint variables.

    completed = subprocess.run(
        [
            "docker",
            "--host",
            "unix:///var/run/docker.sock",
            "container",
            "inspect",
            "--format",
            INSPECT_TEMPLATE,
            container_id,
        ],
        capture_output=True,
        text=True,
        timeout=5,
        env={
            "PATH": "/usr/bin:/bin:/usr/local/bin",
            "HOME": os.environ.get("HOME", "/"),
            "LANG": "C",
        },
    )

    require(completed.returncode == 0)
    require(not completed.stderr)

    return parse_inspect(
        completed.stdout,
        container_id,
    )


def resolve_cgroup(pid, container_id):

    require(type(pid) is int and pid > 0)

    source = Path(f"/proc/{pid}/cgroup")

    entries = [
        line[3:]
        for line in source.read_text().splitlines()
        if line.startswith("0::")
    ]

    require(len(entries) == 1)

    relative = entries[0]

    require(relative.startswith("/"))

    path = (
        CGROUP_ROOT / relative.lstrip("/")
    ).resolve(strict=True)

    root = CGROUP_ROOT.resolve(strict=True)

    require(path.is_relative_to(root))
    require(path != root)

    # Support conventional Docker systemd and
    # cgroupfs driver directory names.

    require(
        path.name in {
            container_id,
            f"docker-{container_id}.scope",
        }
    )

    require(path.is_dir())

    return path


def parse_memory_events(text):

    fields = {}

    for line in text.splitlines():

        parts = line.split()

        require(len(parts) == 2)

        name, value = parts

        require(name not in fields)

        fields[name] = unsigned(value)

    required = {"max", "oom", "oom_kill"}

    require(required.issubset(fields))

    return {
        "memory_max_events": fields["max"],
        "oom_events": fields["oom"],
        "oom_kill_events": fields["oom_kill"],
    }


def read_cgroup(pid, container_id):

    path = resolve_cgroup(pid, container_id)

    before = path.stat()

    current = unsigned(
        (path / "memory.current").read_text().strip()
    )

    limit_text = (
        path / "memory.max"
    ).read_text().strip()

    limit = (
        None
        if limit_text == "max"
        else unsigned(limit_text)
    )

    events = parse_memory_events(
        (path / "memory.events").read_text()
    )

    after_path = resolve_cgroup(pid, container_id)

    after = after_path.stat()

    require(after_path == path)

    require(
        (before.st_dev, before.st_ino)
        == (after.st_dev, after.st_ino)
    )

    return {
        "memory_current_bytes": current,
        "memory_limit_bytes": limit,
        **events,
    }


def collect(
    container_id,
    inspect=inspect_container,
    read=read_cgroup,
):

    collected_at = timestamp()

    try:

        require(
            isinstance(container_id, str)
            and CONTAINER_ID_PATTERN.fullmatch(
                container_id
            )
        )

        before = inspect(container_id)

        require(
            before["container_id"] == container_id
        )

        state = before["state"]

        require(state in CONTAINER_STATES)

        metrics = None

        if state == "running":

            metrics = read(
                before["pid"],
                container_id,
            )

        after = inspect(container_id)

        require(before == after)

        # Hash the identity and Docker start time.
        # Raw container identifiers are not exported.

        epoch = hashlib.sha256(
            (
                container_id
                + "|"
                + before["started_at"]
            ).encode("ascii")
        ).hexdigest()

        configured = before[
            "configured_memory_bytes"
        ]

        limit_match = None

        if metrics is not None:

            expected = (
                None if configured == 0
                else configured
            )

            limit_match = (
                metrics["memory_limit_bytes"]
                == expected
            )

        return {
            "host_schema_version": SCHEMA_VERSION,
            "collected_at": collected_at,
            "status": "ok",
            "container_state": state,
            "container_epoch": epoch,
            "restart_count": before["restart_count"],
            "oom_killed": before["oom_killed"],
            "configured_memory_bytes": configured,
            "memory_limit_matches_configuration": (
                limit_match
            ),
            "metrics": metrics,
        }

    except Exception:

        # Never return raw Docker output, paths,
        # identifiers or exception messages.

        return {
            "host_schema_version": SCHEMA_VERSION,
            "collected_at": collected_at,
            "status": "error",
            "error_code": "host_collection_failed",
        }


def main():

    target = (
        sys.argv[1]
        if len(sys.argv) == 2
        else ""
    )

    sample = collect(target)

    print(serialize(sample))

    return (
        0 if sample["status"] == "ok"
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
