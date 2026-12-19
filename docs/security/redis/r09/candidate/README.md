# HeyKids! - R09 Healthcheck

## Version

- Version: 0.4-candidate
- Stage: R09-H11-C03
- Status: consolidated candidate, pending dynamic validation
- Baseline commit: c8ae6e4ef1aa7a7ed378298e6d5a244b00212968
- Branch: security/redis-hardening
- Previous consolidated version: 0.3-candidate

This package is not an approved staging deployment.

## Scope

Version 0.4 addresses H11, the confirmed persistent exposure
of a dedicated backend Redis health credential in Docker
Config.Env and resolved Compose configuration.

The Redis-side healthcheck is preserved byte-for-byte from
version 0.3. No Redis server policy or ACL permission has been
expanded by this package.

## Technical artifacts

- redis-healthcheck.sh
- compose.r09-healthcheck.candidate.yml
- heykids-backend/core/health.py
- heykids-backend/modules/messaging/tests/test_health_r09.py
- heykids-backend/modules/messaging/tests/test_redis_connection_policy.py

The historical packages and intermediate candidates remain
independent and unchanged.

## Backend credential contract

Required environment variables:

- REDIS_HEALTH_USERNAME
- REDIS_HEALTH_HOST
- REDIS_HEALTH_PORT
- REDIS_HEALTH_DB
- REDIS_HEALTH_SCHEME
- REDIS_HEALTH_PASSWORD_FILE

The password file target is:

    /run/secrets/redis-health-password

The source host path is provided through:

    R09_BACKEND_HEALTH_PASSWORD_FILE

The password is a 64-character ASCII hexadecimal value,
optionally followed by one LF.

The backend requires a regular file, effective UID ownership,
mode 0400, and rejects final-component symbolic links.

The descriptor-based read is bounded to 66 bytes and includes
metadata comparison before and after reading.

The Compose overlay requires a read-only file bind mount,
with automatic host-path creation disabled.

The actual ownership, runtime UID and mount enforcement
remain subject to dynamic deployment validation.

REDIS_HEALTH_URL and REDIS_HEALTH_PASSWORD are rejected
when present in the backend environment, even if empty.

REDIS_URL and CHANNEL_LAYER_REDIS_URL remain independent
operational settings. They are not healthcheck fallbacks.

The dedicated connection supports database 0 only.
The configured identity must not be default.

A valid username syntax does not establish ACL authorization.
That must be verified against Redis Server.

## Connection policy

The backend uses redis.Redis with independent connection
parameters rather than an authenticated URL.

The authentic R07 sync_redis_options(health=True) policy
remains unchanged:

- Connect timeout: 1 second.
- Socket timeout: 1 second.
- Maximum pool connections: 1.
- Retries: 0.
- TCP keepalive enabled.
- Internal periodic health checking disabled.
- Maintenance notifications explicitly disabled.

Compatibility with redis-py 8.1.0 was validated using the
pinned policy source and the historical backend image.

Plain Redis and TLS constructors were validated without
opening a server connection.

TLS configuration requires certificate and hostname
verification. No TLS handshake has been validated.

Socket timeouts do not establish a total endpoint deadline.

## HTTP contract

HTTP 200 only when all service states are ok.

HTTP 503 when any service state indicates an error.

Response fields:

- status: ok or degraded
- services.django
- services.postgres
- services.redis

PostgreSQL active-query behavior is preserved.

Redis PING success requires the exact Python boolean True.

Dependency exceptions remain sanitized at the endpoint.

## Test inventory

- RedisHealthIdentityTests: 8 methods.
- PostgresHealthProbeTests: 4 methods.
- BackendHealthResponseTests: 4 methods.
- RedisHealthPasswordFileTests: 10 methods.
- R07 healthcheck methods: 4.
- Selected backend healthcheck methods: 30.
- Unrelated R07 methods preserved: 12.
- Total methods across both files: 42.

The tests have passed source compilation and static
transformation checks only.

The 30 selected methods have not been executed as a suite.

## Security findings

H08: resolved in bounded Redis QA.
H09: mitigated and validated in Redis QA.
H10: functionally resolved in Redis QA.

H11: remediation implemented and consolidated.
Persistent credential exposure remains an open finding
until the new effective Compose and Docker metadata, mounts,
application behavior and privacy controls are validated.

H12: temporary Redis CLI and timeout environment exposure
confirmed. Residual risk acceptance remains pending.

This package does not claim protection against privileged
host access, arbitrary process memory inspection or all
possible secret representations.

## Historical validation incidents

The initial C01 compatibility attempt could not import
modules.common.redis_policy from the historical image.

The recovery used authentic source pinned to the baseline
Git commit, without modifying R07.

A subsequent assertion incorrectly required disabled
maintenance configuration to remain in connection_kwargs.

The corrected runtime validation checked effective pool and
connection state, positive detection controls and equivalence
with the historical constructor.

Both incidents remain documented in historical evidence.

## Remaining acceptance work

- H11-D: resolved Compose, Docker metadata and private mounts.
- H12: residual risk evaluation and explicit acceptance.
- F: execute the 30 selected backend test methods.
- G: integration against PostgreSQL and Redis Server.
- H: availability, timing and concurrent behavior.
- I: controlled consolidation and cleanup.
- R09.5: final documentation and local commit.
- R10: integrated QA and regression.
- R11: staging verification, rollout and rollback.

Real TLS negotiation, effective staging UID/GID, coordinated
credential rotation and end-to-end response timing remain
outside this consolidation's validated scope.

## Integrity verification

Run from the package directory:

    sha256sum --check SHA256SUMS

The manifest covers seven files. SHA256SUMS is not included
in its own content.

## Deployment restrictions

Do not apply this overlay directly to staging.

No repository commit, push, merge or staging change is
authorized by the creation of this package.

Accepted dynamic checks before consolidation: 1271.
Accepted R09 dynamic checks before consolidation: 91.

This consolidation does not increment either count.
