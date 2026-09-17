# HeyKids! — M4 Messaging 1:1
## Documento técnico final as-built

**Proyecto:** HeyKids!  
**Milestone:** M4 — Messaging 1:1  
**Estado:** Implementado, probado y validado en staging
**Fecha de consolidación:** 2026-09-15
**Versión documental:** 1.0-as-built
**Branch de cierre técnico:** `feat/m4-messaging`
**Source checkpoint:** `d7c3e8b`
**Imagen final validada en staging:** `sha256:ce9b97211d89e0021726d64103e15652a1943249b65b39bcb63e3aae1d0e899f`

---

# 0. Propósito y precedencia

Este documento describe el estado **realmente construido** de M4 al finalizar implementación, pruebas y validación operativa. Sustituye al documento de diseño previo de M4 como fuente técnica vigente del milestone. El estado documental anterior queda preservado en el historial Git de `docs/m4-messaging.md` como registro histórico del diseño previo a la implementación.

La regla de precedencia para M4 queda:

1. este documento as-built describe el comportamiento vigente;
2. código y migraciones en `d7c3e8b` son la evidencia ejecutable;
3. la baseline sirve para explicar decisiones originales y evolución;
4. cualquier cambio posterior deberá documentarse como nueva evolución y no reescribir silenciosamente el estado aquí registrado.

M4.12 — Implementación: **CERRADO**.
M4.13 — Staging / validación operativa: **CERRADO**.
M4.14 — Consolidación documental: este documento constituye la consolidación final del milestone.

---

# 1. Alcance final de M4

M4 implementa mensajería segura 1:1 entre cuentas infantiles autorizadas.

Incluye:

- CHILD ↔ CHILD;
- conversación 1:1 persistente;
- mensajes de texto;
- autorización derivada del estado actual de Contacts;
- historial durable en PostgreSQL;
- orden canónico por `Message.sequence`;
- idempotencia por `(sender, client_message_id)`;
- cifrado de contenido en aplicación con AES-256-GCM;
- envelope encryption con DEK por generación de `ConversationKey` y KEK externa;
- REST para resolve, inbox, detalle, historial, send y emisión de WS ticket;
- WebSocket realtime best-effort;
- recuperación/catch-up por REST;
- rate limiting distribuido con Redis;
- autenticación WebSocket por ticket efímero single-use;
- anti-abuso por leases de conexiones;
- continuidad frente a pérdida/reinicio de Redis;
- soporte multi-device;
- Web + Mobile bajo el mismo contrato backend;
- fail-closed ante estados inconsistentes o dependencias críticas indisponibles.

Fuera del alcance de M4 permanecen read receipts, typing, presence, grupos, media/audio, push notifications, Risk Engine funcional completo, alerts, supervisión realtime completa, transactional outbox, exactly-once delivery y KMS/HSM enterprise.

---

# 2. Arquitectura final

La arquitectura sigue siendo un **Modular Monolith** Django/ASGI.

Para Messaging:

```text
Cliente Web / Mobile
        │
        ├── REST ───────────────┐
        │                       │
        └── WebSocket           │
                │               │
                ▼               ▼
        Django + Channels + servicios M4
                │
        ┌───────┴────────┐
        │                │
        ▼                ▼
   PostgreSQL           Redis
   durable truth      estado efímero
```

Responsabilidades:

- PostgreSQL es la fuente durable de `Conversation`, `ConversationKey`, `Message`, autorización histórica y secuencias.
- Redis no almacena historial durable ni plaintext; se usa para Channel Layer, rate limiting, tickets, leases y continuidad técnica.
- WebSocket es un canal de entrega realtime best-effort, no la fuente de verdad.
- REST es el mecanismo de recuperación/catch-up ante pérdida de eventos realtime.

---

# 3. Persistencia y modelos

## 3.1. Migración

M4 utiliza una única migración propia:

```text
modules/messaging/migrations/0001_initial.py
```

En staging quedó aplicada:

```text
messaging
 [X] 0001_initial
```

No existe drift de migraciones al cierre.

## 3.2. `Conversation`

Modelo real: `modules.messaging.models.Conversation`.

Propiedades conceptuales persistidas:

```text
id
pair
next_message_sequence
created_at
```

Invariantes:

- una sola `Conversation` por `ContactPair`;
- `next_message_sequence >= 1`;
- no existe un status propio para block/revoke;
- la capacidad de enviar se deriva dinámicamente desde Contacts.

## 3.3. `ConversationKey`

Modelos/enum reales:

```text
ConversationKey
ConversationKeyStatus
```

Campos relevantes:

```text
id
conversation
version
wrapped_dek
wrap_nonce
kek_version
status
created_at
retired_at
```

Estados:

```text
ACTIVE
RETIRED
```

Invariantes:

- máximo una key `ACTIVE` por Conversation;
- versión única por Conversation;
- Messages históricos conservan referencia a la key exacta con que fueron cifrados.

