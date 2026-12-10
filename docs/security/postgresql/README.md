# HeyKids! - PostgreSQL Security Hardening

## Estado

- Fecha de aceptación: 2026-12-10.
- Entorno: QA local independiente.
- PostgreSQL: 18.6.
- Imagen validada: heykids-postgres-qa:inc004-v1.
- Matriz de privilegios: ACL v0.4.
- Controles de aceptación: 22/22.
- Regresión integral: 1799/1799.
- Estado: aprobado en QA, pendiente de integración y despliegue.

## Objetivo

Aplicar el principio de mínimo privilegio sobre PostgreSQL,
separando la administración, las migraciones y la ejecución
normal del Backend.

Preservar la integridad de los registros históricos, la
confidencialidad de las comunicaciones y la disponibilidad
del sistema.

## Arquitectura de roles

| Rol lógico | Responsabilidad |
|---|---|
| Admin | Administración y recuperación |
| Owner | Propiedad de objetos, sin LOGIN |
| Migrator | Migraciones mediante SET ROLE Owner |
| App | Operaciones funcionales de mínimo privilegio |

El Backend no debe utilizar credenciales administrativas.

App no dispone de privilegios DDL ni de membresías que
permitan asumir roles administrativos.

## Controles implementados

- Autenticación SCRAM-SHA-256.
- Eliminación de reglas TRUST.
- Restricciones HBA por rol, base de datos y red.
- Denegación de conexiones de replicación.
- PostgreSQL sin puertos publicados.
- ACL explícitas para tablas, columnas y secuencias.
- Privilegios predeterminados restrictivos.
- Ocho triggers adicionales de inmutabilidad.
- Healthcheck mediante consulta SQL autenticada.
- Límites de conexiones y recursos.
- Timeouts específicos para el rol App.
- Logging de autenticación y errores mediante SQLSTATE.
- Reducción de exposición de consultas y parámetros.
- Backups lógicos cifrados y recuperación verificada.

## Parámetros principales

| Parámetro | Valor |
|---|---|
| max_connections | 60 |
| App connection limit | 45 |
| Migrator connection limit | 2 |
| authentication_timeout | 15 s |
| statement_timeout App | 30 s |
| lock_timeout App | 10 s |
| transaction_timeout App | 60 s |
| idle_in_transaction_session_timeout App | 30 s |
| shared_buffers | 128 MB |
| effective_cache_size | 512 MB |
| work_mem | 4 MB |
| maintenance_work_mem | 64 MB |
| SCRAM iterations para nuevas credenciales | 16384 |

Los timeouts del rol App son valores predeterminados de
sesión, no restricciones inalterables frente a SQL arbitrario.

## Incidencias identificadas y resueltas

### PGQA-INC-001

Persistencia inicial de perfiles y credenciales infantiles.

Corrección: inserción explícita mediante force_insert=True,
evitando UPDATE implícitos incompatibles con las ACL.

### PGQA-INC-002

Protección insuficiente de estados terminales de gracia.

Corrección: migración 0003 de Families, que impide modificar
o reabrir estados terminales protegidos.

### PGQA-INC-003

Bloqueos ORM de Risk extendidos a tablas relacionadas.

Corrección: select_for_update(of=("self",)) sobre las consultas
que no necesitan bloquear las filas relacionadas.

### PGQA-INC-004

Bloqueo de registros históricos de audiencia durante la
revalidación de autorizaciones de Alerts.

Corrección: limitar el bloqueo a AlertRecipient, preservando
el bloqueo explícito de Family y la compuerta de autorización.

Las cuatro incidencias fueron resueltas sin ampliar las ACL.

## Resultados de aceptación

| Control | Resultado |
|---|---|
| Tablas protegidas por ACL | 47/47 |
| Secuencias evaluadas | 10/10 |
| Triggers adicionales de inmutabilidad | 8/8 |
| Mutaciones prohibidas sobre registros existentes | 24/24 |
| Contención de bloqueos concurrentes | 8/8 |
| Timeouts efectivos | 4/4 |
| Regresión integral | 1799/1799 |
| Restauración de tablas | 47/47 |
| Restauración de secuencias | 10/10 |
| Migraciones restauradas | 49/49 |
| Categorías de seguridad restauradas | 11/11 |
| Claves DEK recuperadas | 3/3 |
| Mensajes descifrados | 8/8 |
| Rollback transaccional | Correcto |
| Tiempo del ejercicio de recuperación | 84 s |

La recuperación criptográfica incluyó mensajes con AAD
versiones 1, 2 y 3.

## Evidencia

Regresión integral:

- Pruebas: 1799.
- Fallos: 0.
- Duración: 880.994 segundos.
- SHA256:
  548b86e5022a8e288c6bab77221db79f548898a35ecaa8a03b75ce60e4897f66

Recuperación integral:

- Duración: 84 segundos.
- Resultado: PGA22_FULL_RECOVERY=SUCCESS.
- SHA256:
  25d980f4998efc796ca3d26ae7cf15c4aa309ef3c3631f0260ff8e29ea6c522f

Los logs originales, dumps y secretos se conservan fuera
del repositorio.

## Archivos de infraestructura

- acl-v0.4/: matriz ACL y componentes SQL de seguridad.
- runtime-qa/: configuración validada en QA y ejemplo HBA.

Los scripts conservan los identificadores originales de QA.
No deben ejecutarse directamente en staging o producción.

Su aplicación requiere adaptar roles, bases de datos y redes,
validar propietarios y ejecutar las migraciones necesarias
antes de aplicar la política definitiva.

Estos archivos son componentes de seguridad versionados,
no un instalador completo.

## Backup y recuperación

El procedimiento validado utiliza:

- pg_dump en formato custom.
- pg_dumpall --globals-only.
- Respaldo independiente de configuración.
- Respaldo separado de secretos y claves.
- Cifrado GPG AES-256.
- Manifiesto SHA256.
- Restauración en una red Docker independiente.

La recuperación fue verificada sobre datos sintéticos de QA.

El tiempo medido no constituye una garantía del RTO de
producción ni de recuperación ante pérdida completa del host.

## Riesgos residuales y actividades pendientes

- Integración en Main y actualización controlada de staging.
- Procedimiento reproducible de creación y asignación de roles.
- Automatización, retención y custodia externa de backups.
- Rotación del verificador SCRAM de Admin a 16384 iteraciones.
- Evaluación de TLS interno y aislamiento definitivo de redes.
- Revisión de ConversationKey para futura rotación criptográfica.
- Validación del rollback de despliegue en staging.
- Pruebas de capacidad bajo carga representativa de producción.

La protección mediante triggers y ACL no pretende impedir
modificaciones realizadas por un administrador privilegiado.

La validación de logging reduce la exposición de información
sensible, pero no demuestra ausencia absoluta de datos
privados en cualquier posible mensaje de error.

## Conclusión

PostgreSQL supera los controles de aceptación definidos para
QA. Las políticas de mínimo privilegio son compatibles con
los flujos funcionales evaluados de HeyKids!.

La plataforma puede recuperar sus datos, controles de
seguridad y comunicaciones cifradas desde los respaldos
generados durante el ejercicio.

La autorización de producción requiere completar las
actividades de integración, despliegue e infraestructura
restantes.
