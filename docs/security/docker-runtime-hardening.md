# HeyKids! — Hardening del runtime Docker

## 1. Información del documento

- Versión: 1.0
- Fecha: 2026-12-10
- Fase: PRE-PROD F2.2
- Proyecto: HeyKids!
- Commit base: 863a120
- Estado: validado en QA local
- Despliegue en staging: pendiente

## 2. Objetivo

Reducir la superficie de ataque de los contenedores de
HeyKids!, restringir sus privilegios y limitar el impacto
de fallos, consumo excesivo de recursos y crecimiento
descontrolado de logs.

Buscamos aplicar estos controles sin comprometer la
funcionalidad, disponibilidad, confidencialidad ni
integridad de la información gestionada por el sistema.

## 3. Alcance

La intervención comprende:

- Backend Django, Django REST Framework y Uvicorn.
- PostgreSQL.
- Redis y Django Channels.
- Configuración de compose.staging.yml.

No incluye modificaciones al código de negocio, al
Frontend Web, a la aplicación Mobile ni al entorno
de desarrollo definido en compose.yml.

La configuración interna de PostgreSQL y Redis, la
segmentación de redes y la auditoría de imágenes
se tratarán en etapas posteriores.

## 4. Baseline técnico

El entorno QA se ejecutó de forma aislada sobre Ubuntu.

- Docker Engine: 29.10.1.
- Docker Compose: 5.8.1.
- Arquitectura: AMD64.
- PostgreSQL: familia 18-alpine.
- Redis: familia 8-alpine.
- Backend construido desde el código del commit 863a120.

Las imágenes de PostgreSQL y Redis utilizadas en QA
coincidieron con los digests identificados previamente
en staging.

La imagen Backend de QA se construyó localmente.
No se afirma identidad binaria con la imagen de staging.

Los tags de PostgreSQL y Redis permanecen sin cambios
en Compose. Su fijación mediante digest y su política
de actualización quedan pendientes.

## 5. Controles implementados

| Control | Backend | PostgreSQL | Redis |
|---|---|---|---|
| NoNewPrivileges | Sí | Sí | Sí |
| Capabilities eliminadas | ALL | Sin cambios | Sin cambios |
| Root filesystem read-only | Sí | No | No |
| Tmpfs /tmp | 64 MiB | No | No |
| Memoria máxima | 1 GiB | 1 GiB | 512 MiB |
| Swap adicional | No | No | No |
| CPU máxima | 2 vCPU | 2 vCPU | 1 vCPU |
| PIDs máximos | 128 | 128 | 64 |
| Core soft limit | 0 | 0 | 0 |
| Core hard limit | 0 | 0 | 0 |
| Logging driver | json-file | json-file | json-file |
| max-size | 10m | 10m | 10m |
| max-file | 5 | 5 | 5 |

### 5.1. Restricción de privilegios

NoNewPrivileges impide que los procesos adquieran
privilegios adicionales mediante execve.

En Backend se eliminan todas las Linux capabilities
porque la aplicación no requiere capacidades especiales
para cumplir sus funciones.

PostgreSQL y Redis conservan sus configuraciones de
capabilities y entrypoints originales para mantener
compatibilidad durante esta intervención.

### 5.2. Protección del sistema de archivos

Backend utiliza un root filesystem de solo lectura.

El directorio /tmp permanece disponible mediante tmpfs,
con las siguientes restricciones:

- rw
- noexec
- nosuid
- nodev
- size=64m
- mode=1777

Estas restricciones reducen las posibilidades de
modificación del filesystem y limitan el almacenamiento
temporal. No constituyen por sí solas una prevención
completa de ejecución de código.

PostgreSQL y Redis conservan sus áreas de escritura.

### 5.3. Límites de recursos

Los límites buscan contener el impacto del consumo
excesivo de CPU, memoria y procesos.

La suma de límites por entorno es:

- Memoria: 2,5 GiB.
- CPU: 5 vCPU de cuota agregada.
- PIDs: 320.

Estos valores representan límites máximos, no reservas
de recursos ni garantías de capacidad.

### 5.4. Core dumps

