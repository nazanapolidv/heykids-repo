# HeyKids! - Redis Hardening R06

## Status

- Status: ACCEPTED - preliminary QA.
- Branch: security/redis-hardening.
- Backend commit: 8fa3bc8.
- Redis server: 8.10.1.
- ACL baseline: v0.1.

## Architectural decision

Redis remains an ephemeral infrastructure component.
PostgreSQL remains the durable source of business data.

Automatic RDB snapshots and AOF are disabled.

Redis data directory uses a bounded tmpfs mount.
ACL configuration remains external and read-only.

## Candidate configuration

- Docker memory limit: 512 MiB.
- Docker memory swap limit: 512 MiB.
- Redis maxmemory: 256 MiB.
- Eviction policy: noeviction.
- RDB automatic persistence: disabled.
- AOF persistence: disabled.
- Data directory: /data.
- Data filesystem: tmpfs.
- Tmpfs limit: 16 MiB.
- Effective UID/GID: 999:1000.
- Data directory permissions: 0700.
- Mount flags: noexec, nosuid, nodev.
- ACL storage: external read-only bind mount.

## Validation results

| Block | Passed |
|---|---|
| R06.1 pre-restart | 12/12 |
| R06.1 post-restart | 20/20 |
| R06.2 application recovery | 22/22 |
| R06.3.1 tmpfs pre-restart | 13/13 |
| R06.3.1 tmpfs post-restart | 24/24 |

R06 counted checks: 91/91.
Previous accepted checks: 274/274.
Accumulated accepted checks: 365/365.

Counts represent the latest satisfactory executions,
not independent backend test cases.

## Verified properties

- Redis run_id changes following restart.
- ACL fingerprint is preserved.
- Anonymous access remains denied.
- All five authenticated identities remain operational.
- Previous tickets cannot be consumed.
- Previous leases cannot be renewed.
- Previous continuity snapshots are invalidated.
- Old lease release does not affect new leases.
- Runtime operations recover after restart.
- Manual synthetic RDB snapshot was created.
- Synthetic RDB size: 228 bytes.
- RDB file and previous state disappear after restart.
- Tmpfs ownership, permissions and flags are preserved.
- Temporary infrastructure is removed.
- Main QA Redis container is not restarted.

## Observations

The first tmpfs validation attempt failed due to incorrect
parsing of comma-separated mount options.

The parser was corrected without relaxing security criteria.

Final candidate container memory:
4.137 MiB / 512 MiB (0.81%).

This measurement does not constitute a capacity benchmark.

## Residual risks

### R06-RISK-01

Rate limiting state is lost after Redis restart.

Observed accepted requests before throttling:

- Contacts discovery alias: 6.
- Messaging WS ticket issue: 10.
- WebSocket handshake: 60.

The same identities successfully operated after restart.

Administrative restrictions and restart monitoring reduce
exposure but do not preserve anti-abuse counters.

Residual risk remains open.

### R06-RISK-02

Temporary coexistence of old and new WebSocket connections
must be evaluated through integrated consumer tests in R10.

### R06-RISK-03

Lost realtime events must be recovered through REST catch-up
against PostgreSQL. Integrated validation remains pending.

### R06-RISK-04

Tmpfs is not a complete guarantee against host-level swap,
memory dumps or privileged administrative access.

### R06-RISK-05

Representative capacity and concurrency validation remains
pending.

## Deployment requirements

- Start Redis with a clean tmpfs-backed data directory.
- Do not restore old Redis RDB or AOF files.
- Preserve external ACL configuration.
- Validate the effective runtime configuration after startup.
- Monitor unexpected Redis restarts.
- Verify application recovery following deployment.

## Evidence

- redis-r06-pre-restart.txt
- redis-r06-post-restart.txt
- redis-r06-application-pre-restart.txt
- redis-r06-application-post-restart.txt
- redis-r06-tmpfs-validation.txt
- redis-r06-tmpfs-validation-rerun01.txt
- redis-r06-tmpfs-pre-restart-rerun01.txt
- redis-r06-tmpfs-post-restart-rerun01.txt
- redis-r05-r06-candidate.conf
- redis-r06-storage-candidate.yml

## Deployment state

- Staging changes: none.
- PostgreSQL changes: none.
- Repository changes during R06: none.
- Push: not performed.
- Merge: not performed.
