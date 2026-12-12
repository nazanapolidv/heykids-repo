# HeyKids! — Redis Hardening R05

## Estado

- Fecha: 2026-12-11.
- Estado: ACCEPTED — preliminary QA.
- Redis: 8.10.1.
- ACL baseline: v0.1.
- Rama: security/redis-hardening.
- Commit base: 978df8f.
- Commit de corrección: 8fa3bc8.

## Configuración candidata

- Docker memory limit: 512 MiB.
- Docker memory swap limit: 512 MiB.
- Redis maxmemory: 256 MiB.
- Redis maxmemory-policy: noeviction.

## Hallazgo

Los scripts Lua originales de admisión y renovación de leases
podían continuar asignando recursos bajo condiciones OOM debido
a la semántica de ejecución de scripts Lua sin flags explícitos.

## Corrección

- Incorporación de shebang #!lua en admisión y renovación.
- Conservación del script de liberación.
- Preservación de las cuotas de conexiones.
- Incorporación de pruebas permanentes de regresión.
- Prueba OOM real deshabilitada por defecto.

## Evidencia

| Validación | Resultado |
|---|---|
| ACL v0.1 | 54/54 |
| Administrative restrictions | 138/138 |
| Memory pressure | 15/15 |
| Lua OOM semantics | 16/16 |
| Application OOM patched | 32/32 |
| Permanent regression | 3/3 |
| Memory candidate configuration | 16/16 |

Total acumulado: 274/274 comprobaciones de las últimas
ejecuciones satisfactorias. No equivale a 274 tests independientes.

## Resultados adicionales

- Eviction delta: 0.
- Container OOM kills: 0.
- Container restarts durante R05: 0.
- User connection limit: 5.
- Origin connection limit: 100.
- Candidate memory utilization: 0.8382%.
- Final Docker memory utilization: 1.22%.

## Evidencias principales

- redis-r05-memory-pressure-rerun01.txt
- redis-r05-application-oom-rerun01.txt
- redis-r05-lease-oom-semantics.txt
- redis-r05-application-oom-patched.txt
- redis-r05-permanent-test-rerun01.txt
- redis-r05-memory-candidate-validation.txt
- redis-r05-memory-candidate.conf
- redis-r05-oom-fix-commit.txt

## Pendientes

- Capacity and concurrency validation.
- Full backend regression.
- Integrated HTTP and WebSocket OOM handling.
- Channels Lua OOM review.
- Permanent Redis client configuration.
- Deployment, rollback and staging validation.

## Deployment state

- Local commit: completed.
- Push: not performed.
- Merge: not performed.
- Staging deployment: not performed.
- PostgreSQL changes: none.
- ACL changes: none.
