# HeyKids! — Hardening del runtime Docker

## 1. Información del documento

- Versión: 1.1
- Fecha: 2026-12-10
- Fase: PRE-PROD F2.2
- Proyecto: HeyKids!
- Commit base: 863a120
- Estado: validado en QA local y staging
- Despliegue en staging: completado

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
| DQA-R09 | Identificación del origen detrás de reverse proxy | Validar política de proxies confiables antes de producción |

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

## 20. Despliegue efectivo en staging

### 20.1. Información de la intervención

- Fecha: 2026-12-10.
- Entorno: staging.
- Commit anterior: 863a120.
- Commit desplegado: 5630cf3.
- Estrategia: actualización fast-forward desde Main.
- Reconstrucción de imágenes: no.
- Actualización de imágenes: no.
- Restauración de base de datos: no requerida.
- Rollback: no requerido.

### 20.2. Procedimiento ejecutado

1. Verificación del repositorio y sus referencias remotas.
2. Identificación de imágenes y contenedores originales.
3. Identificación del volumen persistente de PostgreSQL.
4. Preparación y validación del Compose de rollback.
5. Pausa de timers y finalización de workers.
6. Detención controlada del Backend.
7. Generación y verificación del backup PostgreSQL.
8. Preservación de logs anteriores.
9. Actualización del repositorio desde Main.
10. Recreación coordinada de PostgreSQL y Redis.
11. Verificación de persistencia.
12. Recreación del Backend.
13. Validación efectiva de seguridad y recursos.
14. Validación criptográfica, REST y WebSocket.
15. Reactivación de workers y timers.
16. Confirmación de ejecuciones automáticas.
17. Consolidación de evidencias.

No se modificaron las unidades systemd, la topología
de red, Tailscale ni las reglas de firewall.

### 20.3. Preservación de imágenes

Las tres imágenes utilizadas antes de la intervención
fueron conservadas durante la recreación.

| Servicio | Image ID abreviado |
|---|---|
| Backend | 17e090280333 |
| PostgreSQL | d3e1620b530c |
| Redis | becdda6c7f4b |

Se utilizaron las opciones --no-build y --pull never
para evitar actualizaciones no previstas.

Los identificadores de los contenedores cambiaron,
mientras que los identificadores de las imágenes
permanecieron sin modificaciones.

## 21. Validaciones efectivas en staging

### 21.1. Seguridad del runtime

| Control | Backend | PostgreSQL | Redis |
|---|---|---|---|
| UID efectivo | 10001 | 70 | 999 |
| CapEff | 0 | 0 | 0 |
| CapBnd | 0 | a80425fb | 0 |
| NoNewPrivs | 1 | 1 | 1 |
| Seccomp | 2 | 2 | 2 |
| Core soft/hard | 0/0 | 0/0 | 0/0 |
| OOM kills observados | 0 | 0 | 0 |

Se verificaron las restricciones mediante Docker
HostConfig, procfs y cgroups del kernel Linux.

El root filesystem de Backend permanece en modo
read-only.

El tmpfs de /tmp conserva una capacidad de 64 MiB,
permisos 1777 y las opciones noexec, nosuid y nodev.

La prueba de escritura temporal fue satisfactoria.

### 21.2. Recursos efectivos

| Servicio | Memoria máxima | CPU | PIDs |
|---|---|---|---|
| Backend | 1 GiB | 2 vCPU | 128 |
| PostgreSQL | 1 GiB | 2 vCPU | 128 |
| Redis | 512 MiB | 1 vCPU | 64 |

Los tres servicios tienen memory.swap.max=0.

No se observaron eventos OOM ni reinicios inesperados
durante la validación.

Consumo puntual posterior a la recreación:

| Servicio | Memoria MiB | PIDs |
|---|---:|---:|
| Backend | 73,39 | 5 |
| PostgreSQL | 27,95 | 9 |
| Redis | 5,414 | 6 |

Estos valores representan una observación puntual,
no una medición de capacidad máxima.

### 21.3. Logging

Se confirmó la configuración efectiva:

- Driver: json-file.
- max-size: 10m.
- max-file: 5.

La rotación fue comprobada experimentalmente en QA.

En staging se verificó la configuración efectiva,
sin generar carga artificial de logging.

### 21.4. Exposición de servicios

Backend conserva su publicación exclusivamente
sobre la dirección de Tailscale configurada.

PostgreSQL y Redis permanecen sin puertos publicados.

No se realizaron escaneos externos durante
esta intervención.

## 22. Persistencia y recuperación criptográfica

### 22.1. Backup preventivo

- Formato: PostgreSQL custom.
- Tamaño: 248183 bytes.
- Permisos: 600.
- Legibilidad del archivo: verificada.
- Inventario del contenido: verificado.
- Integridad SHA-256: verificada.

El backup permanece fuera del repositorio,
dentro del almacenamiento protegido de la VPS.

Este archivo específico no fue restaurado en un
entorno independiente.

### 22.2. Persistencia de PostgreSQL

Se conservó el volumen persistente original.

Se compararon las cantidades de registros de las
47 tablas antes y después del despliegue.

Resultado: 47 de 47 tablas sin diferencias
en sus cantidades de registros.

La última comparación se realizó antes de
reactivar los workers.

SHA-256 del inventario de cantidades:

7a42f79d6e50461da2881cc1b86c959922b1f0d0787d0fce2e818a665c98bab6

La igualdad de cantidades no constituye una
comparación completa de todos los campos.

### 22.3. Recuperación criptográfica

- DEK recuperadas: 2/2.
- Mensajes descifrados y autenticados: 9/9.
- Mensajes AAD v1: 5/5.
- Mensajes AAD v2: 4/4.
- Transacción de base de datos: read-only.

No se imprimieron claves ni contenido de mensajes.

No existían registros AAD v3 en el baseline,
por lo que esta validación no comprende esa modalidad.

La primera ejecución del script de validación
se interrumpió por un AttributeError.

El script corregido utilizó user_type en lugar
de role y separó la recuperación criptográfica
de la selección de la identidad de prueba.

La segunda ejecución fue satisfactoria.

No se requirieron modificaciones del código
de negocio ni de los registros persistentes.

## 23. Validaciones funcionales en staging

| Control | Resultado |
|---|---|
| Django system check | Sin problemas |
| Migraciones pendientes | Ninguna |
| Health check Django | OK |
| Health check PostgreSQL | OK |
| Health check Redis | OK |
| REST sin autenticación | HTTP 401 |
| REST autenticado | HTTP 200 |
| Recuperación del mensaje autorizado | Correcta |
| Emisión de ticket WebSocket | HTTP 200 |
| Handshake WebSocket | Aceptado |
| Evento connection.ready | Recibido |

Las pruebas se realizaron desde el contenedor
Backend utilizando una identidad existente y
un access token generado temporalmente en memoria.

No se crearon usuarios, conversaciones, mensajes
ni alertas durante esta prueba funcional.

La validación no sustituye las pruebas de login,
autorización y reconexión desde Web y Mobile reales.

## 24. Continuidad operativa

Se ejecutaron manualmente ambos workers antes
de reactivar sus timers.

Los resultados fueron satisfactorios.

Posteriormente se verificaron ejecuciones
automáticas el 2026-12-10 a las 16:30 UTC-03:00.

| Worker | Inicio | Finalización | Exit code |
|---|---|---|---|
| Delivery | 16:30:08 | 16:30:10 | 0 |
| Reconcile | 16:30:05 | 16:30:08 | 0 |

Ambos timers quedaron activos y habilitados.

No se identificaron unidades systemd fallidas.

El health check posterior confirmó la
disponibilidad de los tres servicios.

## 25. Estado de DQA-INC-002

La secuencia coordinada de mantenimiento
validada en QA se aplicó también en staging.

Backend se detuvo antes de recrear Redis y
se recreó después de verificar su disponibilidad.

La primera conexión WebSocket de la prueba
posterior fue aceptada correctamente.

Estado: mitigada operativamente en QA y staging.

No se considera resuelta la causa interna
del incidente.

Continúa pendiente evaluar la recuperación
automática ante interrupciones imprevistas.

## 26. Evidencias definitivas

### QA local

- Archivos inventariados: 41.
- Manifiesto: evidence-SHA256SUMS.txt.
- Integridad verificada: 41/41.

SHA-256:

96c22299b25e2ea81de2b6007b80a4da6528e5f5a3d41bb65246a44f8288765c

### Staging

- Archivos del manifiesto inicial: 24.
- Evidencia complementaria: ejecución automática
  posterior al mantenimiento.
- Permisos de archivos verificados: 600.

Manifiesto inicial:

deployment-SHA256SUMS.txt

SHA-256:

5f77a0ba653d697a8060cd56e348270616a9837d2a0f052118423ced13e7aa11

Manifiesto complementario:

deployment-closure-SHA256SUMS.txt

SHA-256:

4f87612d02d304f388b1acd80253d9dfccf00f10be326b95f8891ecd95074db2

El manifiesto complementario vincula el manifiesto
anterior con la evidencia de automatizaciones.

Se conservaron las ejecuciones fallidas del
script de validación para mantener trazabilidad.

Estos manifiestos permiten comprobar integridad,
pero no constituyen firmas digitales.

## 27. Aceptación técnica y cierre de F2.2

El hardening del runtime Docker se encuentra
implementado, validado en QA y desplegado
satisfactoriamente en staging.

Se considera aceptada la intervención dentro
del alcance definido.

Los riesgos residuales permanecen abiertos y
deberán tratarse en las siguientes fases.

En particular:

- Hardening interno de PostgreSQL y Redis.
- Segmentación de redes Docker.
- Auditoría y política de actualización de imágenes.
- Recuperación automática ante fallos de Redis.
- Persistencia y comportamiento del rate limiting.
- Identificación segura del origen detrás de Nginx.
- Validación integral desde Web y Mobile.
- Evaluación de rendimiento en condiciones reales.

La numeración de la matriz inicial resume las
actividades de QA. Las evidencias originales son
la referencia para la trazabilidad individual.

El cierre de F2.2 no implica certificación CIS,
aprobación integral de seguridad ni autorización
para incorporar usuarios infantiles reales.

Siguiente fase: F2.3 — Hardening de PostgreSQL y Redis.

## 28. Historial de versiones

| Versión | Fecha | Descripción |
|---|---|---|
| 1.0 | 2026-12-10 | Diseño, implementación y QA local |
| 1.1 | 2026-12-10 | Despliegue, validación y aceptación técnica en staging |