### Materialización lazy final

La semántica final es deliberadamente lazy:

```text
resolve Conversation
→ Conversation puede existir con 0 ConversationKey

primer send nuevo autorizado
→ lock de Conversation
→ si no existe ninguna key
→ crear ConversationKey v1 ACTIVE
→ usarla para cifrar el Message
```

Si existen claves históricas pero ninguna está `ACTIVE`, Messaging **falla cerrado** y no crea silenciosamente una nueva v1. Un estado con múltiples ACTIVE también se considera inconsistente.

## 3.4. `Message`

Modelo real: `modules.messaging.models.Message`.

Campos relevantes:

```text
id
conversation
sequence
sender
authorization_relationship
client_message_id
conversation_key
ciphertext
nonce
created_at
```

No existe columna persistente de body plaintext.

Restricciones relevantes:

- `(conversation, sequence)` único;
- `(sender, client_message_id)` único;
- `sequence >= 1`;
- `authorization_relationship` obligatorio;
- `conversation_key` obligatorio.

---

# 4. Orden canónico y concurrencia

El orden durable de mensajes es `Message.sequence`, no `created_at`.

Asignación:

```text
authorization_transaction()
        ↓
ContactPair lock
        ↓
Conversation lock
        ↓
ConversationKey lock / resolución
        ↓
sequence = next_message_sequence
        ↓
Message INSERT
        ↓
next_message_sequence += 1
        ↓
COMMIT
```

No se utiliza `MAX(sequence) + 1`.

Si la transacción falla, el incremento de `next_message_sequence` también se revierte. Los tests de concurrencia demostraron secuencias contiguas, ausencia de duplicados y rollback sin gaps.

---

# 5. Lifecycle de Conversation

Servicio real:

```python
resolve_conversation(...)
```

Resultado real:

```python
ResolveConversationResult
```

Reglas:

```text
Conversation existente propia
→ devolver la misma incluso si después hubo revoke/block

Conversation inexistente + autorización actual válida
→ crear Conversation

Conversation inexistente + autorización actual inválida
→ no crear
```

La lectura histórica y la autorización actual para enviar son conceptos separados.

Una Conversation histórica propia puede seguir resolviéndose/leyéndose tras un revoke o block, pero no permite nuevos sends mientras Contacts no autorice la comunicación actual.

---

# 6. Envío, idempotencia y autorización transaccional

Servicio real:

```python
send_message(...)
```

Resultado real:

```python
SendMessageResult
```

## 6.1. Idempotencia

Clave:

```text
(sender_id, client_message_id)
```

Un retry sólo es equivalente si coinciden:

- sender;
- `client_message_id`;
- Conversation target;
- body normalizado.

Como el body no se persiste en plaintext, un replay existente se descifra para comparar el contenido normalizado.

Resultado:

```text
retry idéntico
→ mismo Message
→ mismo sequence
→ no recifra
→ no crea nueva fila
→ no redispatcha

mismo client_message_id con body/target incompatible
→ conflicto 409
```

## 6.2. Authorization gate

Messaging reutiliza `modules.common.locking.authorization_transaction`.

Para un Message nuevo se revalida la autorización actual dentro del gate compartido con Contacts. El lock order final es:

```text
authorization_transaction
→ ContactPair
→ Conversation
→ ConversationKey
→ Message INSERT
```

Esto serializa send frente a block/revoke y evita persistir mensajes después de que una operación de autorización incompatible haya ganado la carrera.

---

# 7. Criptografía

Archivos reales:

```text
modules/messaging/crypto/exceptions.py
modules/messaging/crypto/keys.py
modules/messaging/crypto/messages.py
modules/messaging/crypto/providers.py
```

Abstracciones/objetos relevantes:

```text
KeyProvider
EnvKeyProvider
WrappedDEK
EncryptedMessage
generate_dek
wrap_dek
unwrap_dek
rewrap_dek
encrypt_message
decrypt_message
```

## 7.1. Envelope encryption

```text
KEK externa
   ↓ protege
DEK aleatoria de 256 bits
   ↓ protege
Message.body
```

Algoritmo: **AES-256-GCM** mediante `cryptography`.

Nonce de Message y wrapping: 12 bytes / 96 bits, generado criptográficamente.

La DEK nunca se persiste plaintext. PostgreSQL guarda `wrapped_dek` y metadata criptográfica necesaria.

## 7.2. KEK

Settings reales:

```text
MESSAGING_KEK_VERSION
MESSAGING_KEK_B64
```

`EnvKeyProvider` valida:

- versión presente;
- Base64 válido;
- KEK exactamente de 32 bytes;
- KEK distinta de `DJANGO_SECRET_KEY`.

La KEK permanece fuera de PostgreSQL, Git, la imagen Docker y logs.

Staging usa una versión identificada como:

