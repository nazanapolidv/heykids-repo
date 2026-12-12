# HeyKids! — Redis Hardening

## R07 — Timeouts, conexiones y protección de recursos

Version: 1.0

Estado: aceptado dentro del alcance QA de R07.

### 1. Alcance

Se definio, implemento y valido una politica centralizada
de conexiones Redis para el backend de HeyKids!.

La etapa comprende timeouts, retries, pools, limites
globales, proteccion de buffers, memoria de clientes,
Maintenance Notifications y recuperacion ante fallos.

No comprende el despliegue definitivo en staging.

### 2. Baseline tecnico

- Rama: security/redis-hardening.
- Commit base: 8fa3bc8376011e2d79f72adb7a6b5c07de534d35.
- Redis: 8.10.1.
- redis-py: 8.1.0.
- channels-redis: 4.3.0.
- ACL: v0.1.

Las pruebas se realizaron utilizando las imagenes QA
registradas y redes Docker internas.

### 3. Politica de conexiones del backend

| Parametro | Health | Sync | Channels |
|---|---:|---:|---:|
| Connect timeout | 1 s | 1 s | 1 s |
| Socket timeout | 1 s | 1 s | 10 s |
| Max connections | 1 | 16 | 64 |
| Command retries | 0 | 0 | 0 |
| Socket keepalive | True | True | True |
| Maintenance Notifications | False | False | False |
| Health check interval | 0 | 0 | 0 |
| Decode responses | False | True | False |

Se conserva la negociacion de protocolo existente.
Las conexiones runtime inspeccionadas negociaron RESP3.

La politica centralizada se encuentra en:

    modules/common/redis_policy.py

Se preservan las caches existentes y la independencia
de los pools correspondientes a las identidades ACL.

El healthcheck cierra su cliente Redis explicitamente
mediante un context manager.

Se rechazan query strings y fragmentos en las URLs Redis
para evitar sobrescrituras de la politica.

La validacion de URLs no exige por si misma credenciales
ACL, una DB especifica ni transporte TLS.

### 4. Limites candidatos del servidor

| Parametro | Valor |
|---|---|
| maxmemory | 256 MiB |
| maxmemory-policy | noeviction |
| maxclients | 256 |
| maxmemory-clients | 32 MiB |
| tcp-keepalive | 60 s |
| timeout | 0 |
| tcp-backlog | 511 |
| io-threads | 1 |
| client-query-buffer-limit | 2 MiB |
| proto-max-bulk-len | 4 MiB |
| client-output-buffer-limit normal | 4 MiB hard |

La configuracion de output buffer no utiliza soft limit.

El limite RESP bulk no implica que una solicitud de 4 MiB
sea admitida: el query buffer puede imponer restricciones
adicionales.

El maxmemory de Redis no constituye un limite absoluto
del consumo RSS del proceso ni del consumo Docker.

Los limites fueron evaluados experimentalmente.
No constituyen capacidad comercial garantizada.

### 5. Contrato funcional de Channels

- Backend: RedisChannelLayer.
- Capacity: 100.
- Expiry: 60 segundos.
- Group expiry: 120 segundos.
- Blocking receive interno: 5 segundos.
- Socket timeout: 10 segundos.
- Pool maximo: 64 conexiones por event loop y host.

No se modifican los parametros funcionales existentes.

### 6. Resultados

| Validacion | Aprobadas |
|---|---:|
| Timeouts y retries | 19/19 |
| Pool exhaustion | 17/17 |
| Maxclients | 23/23 |
| Buffers y protocolo | 18/18 |
| Client memory eviction | 25/25 |
| Maintenance Notifications | 23/23 |
| Pruebas unitarias | 18/18 |
| Live policy | 25/25 |
| Application fail-closed | 44/44 |
| Connection failures | 30/30 |
| Real OOM regression | 16/16 |
| Channel layer integration | 34/34 |
| Total R07 | 292/292 |
| Acumulado R01-R07 | 657/657 |

El recuento representa comprobaciones y regresiones de
las ejecuciones aceptadas, no requisitos independientes.

La prueba OOM real omitida deliberadamente en la suite
sin red fue ejecutada satisfactoriamente en R07.6.5.

### 7. Hallazgos experimentales

#### 7.1. Limites de conexiones

El servidor rechazo conexiones nuevas al alcanzar 256.