Se establecen límites soft y hard en cero para reducir
la generación de volcados de memoria.

La protección debe complementarse con la configuración
de core_pattern y de los mecanismos de captura de fallos
del sistema operativo anfitrión.

### 5.5. Logging

Se utiliza json-file con rotación automática.

Cada contenedor conserva hasta cinco archivos, incluyendo
el archivo activo, con un umbral nominal de 10 MB.

La retención conjunta estimada para los tres servicios
es de aproximadamente 150 MB.

La rotación no sustituye una política de auditoría,
retención histórica o almacenamiento centralizado.

## 6. Metodología de QA

Se creó un entorno Docker independiente de staging,
con los siguientes criterios:

- Proyecto Compose independiente.
- Base de datos sintética.
- Credenciales y claves criptográficas independientes.
- Red Docker independiente.
- Backend accesible solamente desde loopback local.
- PostgreSQL y Redis sin puertos publicados.
- Evidencias almacenadas con permisos restrictivos.
- Ausencia de datos personales reales.

No se ejecutaron pruebas de carga contra staging.

## 7. Matriz de validaciones

| ID | Validación | Resultado |
|---|---|---|
| DQA-01 | Configuración Compose | Conforme |
| DQA-02 | Inicio PostgreSQL | Conforme |
| DQA-03 | Inicio Redis | Conforme |
| DQA-04 | Inicio Backend | Conforme |
| DQA-05 | Django system check | Conforme |
| DQA-06 | Migraciones | Conforme |
| DQA-07 | Usuarios no privilegiados | Conforme |
| DQA-08 | NoNewPrivileges | Conforme |
| DQA-09 | Capabilities | Conforme |
| DQA-10 | Root filesystem read-only | Conforme |
| DQA-11 | Tmpfs restringido | Conforme |
| DQA-12 | Límites de core dumps | Conforme |
| DQA-13 | Límites efectivos de recursos | Conforme |
| DQA-14 | Configuración de logging | Conforme |
| DQA-15 | Regresión Backend | Conforme |
| DQA-16 | Workers e idempotencia | Conforme en alcance |
| DQA-17 | WebSockets y autorización | Conforme en alcance |
| DQA-18 | Recuperación y persistencia | Conforme con mitigación |
| DQA-19 | Rendimiento, recursos y logs | Evaluado con limitaciones |

Se verificaron 72 controles efectivos del runtime.

Las 19 actividades principales fueron ejecutadas
y evaluadas. Esto no implica ausencia de riesgos
residuales ni certificación CIS.

## 8. Regresión del Backend

Resultado definitivo:

- Tests ejecutados: 1793.
- Tests satisfactorios: 1793.
- Fallos: 0.
- Errores: 0.
- Duración: 853,561 segundos.

La primera ejecución presentó incompatibilidades
entre los orígenes configurados en QA y los utilizados
por los tests de autenticación Web.

Se corrigió la configuración de orígenes exclusivamente
para la ejecución de la regresión.

No se modificó el código de negocio ni se deshabilitaron
los controles CSRF.

## 9. Validaciones funcionales

Se verificaron:

- Mensajería mediante API REST.
- Persistencia cifrada de mensajes.
- Moderación y evaluación de riesgo.
- Materialización de alertas.
- Selección de destinatarios autorizados.
- Entrega de eventos realtime.
- Autorización REST positiva y negativa.
- Tickets WebSocket de un solo uso.
- Idempotencia del envío de mensajes.
- Idempotencia de reconciliación y delivery.

TRANSPORT_ACCEPTED representa aceptación por el transporte,
no confirmación de lectura del destinatario.

Las pruebas operativas de recuperación de workers
pendientes y reintentos ante fallos quedan como
validaciones adicionales.

## 10. Recuperación y persistencia

Se realizaron reinicios individuales de Backend,
PostgreSQL y Redis.

También se recreó Redis, descartando deliberadamente
su almacenamiento transitorio.

Se verificó:

- Conservación de los registros evaluados.
- Conservación del ciphertext y material criptográfico.
- Descifrado posterior mediante API REST.
- Recuperación de alertas.
- Emisión de nuevos tickets.
- Reconexión WebSocket.
- Continuidad de secuencias de mensajes.
- Recuperación REST de mensajes enviados mientras
  el participante de prueba estaba desconectado.