```text
staging-v1
```

El material secreto no se documenta ni se incluye en este archivo.

## 7.3. No es E2EE

El backend autorizado puede descifrar Messages, condición necesaria para futura supervisión, risk y audit. El objetivo de M4 es proteger el contenido frente a una filtración aislada de PostgreSQL, no impedir que el backend autorizado acceda al plaintext durante procesamiento legítimo.

---

# 8. Lecturas, DTOs y paginación

Archivos reales:

```text
read_services.py
selectors.py
dto.py
pagination.py
```

DTOs principales:

```text
MessageView
ConversationView
```

Servicios de lectura implementan:

- conversación por CHILD;
- listado de conversaciones;
- historial de Messages;
- `before` / `after` cursors;
- inbox cursor;
- lectura individual;
- armado de vistas públicas;
- descifrado únicamente dentro del flujo autorizado.

Los cursores están firmados, versionados y scoped al recurso correspondiente. Cursors inválidos, alterados o pertenecientes a otra Conversation fallan cerrado.

`client_message_id` sólo se expone al sender correspondiente.

---

# 9. REST API final

Base:

```text
/api/v1/messaging/
```

Endpoints:

```http
POST /api/v1/messaging/conversations/resolve/
GET  /api/v1/messaging/conversations/
GET  /api/v1/messaging/conversations/{conversation_id}/
GET  /api/v1/messaging/conversations/{conversation_id}/messages/
POST /api/v1/messaging/conversations/{conversation_id}/messages/
POST /api/v1/messaging/ws-ticket/
```

Implementación física:

```text
api/exceptions.py
api/serializers.py
api/throttling.py
api/urls.py
api/views.py
```

La API cubre respuestas contractuales 200/201/400/401/403/404/409/429/500/503 según operación y error, manteniendo respuestas neutrales ante recursos ajenos para reducir enumeración.

---

# 10. Rate limiting distribuido

Archivo real:

```text
modules/messaging/api/throttling.py
```

Backend de rate limiting: Redis DB1.

Implementación final:

- GCRA;
- tiempo obtenido desde Redis (`TIME`);
- Lua para consumo atómico;
- identificadores de CHILD/origin pseudonimizados mediante HMAC;
- fail-closed cuando Redis requerido no está disponible;
- `Retry-After` cuando corresponde.

Cuotas M4:

| Scope | CHILD/min | Origin/min |
|---|---:|---:|
| `message_create` | 30 | 120 |
| `conversation_resolve` | 20 | 80 |
| `read` | 120 | 360 |
| `ws_ticket_issue` | 10 | 60 |
| `global` | 180 | 600 |
| `ws_handshake` | — | 60 |

Un replay idempotente consume cuota global de request, pero no vuelve a consumir `message_create` como una creación nueva.

---

# 11. ASGI, Channels y Redis topology

## 11.1. Channel Layer

Django Channels quedó integrado en ASGI mediante `ProtocolTypeRouter`.

Backend:

```text
channels_redis.core.RedisChannelLayer
```

Redis DB0 se utiliza para Channel Layer/continuidad. Redis DB1 se utiliza para estado efímero de aplicación de Messaging y coexistencia con rate limiting.

Settings reales relevantes:

```text
CHANNEL_LAYER_REDIS_URL
CHANNEL_LAYER_PREFIX
CHANNEL_LAYERS
MESSAGING_WS_REDIS_URL
MESSAGING_RATE_LIMIT_REDIS_URL
MESSAGING_WS_ALLOWED_ORIGINS
MESSAGING_KEK_VERSION
MESSAGING_KEK_B64
```

Configuración Channels final validada:

```text
socket_timeout     = 10 s
socket_connect_timeout = 1 s
capacity           = 100
expiry             = 60 s
group_expiry       = 120 s
```

El timeout se ajustó durante implementación por comportamiento de Redis 8 / `BZPOPMIN` para evitar que el idle normal del Channel Layer se interpretara como fallo.

## 11.2. Redis durability

Redis se considera efímero. No contiene:

- Message plaintext;
- DEK;
- KEK;
- Access/Refresh JWT;
- raw WS ticket;
- historial durable;
- cursor durable del cliente.

Pérdida o reemplazo de Redis puede borrar groups, tickets, counters, leases y estado técnico de continuidad. La corrección funcional depende de reconexión y REST catch-up desde PostgreSQL.

En staging Redis no utiliza actualmente un volumen explícito propio. Esta condición es aceptada para el MVP porque no se le asigna verdad durable.

---

# 12. WebSocket authentication

Archivo real:

```text
modules/messaging/ws_auth.py
```

Endpoint:

```http
POST /api/v1/messaging/ws-ticket/
Authorization: Bearer <access-token>
```

Sólo `CHILD ACTIVE` puede obtener ticket.

Ticket:

```text
32 bytes / 256 bits CSPRNG
base64url
opaque
single-use
TTL <= 60 s
TTL <= tiempo restante del Access
```

Redis persiste el hash del ticket, no el ticket raw. El consumo utiliza operación atómica `GETDEL`.

Tras consumir ticket se relee el User actual desde PostgreSQL y se exige que siga existiendo, activo y de tipo CHILD.

Subprotocolos:

```text
heykids.v1
heykids.ticket.<ticket>
```

Origin:

- browser con Origin: allowlist estricta;
- cliente native sin Origin: no se rechaza sólo por ausencia de Origin;
- ticket sigue siendo obligatorio en ambos casos.

Close codes relevantes:

```text
1009 message too big
4400 protocol violation
4401 auth invalid / access expiry
4403 not allowed
4429 rate limited
1011 server error
1013 service unavailable / continuity failure
```

---

# 13. WebSocket Consumer y protocolo público

Archivos reales:

```text
consumers.py
routing.py
```

Consumer principal:

```text
MessagingConsumer
```

Constantes finales principales:

```text
WS_SUBPROTOCOL = heykids.v1
WS_TICKET_PROTOCOL_PREFIX = heykids.ticket.
WS_CONNECTION_HEALTH_INTERVAL_SECONDS = 30
WS_MAX_INBOUND_FRAME_BYTES = 16 KiB
```

El Consumer no acepta comandos de negocio de Messaging. Los writes siguen siendo REST; WebSocket se utiliza para eventos realtime técnicos/públicos.

Evento de conexión:

```text
connection.ready
```

Evento público de Message:

```text
message.created
version v1
```

`client_message_id` sólo se expone al sender; para el recipient es nulo/no expuesto según la vista pública.

Guard de tamaño:

- frame de aplicación de exactamente 16 KiB: llega a la aplicación y un payload/protocolo no soportado puede cerrar 4400;
- frame mayor a 16 KiB: el transporte Uvicorn/WebSocket cierra 1009.

---

# 14. Dispatch realtime post-commit

Archivo real:

```text
modules/messaging/realtime.py
```

Funciones relevantes:

```text
messaging_user_group_name
dispatch_message_created
```

El dispatch se ejecuta **después del commit PostgreSQL** y publica a los grupos del sender y recipient.

El evento interno contiene únicamente identificadores mínimos:

```json
{
  "type": "internal.message_created",
  "message_id": "...",
  "conversation_id": "..."
}
```

Una falla de Channel Layer después del commit no revierte el Message durable. El cliente recupera mediante REST catch-up.

---

# 15. Catch-up y consistencia cliente

Contrato cliente validado:

```text
DISCONNECTED
→ CONNECT WSS
→ connection.ready
→ SYNCING
→ REST after sync_cursor
→ buffer de realtime
→ merge por Message.id
→ ordenar por sequence
→ LIVE
```

Reglas:

- un evento realtime con sequence alta no avanza por sí solo el cursor durable;
- gaps se recuperan por REST;
- reconnect, foreground, reopen y sincronización periódica vuelven a reconciliar contra PostgreSQL;
- realtime es una optimización de latencia, no la verdad del historial.

---

# 16. Anti-abuso WebSocket y leases

Archivo real:

```text
modules/messaging/ws_leases.py
```

Constantes:

```text
WS_LEASE_TTL_MS = 90000
WS_LEASE_USER_LIMIT = 5
WS_LEASE_ORIGIN_LIMIT = 100
WS_LEASE_CONNECTION_BYTES = 24
```

Diseño final:

- máximo 5 sockets concurrentes por CHILD;
- máximo 100 por network-origin/origin técnico;
- handshake GCRA: 60/min por origin;
- admission atómica mediante Lua;
- tiempo de Redis, no reloj local, para decisiones distribuidas;
- keys pseudónimas HMAC;
- adquisición all-or-nothing de leases;
- renovación periódica desde el health loop;
- renovación no recrea una mitad perdida del lease;
- Redis indisponible → fail-closed;
- liberación al cerrar cuando es posible;
- TTL permite cleanup tras crash.

---

# 17. Continuidad realtime

Archivo real:

```text
modules/messaging/ws_continuity.py
```

Redis DB0 mantiene un epoch técnico:

```text
heykids:messaging:ws-continuity:v1:epoch
```

Tamaño: 32 bytes.

Cada conexión establece un snapshot de:

```text
Redis run_id
channel epoch
```

El establecimiento usa doble lectura del `run_id` y creación del epoch con `SET NX`. La comprobación estricta posterior no recrea un epoch faltante.

Health loop aproximado cada 30 s:

```text
renew lease
→ continuity check
→ idempotent group_add
```

Ante pérdida de continuidad:

```text
close 1013
→ reconnect
→ REST catch-up
```

Esto cubre el caso en que el TCP WebSocket permanezca abierto pero Redis haya perdido estado de groups.

