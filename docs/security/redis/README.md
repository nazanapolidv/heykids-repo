# HeyKids! — Redis Hardening

## Estado del documento

Version: 1.0

Etapa: F2.3 — Hardening de servicios de datos.

Estado: R01-R07 aceptados dentro de su alcance QA.
Despliegue definitivo pendiente.

## 1. Objetivo

Documentar las decisiones tecnicas, configuraciones
candidatas, controles de seguridad y validaciones
experimentales correspondientes al hardening de Redis.

Redis se utiliza como infraestructura de estado efimero
para rate limiting, tickets WebSocket, leases,
continuidad y distribucion realtime.

PostgreSQL permanece como fuente durable de los datos
de negocio.

## 2. Baseline tecnologico

| Componente | Version validada |
|---|---|
| Redis | 8.10.1 |
| redis-py | 8.1.0 |
| channels-redis | 4.3.0 |
| ACL | v0.1 |

## 3. Roadmap

| Etapa | Alcance | Estado |
|---|---|---|
| R01 | Inventario | Completo |
| R02 | Autenticacion | Diseno aceptado |
| R03 | ACL y minimo privilegio | Validado en QA |
| R04 | Restricciones administrativas | Validado en QA |
| R05 | Memoria y eviction | Aceptado en QA |
| R06 | Persistencia y recuperacion | Aceptado en QA |
| R07 | Timeouts y conexiones | Aceptado en QA |
| R08 | Logging y monitoreo | Pendiente |
| R09 | Healthcheck | Pendiente |
| R10 | QA y regresion integral | Pendiente |
| R11 | Staging y cierre definitivo | Pendiente |

## 4. Documentacion tecnica

- [R05 — Memoria y eviction](redis-r05-closure.md)
- [R06 — Persistencia y recuperacion](redis-r06-closure.md)
- [R07 — Timeouts y conexiones](redis-r07-closure.md)

## 5. Configuraciones candidatas

- [Configuracion Redis R05-R07](candidates/redis-r05-r07-candidate.conf)
- [Configuracion Docker de almacenamiento](candidates/redis-r06-storage-candidate.yml)

Estos archivos constituyen referencias documentales
de configuraciones evaluadas en QA.

No son configuraciones autonomas listas para desplegar.

## 6. Control de versiones

### Correccion de leases bajo OOM

Commit:

    8fa3bc8376011e2d79f72adb7a6b5c07de534d35

Mensaje:

    fix(security): reject websocket lease allocation under Redis OOM

### Politica centralizada de conexiones

Commit:

    ea6e2fe58e5761ea4431e6e43719ad10b149a209

Mensaje:

    feat(security): enforce centralized Redis connection policy

## 7. Resultados acumulados

| Control | Resultado |
|---|---:|
| ACL y minimo privilegio | 54/54 |
| Restricciones administrativas | 138/138 |
| Acumulado hasta R05 | 274/274 |
| R06 | 91/91 |
| R07 | 292/292 |
| Total acumulado | 657/657 |

Los resultados representan comprobaciones y regresiones
de las ejecuciones aceptadas, no una cantidad equivalente
de requisitos de seguridad independientes.

## 8. Gestion de evidencias

La documentacion tecnica definitiva se versiona dentro
de docs/security/redis/.

Los registros experimentales originales, snapshots,
manifiestos de integridad y logs permanecen en el
workspace QA.

Las copias de los documentos de cierre conservan el
contenido original para mantener la trazabilidad.

No se incorporan credenciales, secretos ni archivos
de entorno al repositorio.

## 9. Restricciones de aceptacion

Los limites de memoria, conexiones y buffers permanecen
como candidatos hasta completar el dimensionamiento
representativo.

La aceptacion QA de R01-R07 no implica aprobacion
del despliegue en produccion.

Los riesgos residuales registrados en los documentos
de cierre permanecen abiertos.

La consolidacion definitiva de Redis, Compose, ACL,
logging y healthcheck se realizara durante las
etapas restantes.

## 10. Proxima etapa

R08 — Logging y monitoreo.

Se priorizara la observabilidad operativa y de seguridad
sin introducir exposicion innecesaria de informacion
sensible en los registros del servicio.


## Continuación — R08

El paquete de logging, privacidad y monitoreo de Redis validado en QA se encuentra en [R08 — Redis Logging and Monitoring](r08/README.md).


<!-- R09-QA-CONSOLIDATION -->

## R09 - Healthchecks de Redis

Actualización: 2026-12-19.

Estado funcional LOCAL_QA: completado y aceptado.
Documentación: versión 1.0.
Candidato técnico: 0.4-candidate.

- [Documentación R09](r09/README.md)
- [Validación y evidencias](r09/validation.md)
- [Riesgos residuales](r09/residual-risks.md)

Controles acumulados aceptados: 1333.

Esta consolidación actualiza el estado histórico de R09.
La aplicación operativa conjunta de los candidatos corresponde
a R10, seguida por la validación de staging y rollback en R11.