PostgreSQL permanece como fuente autoritativa de
los datos de negocio.

Redis actúa como infraestructura de estado transitorio.

Los snapshots evaluaron identificadores, determinados
estados de negocio y material criptográfico registrado.
No representan una comparación de todos los campos
de la base de datos.

## 11. Incidencia DQA-INC-002

### Descripción

Después de recrear Redis con Backend activo,
la primera conexión WebSocket recibió HTTP 403.

El comportamiento fue reproducido en tres intervenciones.

### Diagnóstico

La instrumentación temporal del consumidor permitió
identificar un ConnectionError durante la ejecución de:

RedisChannelLayer.group_add()

El consumo del ticket, la adquisición del lease y
el establecimiento de continuidad habían finalizado
correctamente antes del rechazo.

La reutilización de conexiones obsoletas del pool
asíncrono constituye la causa interna probable,
aunque no fue demostrada definitivamente.

### Impacto

- Disponibilidad temporal del servicio realtime.
- Sin pérdida de datos persistentes detectada.
- Recuperación mediante un nuevo ticket.
- Sin necesidad de debilitar la autorización.

### Mitigación

Se validó un mantenimiento coordinado:

1. Detener Backend.
2. Recrear Redis.
3. Esperar que Redis se encuentre saludable.
4. Iniciar Backend.
5. Validar la primera conexión WebSocket.
6. Validar recuperación REST.

La primera conexión resultó satisfactoria sin
reintentos en la intervención coordinada.

Estado: mitigada operativamente.

La recuperación automática ante interrupciones
imprevistas deberá validarse desde Web y Mobile.

## 12. Rendimiento

Se realizaron dos pruebas progresivas de carga HTTP.

Las operaciones consistieron en consultas de historial
de mensajes y detalle de alertas.

### Primera prueba

Se utilizó una identidad autenticada.

| Concurrencia | Peticiones | Correctas | p95 ms |
|---|---:|---:|---:|
| 1 | 10 | 10 | 159,51 |
| 5 | 50 | 50 | 203,92 |
| 10 | 100 | 100 | 377,24 |
| 25 | 200 | 199 | 958,28 |

La prueba se interrumpió por una respuesta HTTP 429.

El endpoint afectado posee una cuota nominal de lectura
de 120 peticiones por usuario por minuto.

No se modificaron los mecanismos de rate limiting.

### Segunda prueba

Se distribuyeron las peticiones entre tres identidades
sintéticas autorizadas, respetando las cuotas previstas.

| Concurrencia | Peticiones | Correctas | p95 ms | Req/s |
|---|---:|---:|---:|---:|
| 25 | 150 | 150 | 796,63 | 24,99 |
| 50 | 300 | 300 | 1516,46 | 31,86 |

Resultados acumulados:

- Peticiones: 810.
- Respuestas satisfactorias: 809.
- HTTP 429: 1.
- HTTP 5xx: 0.
- Timeouts: 0.
- Respuestas inválidas: 0.

Se utilizó un objetivo provisional de p95 <= 1000 ms.

El nivel de 25 peticiones concurrentes cumplió el
objetivo en la segunda prueba.

El nivel de 50 peticiones mantuvo estabilidad funcional,
pero superó el objetivo de latencia.

Estas pruebas fueron breves y utilizaron datos sintéticos.
No representan 50 usuarios independientes, escrituras
concurrentes ni capacidad productiva máxima.

## 13. Consumo de recursos

Máximos históricos de los cgroups al finalizar
la segunda prueba:

| Servicio | Memoria máxima MiB | PIDs máximos |
|---|---:|---:|
| Backend | 152,36 | 58 |
| PostgreSQL | 122,65 | 59 |
| Redis | 12,97 | 13 |

Se observaron períodos de CPU throttling en Backend
y PostgreSQL.

No se registraron:

- Eventos OOM.
- OOM kills.
- Alcance del límite de memoria.
- Alcance del límite de PIDs.
- Reinicios inesperados.
- Pérdida de integridad del baseline.