---

# 18. Runtime final

## 18.1. Dependencias Python declaradas

```text
Django==5.2.17
djangorestframework==3.17.2
redis==8.1.0
uvicorn[standard]==0.52.4
djangorestframework-simplejwt==5.5.1
cryptography==50.0.1
channels==4.3.2
channels-redis==4.3.0
```

Runtime observado en staging:

```text
Python 3.14.7
websockets 17.1
Redis server 8.10.1
```

## 18.2. Uvicorn

CMD final de staging:

```text
uvicorn config.asgi:application
  --host 0.0.0.0
  --port 8000
  --ws websockets
  --ws-max-size 16384
  --ws-ping-interval 20
  --ws-ping-timeout 20
```

`--ws websockets` produce una advertencia de deprecación con la versión actual de `websockets`, pero se conserva en M4 porque es el backend exacto validado por E2E. La migración futura a la implementación sans-I/O queda como deuda técnica no bloqueante.

---

# 19. Inventario físico del módulo

Archivos productivos principales:

```text
modules/messaging/
├── api/
│   ├── exceptions.py
│   ├── serializers.py
│   ├── throttling.py
│   ├── urls.py
│   └── views.py
├── crypto/
│   ├── exceptions.py
│   ├── keys.py
│   ├── messages.py
│   └── providers.py
├── migrations/
│   └── 0001_initial.py
├── apps.py
├── consumers.py
├── dto.py
├── exceptions.py
├── models.py
├── pagination.py
├── read_services.py
├── realtime.py
├── routing.py
├── selectors.py
├── services.py
├── validation.py
├── ws_auth.py
├── ws_continuity.py
└── ws_leases.py
```

Suite de tests:

```text
test_api.py
test_api_throttling.py
test_api_throttling_redis.py
test_channel_layer.py
test_concurrency.py
test_crypto.py
test_models.py
test_read_services.py
test_services.py
test_validation.py
test_websocket_auth.py
test_websocket_realtime.py
test_ws_auth.py
test_ws_continuity.py
test_ws_leases.py
test_ws_ticket_api.py
test_ws_ticket_api_redis.py
```

---

# 20. Evidencia de tests final

## 20.1. Conteo por archivo

| Archivo | Tests |
|---|---:|
| `test_api.py` | 30 |
| `test_api_throttling.py` | 10 |
| `test_api_throttling_redis.py` | 4 |
| `test_channel_layer.py` | 6 |
| `test_concurrency.py` | 6 |
| `test_crypto.py` | 20 |
| `test_models.py` | 17 |
| `test_read_services.py` | 30 |
| `test_services.py` | 21 |
| `test_validation.py` | 10 |
| `test_websocket_auth.py` | 28 |
| `test_websocket_realtime.py` | 19 |
| `test_ws_auth.py` | 13 |
| `test_ws_continuity.py` | 8 |
| `test_ws_leases.py` | 9 |
| `test_ws_ticket_api.py` | 9 |
| `test_ws_ticket_api_redis.py` | 1 |
| **Total M4** | **241** |

## 20.2. Regresión M4 final

```text
Found 241 test(s)
Ran 241 tests in 128.868s
OK
```

Además:

```text
python -m compileall -q modules/messaging → PASS
python manage.py check → 0 issues
python manage.py makemigrations --check --dry-run → No changes detected
```

## 20.3. Regresión global M1–M4

Después de corregir la semántica lazy:

```text
Found 1097 test(s)
Ran 1097 tests in 458.230s
OK
```

Por tanto, Accounts, Families, Contacts y Messaging quedaron simultáneamente GREEN sobre el mismo checkpoint productivo `41f068a`; el commit posterior `d7c3e8b` sólo hace portable una aserción de test y no modifica runtime productivo.

---

# 21. E2E local real

Se validó con Uvicorn real usando el mismo perfil de transporte de staging:

```text
--ws websockets
--ws-max-size 16384
--ws-ping-interval 20
--ws-ping-timeout 20
```

Resultados principales:

- `/health/` OK;
- login CHILD;
- emisión de ticket;
- upgrade WebSocket;
- subprotocol correcto;
- `connection.ready`;
- conexión >30 s y ping/pong;
- ticket replay → rechazado;
- exactamente 16 KiB → aplicación cierra 4400 por protocolo no soportado;
- 16 KiB + 1 → transporte cierra 1009;
- reconnect correcto;
- leases liberados/expirados correctamente;
- DB0/DB1 en estado esperado;
- git clean al cierre.

---

# 22. Staging final

Infraestructura validada:

```text
VPS Ubuntu
Docker Compose
backend Django/ASGI/Uvicorn
PostgreSQL 18-alpine
Redis 8-alpine
Tailscale para exposición/control administrativo
systemd: heykids-staging.service
```

El endpoint backend está publicado sobre la IP de Tailscale, no sobre `127.0.0.1` del host.

