"""Run the unchanged R08 monitoring suite in a temporary layout."""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

from pathlib import Path


ROOT = Path(__file__).resolve().parent

MODULES = (
    "redis_metrics_collector",
    "redis_metrics_delta",
    "redis_metrics_state",
    "redis_metrics_alerts",
    "redis_metrics_transaction",
    "redis_metrics_runner",
    "redis_host_metrics_collector",
    "redis_host_supervisor",
    "redis_host_supervisor_state",
    "redis_monitor_orchestration",
)

DEPENDENCIES = (
    ROOT / "config/redis-r08-alert-policy-v1.json",

    ROOT / "fixtures/redis-r08-host-collector-samples.json",
)

DRIVER = """
import sys
import unittest

from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

loader = unittest.TestLoader()

suite = loader.discover(
    ".",
    pattern="test_*.py",
)

print("DISCOVERY_ERRORS=" + str(len(loader.errors)))

print(
    "DISCOVERED_TEST_CASES="
    + str(suite.countTestCases())
)

if loader.errors:

    for error in loader.errors:
        print(error, file=sys.stderr)

    raise SystemExit(1)

assert suite.countTestCases() == 164


def flatten(value):

    for item in value:

        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)

        else:
            yield item


identifiers = [
    test.id()
    for test in flatten(suite)
]

assert len(identifiers) == 164
assert len(set(identifiers)) == 164

print("UNIQUE_TEST_CASES=164")

result = unittest.TextTestRunner(
    verbosity=1,
).run(suite)

assert result.testsRun == 164
assert result.wasSuccessful()

assert not result.skipped
assert not result.expectedFailures
assert not result.unexpectedSuccesses

print("PORTABLE_MONITORING_REGRESSION=164/164")
"""


def sha(path):

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()



def main():

    mapping = {}

    for module in MODULES:

        for filename in (
            module + ".py",
            "test_" + module + ".py",
        ):

            mapping[
                ROOT / "monitoring" / filename
            ] = Path(filename)

    for source in DEPENDENCIES:

        mapping[source] = Path(source.name)

    assert len(mapping) == 22

    live = (
        ROOT / "fixtures"
        / "redis-r08-collector-live-samples"
    )

    assert live.is_dir()
    assert not live.is_symlink()

    samples = sorted(live.glob("*.json"))

    assert samples
    assert (live / "baseline.json") in samples

    for source in samples:

        mapping[source] = (
            Path(live.name) / source.name
        )

    assert len(mapping) == 22 + len(samples)

    assert len(set(mapping.values())) == len(mapping)

    original = {}

    for source in mapping:

        assert source.is_file()
        assert not source.is_symlink()

        original[source] = sha(source)

    previous_umask = os.umask(0o077)

    try:

        with tempfile.TemporaryDirectory(
            prefix="heykids-r08-regression-"
        ) as directory:

            workspace = Path(directory)

            for source, relative in mapping.items():

                target = workspace / relative

                target.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                shutil.copyfile(source, target)

                assert sha(target) == original[source]

            assert (
                workspace / live.name / "baseline.json"
            ).is_file()

            print(
                "TEMPORARY_REGRESSION_FILES="
                + str(len(mapping)),
                flush=True,
            )

            print(
                "REDIS_LIVE_FIXTURES_AVAILABLE="
                + str(len(samples)),
                flush=True,
            )

            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-u",
                    "-c",
                    DRIVER,
                ],

                cwd=workspace,
                timeout=120,
            )

            if result.returncode != 0:
                raise SystemExit(1)

        for source, expected in original.items():

            assert sha(source) == expected

        print("VERSIONED_TEST_SOURCES_UNCHANGED=PASS")
        print("TEMPORARY_REGRESSION_WORKSPACE_REMOVED=PASS")

    finally:

        os.umask(previous_umask)


if __name__ == "__main__":
    main()