Se mantienen los límites inicialmente configurados.

Su suficiencia deberá reevaluarse en staging y
producción según las cargas reales.

## 14. Rotación efectiva de logs

Se utilizó un contenedor descartable, sin red,
sin volúmenes y sin credenciales.

Resultados:

- Contenido sintético generado: aproximadamente 64 MiB.
- Archivos retenidos: 5.
- Bytes retenidos: 48249397.
- Espacio retenido: 46,01 MiB.
- Registros retenidos: 11583.
- Eliminación de registros antiguos: validada.
- Conservación de registros recientes: validada.
- Eliminación del contenedor descartable: validada.

Se verificó además la configuración efectiva
json-file 10m 5 en los tres servicios de QA.

## 15. Procedimiento operativo de mantenimiento

Para intervenciones planificadas sobre Redis:

1. Verificar disponibilidad de backups.
2. Detener timers y workers asociados.
3. Confirmar que no existan trabajos activos.
4. Detener Backend.
5. Recrear Redis cuando corresponda.
6. Esperar su estado saludable.
7. Iniciar Backend.
8. Validar health check y migraciones.
9. Validar REST, WebSocket y workers.
10. Reanudar timers y operación habitual.

No eliminar volúmenes de PostgreSQL.

No utilizar docker compose down -v, FLUSHALL
ni operaciones de limpieza indiscriminada.

## 16. Riesgos residuales

| ID | Hallazgo | Tratamiento |
|---|---|---|
| DQA-INC-002 | Error realtime tras recrear Redis | Mitigación operativa |
| DQA-R01 | Latencia superior al objetivo a 50 concurrentes | Evaluación posterior |
| DQA-R02 | Deprecación del protocolo WS de Uvicorn | Actualización futura |
| DQA-R03 | Errores genéricos contabilizados por Redis | Diagnóstico pendiente |
| DQA-R04 | Pérdida de cuotas de rate limiting | Evaluar persistencia |
| DQA-R05 | Reconexión automática Web y Mobile | QA conjunto |
| DQA-R06 | Recuperación de workers ante fallos | Pruebas adicionales |
| DQA-R07 | Vulnerabilidades y actualización de imágenes | Auditoría pendiente |
| DQA-R08 | Segmentación de redes Docker | Hardening posterior |

Estos riesgos no se consideran resueltos por el
presente documento.

## 17. Evidencias

Las evidencias completas se conservan fuera del
repositorio en el entorno QA local.

- Archivos inventariados: 41.
- Permisos de archivos: 600.
- Manifiesto: evidence-SHA256SUMS.txt.

SHA-256 del manifiesto:

96c22299b25e2ea81de2b6007b80a4da6528e5f5a3d41bb65246a44f8288765c

El manifiesto permite verificar integridad posterior,
pero no constituye una firma digital.

No se versionan credenciales, snapshots, archivos
de entorno ni logs completos de diagnóstico.

## 18. Despliegue y rollback

El despliegue deberá realizarse desde Main,
preservando las imágenes y volúmenes existentes.

Antes del despliegue:

- Verificar el estado del repositorio.
- Identificar imágenes y contenedores actuales.
- Identificar el volumen persistente de PostgreSQL.
- Generar y verificar un backup local en la VPS.
- Detener las automatizaciones correspondientes.

Después del despliegue:

- Verificar los controles efectivos del runtime.
- Verificar integridad y disponibilidad.
- Comprobar Django y migraciones.
- Validar REST, WebSocket y workers.
- Restablecer las automatizaciones.

Ante un fallo, recuperar la configuración Compose
anterior utilizando el commit previo identificado,
sin eliminar los volúmenes persistentes ni actualizar
imágenes accidentalmente.

El procedimiento detallado se validará antes de
realizar la intervención sobre staging.

## 19. Conclusión

El hardening aplicado reduce los privilegios del
runtime, protege el filesystem de Backend, establece
límites de recursos y restringe el crecimiento de logs.

Las validaciones locales permiten avanzar hacia
un despliegue controlado en staging.

La aprobación de esta intervención no constituye
una autorización para habilitar producción ni
incorporar usuarios infantiles reales.