## 22.1. Source/runtime final

```text
branch  = feat/m4-messaging
HEAD    = d7c3e8b
origin  = d7c3e8b
worktree = clean
```

Imagen final:

```text
sha256:ce9b97211d89e0021726d64103e15652a1943249b65b39bcb63e3aae1d0e899f
```

Estado:

```text
backend  running / healthy
postgres healthy
redis    healthy
systemd  enabled / active
```

Health final:

```json
{"status":"ok","services":{"django":"ok","postgres":"ok","redis":"ok"}}
```

Logs recientes al checkpoint final:

```text
recent_backend_errors = NONE
```

---

# 23. Staging — smoke funcional y continuidad

Durante M4.13 se ejecutó un smoke real por `ws://` sobre Tailscale con un CHILD temporal y posterior cleanup.

Se validó:

- login;
- emisión de ws-ticket;
- handshake;
- subprotocol;
- `connection.ready`;
- ticket single-use / replay rechazado;
- health loop >30 s;
- ping/pong;
- límite 16 KiB;
- 16 KiB + 1 → 1009;
- reconnect;
- continuity epoch presente;
- leases en cero tras cleanup;
- health final correcto.

El usuario temporal del smoke fue eliminado junto con sus objetos dependientes; no quedaron datos temporales persistentes.

## 23.1. Smoke lazy-key posterior a auditoría

Sobre la imagen final se ejecutó en staging una DB temporal de test con cuatro casos específicos:

```text
resolve crea Conversation sin key                     OK
primer send materializa ConversationKey v1 ACTIVE    OK
histórico sin ACTIVE falla cerrado                    OK
dos primeros sends concurrentes se serializan         OK
```

Resultado:

```text
Ran 4 tests in 1.007s
OK
```

La base `test_heykids_staging` fue destruida automáticamente al terminar.

---

# 24. Persistencia, systemd y reboot

Servicio:

```text
/etc/systemd/system/heykids-staging.service
```

Comportamiento relevante:

- espera que exista la IPv4 Tailscale esperada;
- ejecuta Docker Compose;
- recrea el backend cuando corresponde;
- PostgreSQL y Redis permanecen bajo sus restart policies;
- backend queda accesible sólo en la interfaz prevista.

Se realizó reboot de validación.

Resultado definitivo previo al último delta de código:

- backend fue recreado por systemd;
- PostgreSQL mantuvo el mismo container ID;
- Redis mantuvo el mismo container ID;
- migración Messaging permaneció aplicada;
- health volvió a OK;
- continuity epoch permaneció presente en el mismo container Redis;
- leases activas: 0;
- no hubo recreación de PostgreSQL después de aislar su entorno.

Los cutovers posteriores de M4.14 recrearon deliberadamente **sólo backend**, verificando en cada caso que PostgreSQL y Redis conservaran sus IDs.

---

# 25. Backup y rollback

Antes del despliegue inicial M4 se generó dump PostgreSQL:

```text
/opt/heykids/staging/backups/postgres-pre-m4-20260915-192023.dump
```

Tamaño registrado:

```text
101011 bytes
```

SHA-256:

```text
093fad5c992831ebf8cb7095b98b62cfe8940aa806be79afe6eb105af4d1c875
```

Se validó con `pg_restore`.

Backup de environment previo:

```text
/opt/heykids/staging/env/staging.env.pre-m4.20260915-191733
```

Rollback images relevantes:

```text
heykids-staging-backend:pre-m4-20260915-192428
→ sha256:df37b0e9c0078afb123380cbd956f025eef78f8edd34133938dcf756ce87c7e6

heykids-staging-backend:pre-lazy-20260915-203438
→ sha256:059200bc85b763b67ccfe032cf4b35021da85b3a137719e6b4354685c338f4bc
```

Recuperar Messages legibles exige mantener separados:

```text
backup PostgreSQL
+
KEK histórica necesaria
```

La KEK no forma parte del dump.

---

# 26. Corrección de aislamiento de PostgreSQL

Durante la primera validación de reboot se detectó que `postgres` consumía el `env_file` completo de staging. Al agregarse variables M4, el cambio del effective service config provocó una recreación innecesaria del contenedor PostgreSQL y exponía variables backend dentro del servicio DB.

No hubo pérdida de datos: PostgreSQL utilizaba el named volume existente.

Corrección `046335b`:

```yaml
environment:
  POSTGRES_DB: ${POSTGRES_DB}
  POSTGRES_USER: ${POSTGRES_USER}
  POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
```

Resultado:

- backend secrets ausentes del entorno PostgreSQL;
- volumen `heykids-staging_postgres_staging_data` preservado;
- segundo reboot confirmó que PostgreSQL ya no era recreado por cambios de configuración backend.

---

# 27. Incidencias detectadas durante implementación