Las conexiones existentes evaluadas siguieron operativas.

No existe una reserva efectiva de conexiones para health
ni para administracion.

El agotamiento local de los pools produjo
MaxConnectionsError sin nuevas conexiones TCP.

Los servicios sincronos preservaron sus contratos
fail-closed y recuperaron las operaciones al disponer
nuevamente de conexiones.

#### 7.2. Proteccion de buffers

Se verificaron desconexiones por limites individuales
de query buffer y output buffer.

Se verifico el rechazo de una longitud RESP bulk
superior al limite configurado.

Las causas fueron diferenciadas mediante contadores
del servidor.

#### 7.3. Client memory eviction

Se verifico una desconexion atribuible a la presion
agregada de memoria de clientes.

No se produjeron key evictions.

El observador administrativo fue protegido temporalmente
en esa prueba. La proteccion se retiro al finalizar.

No se presume que health o administracion queden
automaticamente exentos de client eviction.

#### 7.4. Maintenance Notifications

La comparacion de R07.4 produjo diez errores baseline
de negociacion y cero en la configuracion candidata.

Los clientes productivos operaron posteriormente sin
monkeypatches de constructores y sin errores adicionales.

No se ampliaron permisos ACL.

No se atribuyen retrospectivamente todos los errores
historicos de staging a este mecanismo.

#### 7.5. Fallos de conectividad

Se validaron diez excepciones de dominio ante rechazo
TCP inmediato.

El healthcheck devolvio HTTP 503 con PostgreSQL simulado.

Socket timeout de continuidad observado: 1.000558 s.

Socket timeout de health observado: 1.002118 s.

El cliente cacheado recupero la conectividad mediante
una nueva conexion TCP despues del timeout.

Cero retries no impide una nueva conexion para una
operacion posterior e independiente.

#### 7.6. Regresion OOM

La regresion permanente de R05 se ejecuto sin cambios.

La politica productiva preservo el rechazo de admision
y renovacion de leases bajo OOM.

La liberacion continuo permitida.

No se produjeron key ni client evictions durante
esa regresion.

No se produjo un OOM Kill del kernel.

#### 7.7. Channels

Se verificaron send, receive, fan-out, group discard
y capacidad de cola.

Se rechazo la operacion adicional al alcanzar
100 mensajes en el canal general evaluado.

Se saturaron las 64 conexiones del pool asincrono.

Las cinco operaciones evaluadas fueron rechazadas
mediante MaxConnectionsError.

Blocking receive exitoso: 5.553072 s.

Socket timeout observado: 10.010274 s.

El mismo channel layer y pool recuperaron la
operatividad mediante una nueva conexion TCP.

No se ampliaron permisos para ejecutar layer.flush().

### 8. Topologia y presupuesto de conexiones

El Dockerfile utiliza Uvicorn sin un argumento
explicito --workers.

El numero efectivo de procesos de staging no fue
medido durante esta etapa.

Se identificaron llamadas a async_to_sync,
sync_to_async y get_channel_layer.

Tambien se identificaron procesos independientes
de entrega y reconciliacion de alertas.

Sus dependencias transitivas y consumo de Redis
todavia deben comprobarse.

Presupuesto simplificado:

    C = P * (80 + 64 * L) + 16

P representa procesos equivalentes del backend.
L representa event loops concurrentes por proceso.

Se supone un host Redis y cinco pools sync por proceso.

Los 16 adicionales representan un margen operativo
propuesto, no una reserva efectiva del servidor.

| Procesos | Loops por proceso | Presupuesto |
|---:|---:|---:|
| 1 | 1 | 160 |
| 1 | 2 | 224 |
| 2 | 1 | 304 |
| 3 | 1 | 448 |

La formula no constituye una cota estricta.

No incluye exhaustivamente procesos auxiliares,
concurrencia de creacion de clientes cacheados,
cambios de URLs, reemplazos de caches ni otros
event loops temporales.

Se mantiene maxclients=256 como candidato.

La topologia efectiva y capacidad representativa
deberan validarse antes del despliegue.

### 9. Incidentes de validacion resueltos

R07.4:

El contador final del procedimiento esperaba
incorrectamente 24 comprobaciones.

Las 23 comprobaciones funcionales resultaron aprobadas.

Se preservo el registro original y se genero una
reconciliacion independiente con hashes SHA256.

R07.5.2:

