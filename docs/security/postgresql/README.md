# HeyKids! - PostgreSQL Security Hardening

## Estado

- Fecha de aceptación: 2026-12-10.
- Entorno: QA local independiente.
- PostgreSQL: 18.6.
- Imagen validada: heykids-postgres-qa:inc004-v1.
- Matriz de privilegios: ACL v0.4.
- Controles de aceptación: 22/22.
- Regresión integral: 1799/1799.
- Estado: aprobado en QA e implementado en staging.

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

- Automatización del procedimiento de creación y asignación de roles.
- Automatización, retención y custodia externa de backups.
- Rotación del verificador SCRAM de Admin en QA (completada en staging).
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

## Cierre del despliegue en staging

Fecha: 2026-12-10.

### Versiones desplegadas

- Correcciones del Backend: 333abda.
- Política PostgreSQL y aceptación QA: 7155ff5.
- Separación de credenciales y servicio Migrator: 97fa845.
- PostgreSQL: 18.6.
- Matriz de privilegios: ACL v0.4.

### Resultados operativos

| Control | Resultado |
|---|---|
| Transferencia de propietarios de tablas | 47/47 |
| Transferencia de propietarios de secuencias | 10/10 |
| Tablas de negocio preservadas | 46/46 |
| Secuencias de negocio preservadas | 9/9 |
| Migraciones aplicadas | 49/49 |
| Triggers adicionales de inmutabilidad | 8/8 |
| Tablas con SELECT para App | 47 |
| Tablas con INSERT para App | 45 |
| Tablas con DELETE para App | 5 |
| Pruebas negativas de privilegios | 5/5 |
| Claves DEK recuperadas | 2/2 |
| Mensajes existentes descifrados | 9/9 |
| Mensajes AAD v1 | 5/5 |
| Mensajes AAD v2 | 4/4 |
| Health check | 3/3 |
| Workers y timers | Operativos |
| Backup preventivo cifrado | Verificado |
| Backup posterior al hardening | Verificado |

La única modificación del esquema fue la migración
families.0003_guardian_grace_terminal_guard, sin cambios
en el contenido de las tablas de negocio.

### Configuración definitiva

El Backend utiliza exclusivamente heykids_app.

El servicio Migrator utiliza heykids_migrator y asume
heykids_owner durante la ejecución de migraciones.

El administrador existente heykids_staging se conserva
para operaciones administrativas y recuperación local.

Los tres roles autenticables utilizan SCRAM-SHA-256
con 16384 iteraciones. La credencial administrativa
anterior fue invalidada mediante rotación.

PostgreSQL no publica puertos y utiliza un healthcheck
SQL autenticado.

### Separación de archivos de entorno

- staging.env: TAILSCALE_IPV4 exclusivamente.
- postgres-admin.env: credenciales administrativas.
- postgres-app.env: credenciales del Backend.
- postgres-migrator.env: credenciales de migración.
- backend-common.env: configuración y secretos compartidos.

Los archivos permanecen fuera del repositorio, con
permisos restrictivos.

La depuración del archivo legado fue validada mediante
comparación de la configuración efectiva de Compose,
sin recreación de contenedores.

### Recuperación y riesgos residuales

Se conservaron dos respaldos independientes de staging:
uno anterior y otro posterior al hardening.

El respaldo posterior contiene las credenciales
administrativas rotadas y la configuración endurecida.

Ambos respaldos fueron cifrados y verificados mediante
descifrado y checksums.

La restauración integral fue ensayada en QA, no sobre
estos respaldos específicos de staging.

Permanecen pendientes:

- Automatización y custodia externa de backups.
- Ensayo completo del rollback de despliegue.
- Automatización reproducible de la instalación de ACL.
- Evaluación de TLS y aislamiento de redes.
- Revisión de la futura rotación de ConversationKey.
- Pruebas finales de capacidad y preproducción.

### Estado final

PostgreSQL: hardening implementado y aceptado en QA
y desplegado satisfactoriamente en staging.

La plataforma continúa operativa utilizando el principio
de mínimo privilegio.

Siguiente componente: hardening de Redis.