Las siguientes incidencias fueron detectadas, corregidas y verificadas antes del cierre. No representan comportamiento vigente defectuoso.

## 27.1. Lua de leases

Un test contra Redis real detectó orden incorrecto de argumentos para `ZADD` en el script de admission. Se corrigió antes del cierre del feature.

## 27.2. Ediciones intermedias de tests/throttling

Durante desarrollo se detectaron imports faltantes, uso directo de ORM async no permitido en un test y una edición incompleta de throttling con símbolos faltantes. Todos fueron corregidos antes de integrar los commits definitivos.

## 27.3. Settings WS con `\\n` literal

Una edición scripted introdujo un literal `\\n` en settings y produjo `SyntaxError`. Se corrigió antes de validar runtime.

## 27.4. Redis 8 / Channels

`channels_redis` utilizando Redis 8 podía mantener `BZPOPMIN` en espera más tiempo que el socket timeout original. Se ajustó `socket_timeout` a 10 s para que el idle normal no se interpretara como fallo.

## 27.5. Uvicorn / websockets deprecation

El backend `websockets` utilizado por Uvicorn muestra una advertencia de deprecación en la versión instalada. Se retiene por ser la configuración probada end-to-end; migrar a sans-I/O queda como deuda técnica.

## 27.6. PostgreSQL `env_file`

Descrito en la sección anterior: se aisló el environment de PostgreSQL para evitar recreaciones por variables backend y minimizar exposición de secretos.

## 27.7. ConversationKey eager detectada en auditoría as-built

Durante M4.14 se comprobó que la implementación había quedado creando `ConversationKey` durante `resolve_conversation()`, contradiciendo la baseline lazy.

Se corrigió en:

```text
41f068a fix: materializar clave de conversación al primer mensaje
```

Estado final:

- `resolve_conversation()` no depende de `KeyProvider`;
- resolve deja 0 keys si aún no se envió ningún Message;
- primer send crea v1 ACTIVE bajo lock de Conversation;
- histórico sin ACTIVE falla cerrado;
- regresión Messaging: 241/241;
- regresión backend: 1097/1097;
- staging smoke específico: GREEN.

## 27.8. Excepciones duplicadas

La auditoría detectó definiciones duplicadas de:

```text
MessagingInvalidRequestError
InvalidCursorError
```

Se eliminaron las copias redundantes en el mismo cleanup `41f068a`.

## 27.9. Test no portable de KEK

El primer smoke lazy-key en staging produjo un único fallo porque `test_service_003` esperaba literalmente:

```text
local-v1
```

mientras staging usa correctamente:

```text
staging-v1
```

No fue un fallo criptográfico ni de configuración productiva. Se corrigió el test para comparar:

```python
key.kek_version == self.provider.current_version
```

Commit:

```text
d7c3e8b test: hacer portable la version de KEK de messaging
```

El smoke posterior quedó 4/4 GREEN.

---

# 28. Decisiones ajustadas respecto de la baseline

## 28.1. ConversationKey lazy

La baseline definía correctamente la creación lazy. La primera implementación quedó eager por accidente. La auditoría final lo detectó y el código fue corregido para volver a la decisión original.

Por tanto, **no existe una desviación vigente**: baseline y as-built vuelven a coincidir en este punto.

## 28.2. Detalles físicos concretados durante implementación

La baseline dejó deliberadamente abiertos detalles físicos. El as-built fija ahora:

- `cryptography==50.0.1`;
- `channels==4.3.2`;
- `channels-redis==4.3.0`;
- `redis==8.1.0` cliente Python;
- Redis server observado 8.10.1;
- Uvicorn 0.52.4;
- `websockets` runtime observado 17.1;
- Redis DB0 para Channel Layer/continuidad;
- Redis DB1 para estado efímero M4;
- GETDEL para consumo single-use de ticket;
- Lua + Redis TIME para rate limiting/leases atómicos;
- frame máximo de transporte 16384 bytes;
- ping interval/timeout 20/20 s;
- health loop WS 30 s;
- lease TTL 90 s.

---

# 29. Seguridad y privacidad al cierre

Propiedades verificadas:

- body no se persiste plaintext;
- Redis no guarda plaintext;
- WS ticket raw no se persiste;
- KEK no se incluye en Git, PostgreSQL ni imagen;
- dump DB aislado no basta para descifrar Messages;
- autorización de nuevos sends se revalida dentro del gate transaccional;
- foreign resources no se exponen mediante respuestas enumerables;
- WebSocket no reemplaza la autorización durable;
- Access expiry limita la vida del socket;
- Redis unavailable en funciones críticas produce fail-closed;
- realtime perdido no implica pérdida de Message;
- catch-up reconstruye desde PostgreSQL;
- rate limiting y leases operan con claves pseudónimas.

---

# 30. Commits principales de M4