Cinco pruebas fallaron al consultar una opcion interna
del pool que redis-py no conserva cuando Maintenance
Notifications esta deshabilitado.

Se corrigieron las assertions mediante
maint_notifications_enabled().

Se incorporaron dos controles positivos.

El codigo productivo permanecio sin modificaciones
durante esa correccion.

El rerun aprobo 18 pruebas y omitio intencionalmente
la regresion OOM real por ausencia de red.

### 10. Riesgos residuales

R07-RISK-01:
Saturacion global y ausencia de reserva efectiva de
conexiones administrativas.
Tratamiento: R08/R09.

R07-RISK-02:
Posible desconexion de clientes legitimos por presion
agregada de memoria.
Tratamiento: R08/R10.

R07-RISK-03:
Dimensionamiento con multiples procesos, event loops,
procesos auxiliares y clientes cacheados.
Tratamiento: R10/R11.

R07-RISK-04:
Perdida de respuesta despues de ejecutar una operacion
Redis no idempotente.
Tratamiento: R10.
No se garantiza exactly-once delivery.

R07-RISK-05:
Exposicion potencial de argumentos o contenido de
solicitudes en logs Redis.
Tratamiento: R08.

R07-RISK-06:
Connect timeout ante descarte silencioso de paquetes
TCP y comportamiento temporal de keepalive pendientes
de validacion especifica.
Tratamiento: R10.

R07-RISK-07:
Compatibilidad de las URLs de despliegue y ciclo de
vida durante rotacion de credenciales.
Tratamiento: R11.

R07-RISK-08:
Healthcheck integral con PostgreSQL real.
Tratamiento: R09.

R07-RISK-09:
WebSocket E2E, fan-out representativo y recuperacion
mediante REST catch-up.
Tratamiento: R10.

R07-RISK-10:
Comportamiento de las operaciones Channels bajo OOM.
Tratamiento: R10.

Se conserva el riesgo residual R06 correspondiente
a la perdida de estado de rate limiting tras reinicio.

### 11. Cambios de codigo

Archivos modificados:

- config/settings.py.
- core/health.py.
- modules/common/rate_limiting.py.
- modules/messaging/ws_auth.py.
- modules/messaging/ws_continuity.py.
- modules/messaging/ws_leases.py.

Archivos nuevos:

- modules/common/redis_policy.py.
- modules/messaging/tests/test_redis_connection_policy.py.

Se incorporaron 16 pruebas permanentes de politica.

La regresion permanente de leases bajo OOM se conserva.

La revision final verifico los 328 archivos del snapshot.

### 12. Estado de aceptacion

Validacion funcional: aprobada.

Revision de codigo: aprobada dentro de su alcance.

Topologia declarada: relevada.

Capacidad definitiva: pendiente.

Configuracion Redis: candidata.

Commit local: ea6e2fe58e5761ea4431e6e43719ad10b149a209.

Push: no realizado.

Merge: no realizado.

Staging: sin cambios.

La aceptacion formal de R07 queda registrada mediante
el commit local verificado y el presente documento.


### 13. Registro definitivo de cierre

- Fecha de cierre UTC: 2026-12-12T00:03:48.447176+00:00.
- Rama: security/redis-hardening.
- Commit padre: 8fa3bc8376011e2d79f72adb7a6b5c07de534d35.
- Commit R07: ea6e2fe58e5761ea4431e6e43719ad10b149a209.
- Archivos incorporados al commit: 8.
- Archivos del backend verificados: 328.
- Evidencias verificadas: 40.
- Comprobaciones R07: 292/292.
- Comprobaciones acumuladas: 657/657.
- Working tree al cierre: limpio.

Mensaje del commit:

    feat(security): enforce centralized Redis connection policy

Manifiesto de evidencias consolidado:

    redis-r07-evidence.sha256

SHA256 del manifiesto:

    0bdc201b84ea8a0d6af60e79e09f46277e58e5ba4ffe7234324c2705c3a8b1bc

El borrador original permanece intacto.

La configuracion del servidor Redis permanece como
candidata hasta completar las validaciones de capacidad
y la consolidacion del despliegue.

Los riesgos residuales documentados permanecen abiertos.

R07 se acepta dentro del alcance funcional y tecnico QA.
Esta aceptacion no implica aprobacion de produccion.

No se realiza push, merge ni despliegue en staging.