```text
26fae35 feat: agregar persistencia base de messaging
2a5b4db feat: agregar criptografía base de messaging
07782d2 feat: implementar services e idempotencia de messaging
e434a92 feat: agregar lectura histórica de messaging
7e7c38b feat: agregar resolución y paginación de messaging
12b5bc4 feat: agregar API REST y paginación de messaging
67e54a0 feat: agregar rate limiting distribuido de messaging
4201ce3 feat: configurar channel layer de messaging
d44a1f8 feat: agregar autenticación ws-ticket de messaging
a26d10b feat: agregar consumer websocket de messaging
190de33 feat: agregar dispatch realtime post-commit
289e9c1 test: validar catch-up y consistencia de messaging
9c811eb feat: agregar antiabuso websocket de messaging
05b1f50 feat: agregar continuidad realtime de messaging
169ea28 chore: configurar runtime websocket de messaging
046335b chore: aislar entorno de postgres en staging
41f068a fix: materializar clave de conversación al primer mensaje
d7c3e8b test: hacer portable la version de KEK de messaging
```

---

# 31. Definition of Done final

## Gate A — implementación

```text
M4-MODEL       GREEN
M4-CRYPTO      GREEN
M4-AUTHZ       GREEN
M4-CONC        GREEN
M4-IDEMP       GREEN
M4-SVC         GREEN
M4-API         GREEN
M4-CURSOR      GREEN
M4-WS          GREEN
M4-WSAUTH      GREEN
M4-REDIS       GREEN
M4-CHANNEL     GREEN
M4-RL          GREEN
M4-WSABUSE     GREEN
M4-PRIV        GREEN
M4-REG         GREEN
```

## Gate B — staging

```text
M4-STG GREEN
```

Evidencia operacional:

- migración aplicada;
- health OK;
- backend healthy;
- Postgres/Redis internos;
- KEK runtime disponible;
- E2E WebSocket real validado;
- reboot/systemd validado;
- catch-up/continuidad validado;
- lazy-key smoke final 4/4;
- source/runtime final alineados.

## Gate C — documentación

Este documento consolida:

- arquitectura final;
- clases y archivos reales;
- migración real;
- settings reales;
- dependencias/versiones;
- resultados de tests;
- E2E local;
- staging;
- backup/rollback;
- incidentes;
- cambios respecto de baseline;
- deuda técnica conocida.

---

# 32. Deuda técnica / post-M4

No bloquean M4:

1. migrar Uvicorn desde el backend `websockets` deprecado hacia el backend sans-I/O cuando se decida actualizar el runtime;
2. evaluar persistencia explícita de Redis sólo si futuras funcionalidades asignan valor durable a su estado;
3. implementar rotación operativa de DEK/KEK más allá de las primitivas criptográficas ya disponibles;
4. añadir transactional outbox si se requiere una garantía de delivery superior al realtime best-effort + catch-up;
5. implementar Risk Engine, alerts y supervisión funcional en milestones posteriores;
6. grupos, audio/media, presence, typing, read receipts y push notifications continúan fuera de M4.

---

# 33. Contrato final de M4

El estado construido sostiene el siguiente contrato:

```text
CHILD autorizado
        ↓
resolve Conversation
        ↓
Conversation durable
        ↓
primer send materializa CK v1 ACTIVE si es necesario
        ↓
autorización actual revalidada transaccionalmente
        ↓
idempotencia
        ↓
sequence monotónica por Conversation
        ↓
body AES-256-GCM
        ↓
DEK protegida por KEK externa
        ↓
PostgreSQL COMMIT
        ↓
REST success
        +
realtime post-commit best-effort
        ↓
si realtime se pierde
        ↓
reconnect + REST catch-up
```

Simultáneamente:

```text
block/revoke
→ corta nuevos sends
→ no elimina historial

retry
→ no duplica

rollback
→ no consume sequence

Redis loss
→ no pierde Messages

DB dump sin KEK
→ no revela body

foreign actor
→ no obtiene contenido ajeno

Access expiry
→ termina continuidad del socket y exige nueva sesión/ticket

concurrencia
→ serializada y probada
```

---

# 34. Estado final del milestone

**M4 Messaging 1:1 queda técnicamente implementado, probado y validado en staging.**

Checkpoint final documentado:

```text
source:  d7c3e8b
runtime: sha256:ce9b97211d89e0021726d64103e15652a1943249b65b39bcb63e3aae1d0e899f
M4 tests: 241 / 241 GREEN
backend regression: 1097 / 1097 GREEN
staging lazy-key smoke: 4 / 4 GREEN
health: GREEN
systemd: enabled + active
migration: messaging.0001_initial applied
```

El diseño previo de M4 queda preservado en el historial Git de este archivo como antecedente. Este documento pasa a ser la referencia as-built de M4 hasta que una evolución posterior del sistema requiera una nueva versión.

---

**Fin — M4 Messaging 1:1 / As-Built Final v1.0**
