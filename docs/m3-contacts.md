# M3 — Contacts & Authorization

## Estado

**CERRADO — implementado, validado en staging e integrado a `main`.**

Fecha de definición inicial: 06/09/2026.
Fecha de validación operativa: 09/09/2026.
Fecha de cierre: 09/09/2026.

Este documento constituye la fuente de verdad técnica y operativa del milestone **M3 — Contacts & Authorization** de HeyKids!.

El candidato funcional validado y desplegado en staging fue `cf3ae9c` (`merge: integrar cambios recientes de main en M3 contacts`). La consolidación documental quedó registrada en `ea70860` y fue integrada a `main` mediante `f2ea85a` (`merge: integrar M3 contacts con main`).

M3 responde a la pregunta:

> **¿Estos dos menores están autorizados a comunicarse?**

La mensajería queda fuera de este milestone y será abordada posteriormente en **M4 — Messaging 1:1**.

---

# 1. Alcance

## Incluido

- Discovery CHILD por alias exacto.
- Discovery mediante QR/token efímero.
- `ContactRequest` CHILD ↔ CHILD.
- Dos aprobaciones parentales, una por cada lado.
- Decisión exclusivamente por PRIMARY en M3 Core.
- Cancelación de solicitud por requester.
- `ContactRelationship`.
- Revocación parental.
- `ContactBlock`.
- Desbloqueo por PRIMARY del lado blocker.
- `can_communicate()`.
- Privacidad, fail-closed, throttling y anti-enumeración.
- API REST.
- Tests de models, selectors, serializers, services, API y concurrencia.

## Fuera de M3

- Chat, `Conversation`, `Message` y WebSockets.
- Grupos y audios.
- Risk Engine y alertas.
- Push notifications.
- Moderación de contenido.
- Adulto autorizado ↔ CHILD.
- Sistema completo de avatares.
- Cambio de alias.

---

# 2. Principios de diseño

1. **Fail-closed:** ante cualquier duda, la comunicación no se habilita.
2. **Consentimiento bilateral:** se requieren decisiones válidas de ambos lados familiares.
3. **Autonomía infantil controlada:** el CHILD inicia, cancela y bloquea; no otorga autorización parental.
4. **PRIMARY como autoridad:** PRIMARY aprueba/rechaza, revoca y desbloquea en M3 Core.
5. **Privacidad mínima:** antes del contacto solo se expone identidad pública mínima.
6. **Trazabilidad:** sin hard delete desde API.
7. **Separación de dominio:** Contacts autoriza; Messaging comunica.

---

# 3. Workflow de ContactRequest

## 3.1 Estados

`ContactRequest`:

```text
PENDING
APPROVED
REJECTED
CANCELLED
```

Estados terminales:

```text
APPROVED
REJECTED
CANCELLED
```

`ContactApproval`:

```text
PENDING
APPROVED
REJECTED
```

Cada request posee exactamente dos approvals lógicas: una por cada CHILD.

## 3.2 Creación

Crear una request produce atómicamente:

```text
ContactPair
ContactRequest PENDING
ContactApproval lado A PENDING
ContactApproval lado B PENDING
```

La creación por el CHILD requester **no aprueba automáticamente su lado**.

## 3.3 Aprobación

Solo el PRIMARY actual del CHILD correspondiente puede decidir.

Si:

```text
A APPROVED
B PENDING
```

la request continúa `PENDING`.

Si:

```text
A APPROVED
B APPROVED
```

en la misma transacción:

```text
ContactRequest → APPROVED
ContactRelationship → ACTIVE
```

## 3.4 Rechazo

Si cualquiera de los lados decide `REJECTED`:

```text
ContactRequest → REJECTED
ContactRelationship → no se crea
```

La decisión previa del otro lado se conserva.

## 3.5 Cancelación

Solo el CHILD requester puede cancelar una request `PENDING`.

```text
PENDING → CANCELLED
```

## 3.6 Reintentos

Se permite crear una nueva request luego de `REJECTED` o `CANCELLED`.

No se permite si existe:

```text
ContactRelationship ACTIVE
```

o un `ContactBlock ACTIVE` para el par.

## 3.7 A→B y B→A

A→B y B→A representan el mismo par lógico. No puede existir más de una request `PENDING` para el mismo par.

## 3.8 Cambio de PRIMARY

Una decisión tomada válidamente por un PRIMARY conserva validez aunque luego cambie el PRIMARY.

Un tutor que dejó de ser PRIMARY no puede tomar decisiones nuevas.

---

# 4. Discovery e identidad

## 4.1 Mecanismos permitidos

Un CHILD autenticado puede descubrir otro CHILD únicamente mediante:

```text
1. alias exacto
2. QR/token
```

No se permite:

- directorio global;
- búsqueda parcial;
- autocomplete;
- nombre real;
- email;
- teléfono;
- edad;
- familia;
- ubicación.

## 4.2 Alias

El alias es visible pero no es una clave relacional.

La búsqueda es únicamente exact-match.

```text
buscar "tomi_82" → tomi_82
buscar "tomi"    → ningún listado parcial
```

Las relaciones siempre utilizan `User.id`.

## 4.3 Representación mínima

Antes de existir una relación, la API implementada expone únicamente:

```json
{
  "alias": "tomi_82"
}
```

El avatar queda fuera del contrato actual de M3.

No se expone:

```text
UUID interno
birth_date
edad exacta
email
family
guardianes
PRIMARY
dispositivos
actividad
ubicación
```

## 4.4 QR/token

El QR contiene un token opaco y criptográficamente aleatorio.

El backend almacena únicamente su hash.

Características:

```text
TTL: 10 minutos
one-time
máximo 1 token ISSUED por CHILD
```

Generar un token nuevo revoca el anterior.

Resolver un QR **no lo consume**. Se consume únicamente al crear exitosamente una `ContactRequest`.

## 4.5 Anti-enumeración

Discovery exige:

```text
CHILD autenticado
rate limiting
respuesta mínima
```

Ante usuario inexistente, inactivo, bloqueado o no elegible, la respuesta externa debe ser neutra.

---

# 5. ContactRelationship

`ContactRelationship` es simétrica:

```text
A ↔ B
```

Estados:

```text
ACTIVE
REVOKED
```

Solo puede nacer como consecuencia de una `ContactRequest APPROVED`.

Máximo una relationship `ACTIVE` por par.

## Revocación

El PRIMARY de cualquiera de los dos CHILD puede revocar.

```text
ACTIVE → REVOKED
```

`REVOKED` es terminal.

Una nueva relación requiere un nuevo workflow completo.

---

# 6. ContactBlock

El bloqueo se modela separado de la relationship.

Decisión direccional:

```text
blocker → blocked
```

Efecto comunicacional bilateral:

```text
A bloquea B
→ A no comunica con B
→ B no comunica con A
```

Se permiten bloqueos recíprocos independientes.

## Actor

El CHILD puede bloquear inmediatamente un contacto propio.

No requiere aprobación parental.

## Reason

Valores:

```text
NOT_SPECIFIED
UNCOMFORTABLE
INAPPROPRIATE_BEHAVIOR
DO_NOT_KNOW_PERSON
NO_LONGER_WANT_CONTACT
OTHER
```

No hay texto libre obligatorio en M3.

## Visibilidad

Si A bloquea B, el motivo puede verlo:

```text
A
PRIMARY de A
SECONDARY de A
```

La familia de B no recibe el motivo.

## Desbloqueo

Solo el PRIMARY actual del blocker puede resolver el bloqueo.

```text
ACTIVE → RESOLVED
```

Resolver un bloqueo no reactiva una relationship `REVOKED`.

Si una relationship se revoca mientras hay un block, el block permanece `ACTIVE`.

---

# 7. can_communicate()

Interfaz interna:

```python
can_communicate(
    *,
    child_a: User,
    child_b: User,
) -> bool
```

Devuelve `True` únicamente si:

```text
child_a != child_b
ambos son CHILD
ambos están activos
existe ContactPair
existe ContactRelationship ACTIVE
no existe ContactBlock ACTIVE A→B
no existe ContactBlock ACTIVE B→A
ambos tienen FamilyMembership ACTIVE
ambos pertenecen a Family ACTIVE
ambos tienen GuardianRelationship PRIMARY ACTIVE
```

Tabla:

| Relationship | Block A→B | Block B→A | Resultado |
|---|---:|---:|---|
| ACTIVE | No | No | ✅ |
| ACTIVE | Sí | No | ❌ |
| ACTIVE | No | Sí | ❌ |
| ACTIVE | Sí | Sí | ❌ |
| REVOKED | cualquiera | cualquiera | ❌ |
| inexistente | cualquiera | cualquiera | ❌ |

`can_communicate()` es deliberadamente de solo lectura y falla cerrado. Por sí sola, la función no constituye una garantía transaccional contra TOCTOU.

M4 deberá integrar la validación de autorización y la persistencia del mensaje dentro de una misma frontera transaccional. M3 deja preparado `modules.common.locking.authorization_transaction()` como compuerta transaccional basada en PostgreSQL advisory lock; el helper fue probado de forma aislada, pero todavía no está integrado a Messaging.

---

# 8. Modelo físico

M3 utiliza seis modelos:

```text
ContactPair
ContactRequest
ContactApproval
ContactRelationship
ContactBlock
ContactDiscoveryToken
```

Todos utilizan UUID como PK.

---

# 9. ContactPair

Entidad interna no expuesta por API.

Campos:

```text
id
child_a_id
child_b_id
created_at
```

Representación canónica:

```text
UUID menor → child_a
UUID mayor → child_b
```

Constraints:

```text
child_a != child_b
child_a < child_b
UNIQUE(child_a, child_b)
```

`ContactPair` es además el primer lock de concurrencia del módulo.

Orden general:

```text
1. ContactPair
2. ContactRequest / ContactRelationship
3. ContactApproval / ContactBlock
```

---

# 10. ContactRequest

Campos:

```text
id                  UUID PK
pair_id             FK → ContactPair
requester_id        FK → User
target_id           FK → User
discovery_method    ALIAS | QR
discovery_token_id  nullable
status              PENDING | APPROVED | REJECTED | CANCELLED
resolved_by_id      nullable FK → User
resolved_at         nullable
created_at
updated_at
```

Constraints:

```text
requester != target
UNIQUE(pair) WHERE status = PENDING
```

Lifecycle:

```text
PENDING
→ resolved_at = NULL
→ resolved_by = NULL
```

```text
terminal
→ resolved_at != NULL
→ resolved_by != NULL
```

Discovery:

```text
ALIAS → discovery_token = NULL
QR    → discovery_token != NULL
```

---

# 11. ContactApproval

Campos:

```text
id
contact_request_id  FK → ContactRequest
child_id            FK → User
decision            PENDING | APPROVED | REJECTED
decided_by_id       nullable FK → User
decided_at          nullable
created_at
updated_at
```

Constraint:

```text
UNIQUE(contact_request_id, child_id)
```

Lifecycle:

```text
PENDING → decided_by/decided_at NULL
terminal → decided_by/decided_at NOT NULL
```

La autoridad del guardian y pertenencia al lado correcto se validan en services.

---

# 12. ContactRelationship

Campos:

```text
id
pair_id             FK → ContactPair
source_request_id   OneToOne → ContactRequest
status              ACTIVE | REVOKED
revoked_by_id       nullable FK → User
revoked_at          nullable
created_at
updated_at
```

Constraints:

```text
source_request UNIQUE
UNIQUE(pair_id) WHERE status = ACTIVE
```

Lifecycle:

```text
ACTIVE  → revoked_by/revoked_at NULL
REVOKED → revoked_by/revoked_at NOT NULL
```

---

# 13. ContactBlock

Campos:

```text
id
pair_id                  FK → ContactPair
origin_relationship_id   FK → ContactRelationship
blocker_id               FK → User
blocked_id               FK → User
reason
status                   ACTIVE | RESOLVED
resolved_by_id           nullable FK → User
resolved_at              nullable
created_at
updated_at
```

Constraints:

```text
blocker != blocked
UNIQUE(blocker_id, blocked_id) WHERE status = ACTIVE
```

Lifecycle:

```text
ACTIVE   → resolved_by/resolved_at NULL
RESOLVED → resolved_by/resolved_at NOT NULL
```

---

# 14. ContactDiscoveryToken

Campos:

```text
id
child_id
token_hash        UNIQUE
status            ISSUED | USED | REVOKED
expires_at
used_by_id        nullable
used_at           nullable
revoked_at        nullable
created_at
```

Un token es usable solo si:

```text
status = ISSUED
AND now < expires_at
```

No existe estado `EXPIRED` en M3.

Constraint:

```text
UNIQUE(child_id) WHERE status = ISSUED
```

El raw token nunca se persiste.

---

# 15. Persistencia e integridad

No se exponen hard deletes.

Lifecycle:

```text
Request      → estado terminal
Relationship → REVOKED
Block        → RESOLVED
Token        → USED / REVOKED
```

Las referencias históricas relevantes a `User` deben protegerse contra borrado accidental.

Índices iniciales:

```text
ContactRequest:
(requester, status)
(target, status)
(pair, status)

ContactRelationship:
(pair, status)

ContactBlock:
(pair, status)
(blocker, status)

ContactDiscoveryToken:
token_hash UNIQUE
```

---

# 16. Services

Operaciones públicas principales implementadas en `modules.contacts.services`:

```python
get_or_create_contact_pair(...)
generate_discovery_token(...)
resolve_discovery_token(...)

discover_contact_by_alias(...)
discover_contact_by_token(...)

create_contact_request_by_alias(...)
create_contact_request_by_token(...)
decide_contact_request(...)
cancel_contact_request(...)

revoke_contact_relationship(...)
block_contact(...)
resolve_contact_block(...)

can_communicate(...)
```

Regla de separación:

```text
services.py  → reglas de dominio y mutaciones
selectors.py → lectura y aislamiento de scope
api/         → validación HTTP, permisos, serialización y traducción de errores
```

Las mutaciones críticas usan `transaction.atomic()` y locks pesimistas con un orden estable sobre `ContactPair`, requests, approvals, relationships y blocks según corresponda.

La creación de requests vuelve a validar dentro de la transacción las condiciones sensibles de elegibilidad, relationship, block y token QR. La decisión parental bloquea y relee approvals antes de resolver el workflow. El QR se consume únicamente después de crear exitosamente la request.

En `modules.common.locking` existe además:

```python
authorization_transaction()
```

Este helper usa `pg_advisory_xact_lock` dentro de una transacción durable de PostgreSQL. Su contrato fue validado con 4 tests y queda reservado para la integración transaccional de autorización + persistencia de mensajes en M4.

---

# 17. Selectors

Selectors principales implementados:

```python
get_discoverable_child_by_alias(...)
get_child_from_discovery_token(...)

list_sent_contact_requests(...)
list_received_contact_requests(...)

list_pending_contact_approvals_for_guardian(...)
get_contact_approval_for_guardian(...)

list_contacts_for_child(...)
list_blocks_for_child(...)

get_child_for_guardian_supervision(...)
list_contact_requests_for_guardian(...)
list_contact_relationships_for_guardian(...)
list_contact_blocks_for_guardian(...)
```

Los selectors complementan las reglas de `families` y aplican el scope específico de Contacts.

Criterios relevantes:

```text
- discovery solo exact-match;
- CHILD inactivo o sin supervisión válida no es elegible;
- Family debe estar ACTIVE para acciones que habilitan autorización;
- PRIMARY decide;
- SECONDARY conserva lectura de supervisión cuando corresponde;
- historial parental puede permanecer visible aunque el CHILD quede inactivo;
- blocks recibidos desde la otra familia no exponen reason;
- consultas fuera de scope fallan cerrado.
```

La separación de los tres historiales parentales evita mezclar políticas de visibilidad entre requests, relationships y blocks.

---

# 18. Matriz de permisos

| Operación | CHILD | PRIMARY | SECONDARY |
|---|:---:|:---:|:---:|
| Buscar alias | ✅ | ❌ | ❌ |
| Generar QR | ✅ propio | ❌ | ❌ |
| Resolver QR | ✅ | ❌ | ❌ |
| Crear request | ✅ | ❌ | ❌ |
| Ver requests | ✅ propias | ✅ supervisado | ✅ supervisado |
| Cancelar | ✅ requester | ❌ | ❌ |
| Aprobar | ❌ | ✅ | ❌ |
| Rechazar | ❌ | ✅ | ❌ |
| Ver contactos | ✅ propios | ✅ supervisado | ✅ supervisado |
| Revocar | ❌ | ✅ | ❌ |
| Bloquear | ✅ | ❌ | ❌ |
| Ver motivo | ✅ blocker | ✅ blocker-side | ✅ blocker-side |
| Desbloquear | ❌ | ✅ blocker-side | ❌ |
| `can_communicate` | interno | interno | interno |

---

# 19. Fail-closed

Recurso fuera del scope:

```text
→ 404
```

Rol conocido pero insuficiente:

```text
→ 403
```

Ejemplo:

```text
SECONDARY intenta aprobar → 403
guardian ajeno consulta approval → 404
```

---

# 20. API REST

Base:

```text
/api/v1/contacts/
```

## Discovery

```http
POST /api/v1/contacts/discovery/alias/
POST /api/v1/contacts/discovery/qr/
POST /api/v1/contacts/discovery/qr/resolve/
```

## CHILD Requests

```http
POST /api/v1/contacts/requests/by-alias/
POST /api/v1/contacts/requests/by-qr/

GET  /api/v1/contacts/requests/sent/
GET  /api/v1/contacts/requests/received/

POST /api/v1/contacts/requests/{request_id}/cancel/
```

## Parental Approval

```http
GET  /api/v1/contacts/approvals/pending/

POST /api/v1/contacts/approvals/{approval_id}/approve/
POST /api/v1/contacts/approvals/{approval_id}/reject/
```

## Contacts / Blocking

```http
GET  /api/v1/contacts/

POST /api/v1/contacts/relationships/{relationship_id}/block/
```

## Supervisión

```http
GET /api/v1/contacts/children/{child_id}/requests/
GET /api/v1/contacts/children/{child_id}/relationships/
GET /api/v1/contacts/children/{child_id}/blocks/
```

## Management

```http
POST /api/v1/contacts/blocks/{block_id}/resolve/
POST /api/v1/contacts/relationships/{relationship_id}/revoke/
```

Total:

```text
18 operaciones
18 paths
```

---

# 21. Contrato HTTP

Códigos utilizados por la API:

```text
200 → consultas y transiciones exitosas
201 → creaciones
400 → payload, token, decisión o reason inválido
401 → autenticación ausente/inválida
403 → actor visible pero con rol insuficiente
404 → fail-closed / recurso fuera de scope o no disponible
409 → conflicto de dominio
429 → throttling
503 → infraestructura de rate limiting no disponible / generación de token no disponible
```

Los errores externos no serializan excepciones internas ni información sensible. Para token, decision/reason inválido y condiciones de discovery sensibles se utilizan mensajes neutros.

Conflictos típicos de dominio:

```text
request PENDING ya existente
relationship ACTIVE ya existente
block ACTIVE ya existente
relationship no ACTIVE
approval ya decidida
request no PENDING
```

Todas las respuestas de Contacts llevan:

```http
Cache-Control: no-store, no-cache, max-age=0
Pragma: no-cache
```

Esto incluye respuestas exitosas y errores generados dentro de las views de Contacts.

---

# 22. Privacidad API

Antes de una relationship, discovery devuelve únicamente:

```json
{
  "alias": "tomi_82"
}
```

No se expone:

```text
UUID target
birth_date
edad
family
guardians
email
devices
ubicación
actividad
```

El raw QR token solo aparece en la respuesta de generación. Nunca debe reaparecer en listados, errores, auditoría o logs de aplicación. `token_hash` tampoco se expone.

La API aplica anti-enumeración adicional:

```text
alias inexistente/inactivo/no elegible/bloqueado → respuesta externa neutra
token inválido/vencido/no disponible             → respuesta externa neutra
scope parental ajeno                             → 404
```

En listados de contactos, una relationship puede seguir `ACTIVE` aunque exista un block, pero la respuesta únicamente informa `communication_enabled=false`; no revela al otro lado quién bloqueó ni el motivo.

En supervisión parental de blocks, solo se listan los blocks iniciados por el CHILD supervisado. Por lo tanto, el `reason` no cruza a la familia del CHILD bloqueado.

---

# 23. Throttling

M3 implementa rate limiting propio sobre Redis y falla cerrado si Redis no está disponible.

Configuración:

```text
Redis URL por defecto: redis://redis:6379/1
namespace: heykids:contacts:rl:v1
reloj: Redis TIME
identidades de claves: HMAC-SHA256 con SECRET_KEY
```

No se almacenan UUID ni IP en texto plano dentro de las claves de rate limiting.

Políticas implementadas por minuto:

| Scope | Usuario | Origen |
|---|---:|---:|
| `discovery_alias` | 6 | 30 |
| `discovery_qr` (resolve) | 10 | 40 |
| `discovery_issue` | 3 | 12 |
| `request_alias` | 4 | 20 |
| `request_qr` | 4 | 20 |
| `decision` | 12 | 60 |
| `mutation` | 20 | 60 |
| `read` | 60 | 240 |
| **global** | **120** | **300** |

La implementación usa una operación Lua atómica para verificar y consumir simultáneamente las cuotas de operación/usuario, operación/origen, global/usuario y global/origen. Una denegación no produce consumo parcial.

La IP de origen actual se toma de `REMOTE_ADDR`. En esta etapa staging se publica directamente sobre Tailscale y no se confía en `X-Forwarded-For`. Si posteriormente se incorpora reverse proxy, deberá definirse explícitamente el conjunto de proxies confiables antes de aceptar cabeceras reenviadas.

Cobertura específica:

```text
6 tests unitarios de throttling
4 tests con Redis real
- agotamiento de cuota
- reposición
- concurrencia
- no consumo parcial
- fail-closed por indisponibilidad
```

No se utiliza Django cache como fallback para esta protección.

---

# 24. Tests

Estructura real al cierre de M3:

```text
modules/contacts/tests/
├── __init__.py
├── test_api_approvals.py
├── test_api_contacts.py
├── test_api_discovery.py
├── test_api_discovery_lookup.py
├── test_api_foundation.py
├── test_api_management.py
├── test_api_request_creation.py
├── test_api_request_history.py
├── test_api_serializers.py
├── test_api_supervision.py
├── test_api_throttling.py
├── test_api_throttling_redis.py
├── test_concurrency.py
├── test_models.py
├── test_selectors.py
└── test_services.py
```

Resultado final del módulo:

```text
Contacts: 404/404 tests OK
```

La cobertura incluye:

```text
Models
- canonicalización de ContactPair;
- constraints parciales y de lifecycle;
- relationship ACTIVE única;
- block direccional;
- token ISSUED único y raw token no persistido.

Selectors
- alias exacto;
- aislamiento CHILD/guardian;
- Family/guardian scope;
- history visibility;
- privacidad de blocks.

Services
- pair;
- QR generate/resolve/consume;
- request por alias/QR;
- rollback y conflictos;
- doble approval / reject / cancel;
- cambio de PRIMARY;
- revoke;
- block/resolve;
- can_communicate.

API
- autenticación y roles;
- payloads estrictos;
- paginación;
- privacidad;
- fail-closed;
- no lifecycle arbitrario;
- supervisión parental;
- throttling;
- headers no-cache.
```

Además, `modules.common.tests.test_locking` valida el helper transaccional compartido con 4/4 tests.

---

# 25. Concurrencia

Resultado final:

```text
17/17 tests de concurrencia de Contacts → OK
4/4 tests del contrato authorization_transaction() → OK
```

Matriz principal:

```text
CONC-001 A→B y B→A simultáneos
→ 1 Pair / 1 Request PENDING / 2 Approvals

CONC-002 doble A→B simultáneo
→ 1 Request PENDING

CONC-003 approvals A y B simultáneas
→ 1 Relationship ACTIVE

CONC-004 doble approval del mismo lado
→ una sola transición; la segunda operación entra en conflicto

CONC-005 contrato transaccional para Messaging
→ helper común probado de forma aislada; integración efectiva queda para M4

CONC-006 doble block A→B
→ 1 block ACTIVE

CONC-007 block recíproco simultáneo
→ 2 blocks ACTIVE independientes

CONC-008 doble revoke
→ una sola transición a REVOKED

CONC-009 dos generaciones QR simultáneas
→ máximo 1 token ISSUED

CONC-010 mismo QR consumido simultáneamente
→ un único uso exitoso
```

Casos de carrera adicionales cubiertos:

```text
approve vs reject
cancel vs primera approval
cancel vs approval final
cancel vs reject
block vs revoke
doble resolución del mismo block
resolve block vs creación de un nuevo block
```

La estrategia usa constraints de PostgreSQL, `select_for_update()` y orden estable de locks. El objetivo es que el resultado concurrente sea determinista y que nunca se creen dos autorizaciones activas incompatibles.

---

# 26. Regresión y checks

Validación final del candidato integrado `cf3ae9c`:

```text
Contacts                    404/404 OK
Backend completo            852/852 OK
Django system check         0 issues
makemigrations --check      No changes detected
git diff --check            limpio
working tree                limpio
```

Cobertura histórica ya cerrada y contenida en la regresión:

```text
Accounts M1                 191/191
Families M2                 253/253
```

El total de backend al cierre es la fuente de verdad de la regresión integrada:

```text
Ran 852 tests
OK
```

Validación del cliente Web después de integrar `origin/main`:

```text
npm ci                      OK, 0 vulnerabilidades reportadas
oxlint                      0 errores / 1 warning conocido
tsc -b + vite build         OK
```

Warning conocido:

```text
react(only-export-components)
src/features/auth/context/AuthContext.tsx
```

Validación Mobile:

```text
npm ci                      OK
npm run lint                OK
npx tsc --noEmit            OK
npx expo-doctor             18/18 checks passed
```

`npm ci` reportó 28 vulnerabilidades transitivas/de dependencias de Mobile (17 moderate, 11 high). No se ejecutó `npm audit fix --force` porque implicaría cambios potencialmente incompatibles; queda registrada como deuda técnica independiente del cierre funcional de M3.

---

# 27. Smoke local

El smoke local se ejecutó contra el backend real levantado con Docker Compose, PostgreSQL y Redis.

Health inicial:

```text
GET /health/ → 200
django       → ok
postgres     → ok
redis        → ok
```

Protección de Contacts:

```text
GET /api/v1/contacts/ sin JWT → 401
Cache-Control                 → no-store, no-cache, max-age=0
Pragma                        → no-cache
```

Se crearon dos familias de prueba mediante services reales:

```text
PRIMARY A → Family A → CHILD A
PRIMARY B → Family B → CHILD B
```

Se utilizaron logins Mobile HTTP reales para los cuatro actores; no se inyectaron JWT desde tests.

Flujo alias validado:

```text
CHILD A login
→ discovery exacto de CHILD B
→ response mínima: alias
→ ContactRequest PENDING

A ve request como SENT
B ve request como RECEIVED

PRIMARY A approve
→ request continúa PENDING
→ contacts count = 0

PRIMARY B approve
→ request APPROVED
→ Relationship ACTIVE
→ ambos CHILD listan la misma relationship
→ communication_enabled = true
```

Flujo block validado:

```text
CHILD A bloquea B
→ ContactBlock ACTIVE
→ Relationship continúa ACTIVE
→ communication_enabled = false en ambos lados

PRIMARY A ve reason
PRIMARY B no recibe el block/reason del lado contrario
PRIMARY B intenta resolver → 404
PRIMARY A resuelve → RESOLVED
→ communication_enabled = true
```

Revocación:

```text
PRIMARY A revoca relationship
→ REVOKED
→ deja de aparecer en contactos activos de A y B
→ permanece visible en historial parental
```

Smoke QR:

```text
CHILD B genera QR → 201
→ raw_token + expires_at
CHILD A resuelve → 200
→ resolver no consume
CHILD A crea request por QR → 201 / PENDING
reutilización del mismo token → 400 neutral
```

Verificación directa de persistencia:

```text
DISCOVERY_METHOD = QR
TOKEN_STATUS      = USED
TOKEN_USED_BY     = requester
TOKEN_USED_AT_SET = True
QR PERSISTENCE CHECK = OK
```

Con este flujo se validó localmente el contrato funcional completo de M3 sin incluir Messaging.

---

# 28. Smoke staging

El deploy de M3 se realizó sobre la VPS de staging accesible únicamente por Tailscale.

## 28.1 Punto de retorno pre-deploy

Antes de aplicar migraciones se generó:

```text
/opt/heykids/staging/backups/pre-m3-contacts-20260909-221445.dump
```

Validaciones:

```text
formato                    PostgreSQL custom database dump
tamaño observado           64K
pg_restore --list          158 líneas
base                       heykids_staging
PostgreSQL                 18.6
commit pre-M3              4387c0a5673a432fad06d5e5c581a3f55877b998
branch pre-M3              main
```

SHA-256:

```text
713bcda110fbc428070eaf6ea9814e855da81094136f019200c975cd217274eb
```

## 28.2 Candidato desplegado

Durante el preflight se detectó que `origin/main` había avanzado con cambios Web/Mobile de Naza. Esos cambios fueron integrados en `feat/m3-contacts`, se repitió la regresión local y se desplegó el candidato:

```text
cf3ae9c2919b6acc3d3ac92ccb6dd5cc4ffc35c1
merge: integrar cambios recientes de main en M3 contacts
```

La VPS quedó en detached HEAD sobre ese commit durante la validación, evitando mover una branch local de staging.

Build:

```text
heykids-staging-backend:latest → OK
manage.py check               → 0 issues
makemigrations --check        → No changes detected
```

`migrate --plan` mostró únicamente las tres migraciones esperadas de Contacts.

## 28.3 Migraciones

Aplicadas y verificadas:

```text
[X] contacts.0001_initial
[X] contacts.0002_contactdiscoverytoken_contactrequest_contactapproval_and_more
[X] contacts.0003_contactrelationship_contactblock_and_more
```

El backend fue recreado con la nueva imagen sin recrear PostgreSQL ni Redis.

## 28.4 Smoke remoto

El smoke se ejecutó desde la PC de Nico a través de Tailscale:

```text
PC Nico
→ Tailscale
→ VPS :8000
→ Uvicorn
→ Django
→ PostgreSQL / Redis
```

Se validó:

```text
health → 200
login CHILD/ADULT
discovery por alias
request PENDING
doble approval
primera approval no habilita relationship
segunda approval crea Relationship ACTIVE
communication_enabled = true
```

La relationship de evidencia previa al reboot fue:

```text
a959f005-5a4f-4530-9853-b545a095aa32
```

y se verificó directamente en PostgreSQL:

```text
STATUS = ACTIVE
PRE-REBOOT PERSISTENCE CHECK = OK
```

## 28.5 Reboot y persistencia

Se ejecutó un reboot completo de la VPS.

`heykids-staging.service`:

```text
ExecStartPre → esperó y validó la IPv4 de Tailscale
postgres     → healthy
redis        → healthy
backend      → recreado y healthy
service      → active (exited), SUCCESS
```

Después del reboot:

```text
GET /health/              → 200
django                     → ok
postgres                   → ok
redis                      → ok
HEAD                       → cf3ae9c...
migraciones Contacts       → 3/3 aplicadas
misma Relationship         → ACTIVE
POST-REBOOT DATABASE CHECK → OK
```

Finalmente, desde la PC de Nico se obtuvo un JWT nuevo y se consultó Contacts nuevamente:

```text
HTTP contacts         = 200
count                 = 1
id                    = a959f005-5a4f-4530-9853-b545a095aa32
status                = ACTIVE
communication_enabled = true

REMOTE POST-REBOOT M3 CHECK = OK
```

Con esto queda cerrada la validación operativa de M3 en staging.

---

# 29. Definition of Done

Estado al consolidar este documento:

```text
[x] migración Contacts revisada
[x] 6 modelos implementados
[x] constraints PostgreSQL verificadas
[x] services implementados
[x] selectors implementados
[x] API REST implementada — 18 operaciones / 18 paths
[x] discovery exacto por alias
[x] QR efímero one-time
[x] doble aprobación PRIMARY
[x] ContactRelationship
[x] revocación
[x] ContactBlock
[x] unblock
[x] can_communicate()
[x] fail-closed
[x] throttling Redis
[x] privacy serializers
[x] tests Models
[x] tests Selectors
[x] tests Serializers
[x] tests Services
[x] tests API
[x] tests Concurrency — 17/17
[x] authorization_transaction() — 4/4
[x] Contacts — 404/404
[x] Backend — 852/852
[x] manage.py check
[x] migrations clean
[x] Web lint/build
[x] Mobile lint/tsc
[x] Expo Doctor 18/18
[x] smoke local
[x] backup pre-M3 validado
[x] deploy staging
[x] smoke staging
[x] reboot staging
[x] persistencia post-reboot
[x] smoke remoto post-reboot
[x] docs/m3-contacts.md consolidado en contenido
[ ] commit documental de cierre
[ ] merge final feat/m3-contacts → main
[ ] limpieza controlada del fixture de smoke
```

Los tres ítems pendientes son de cierre Git/higiene operativa y no representan un defecto funcional del módulo Contacts.

---

# 30. Blockers de cierre

Los blockers definidos durante el diseño fueron ejercitados por tests y/o smoke y quedan resueltos:

| Blocker | Condición de fallo | Estado |
|---|---|:---:|
| BLOCKER-01 | Relationship puede crearse sin ambas approvals | ✅ RESUELTO |
| BLOCKER-02 | A→B y B→A generan dos workflows pendientes | ✅ RESUELTO |
| BLOCKER-03 | SECONDARY puede aprobar/rechazar | ✅ RESUELTO |
| BLOCKER-04 | Guardian ajeno puede consultar otro CHILD | ✅ RESUELTO |
| BLOCKER-05 | Discovery permite enumeración parcial | ✅ RESUELTO |
| BLOCKER-06 | QR puede reutilizarse | ✅ RESUELTO |
| BLOCKER-07 | QR vencido funciona | ✅ RESUELTO |
| BLOCKER-08 | Block ACTIVE permite `can_communicate=True` | ✅ RESUELTO |
| BLOCKER-09 | La familia contraria puede desbloquear | ✅ RESUELTO |
| BLOCKER-10 | Relationship REVOKED puede reactivarse sin nuevo workflow | ✅ RESUELTO |

No quedan blockers funcionales abiertos para M3.

---

# 31. Frontera con M4

M3 entrega la decisión de autorización:

```python
can_communicate(child_a, child_b) -> bool
```

y deja preparado el helper común:

```python
authorization_transaction()
```

M4 construirá:

```text
Conversation
Message
WebSocket
historial
persistencia
entrega
```

Regla obligatoria para M4:

> Ningún mensaje puede persistirse o entregarse si Contacts no autoriza la comunicación en ese instante.

`can_communicate()` no debe consultarse y luego persistir el mensaje en una transacción independiente, porque existiría una ventana TOCTOU.

M4 deberá integrar:

```text
authorization_transaction
→ releer/validar autorización
→ persistir Message
→ commit
```

dentro de una misma frontera transaccional o reemplazar este mecanismo por otro contrato equivalente explícitamente probado.

El advisory lock global preparado en M3 es una compuerta inicial segura, no necesariamente la granularidad final de producción. Cualquier optimización posterior deberá preservar el contrato de exclusión entre cambios de autorización y persistencia de mensajes.

---

# 32. Estructura implementada

Estructura implementada:

```text
modules/
├── common/
│   ├── locking.py
│   └── tests/
│       └── test_locking.py
│
└── contacts/
    ├── migrations/
    │   ├── 0001_initial.py
    │   ├── 0002_contactdiscoverytoken_contactrequest_contactapproval_and_more.py
    │   └── 0003_contactrelationship_contactblock_and_more.py
    │
    ├── tests/
    │   ├── __init__.py
    │   ├── test_api_approvals.py
    │   ├── test_api_contacts.py
    │   ├── test_api_discovery.py
    │   ├── test_api_discovery_lookup.py
    │   ├── test_api_foundation.py
    │   ├── test_api_management.py
    │   ├── test_api_request_creation.py
    │   ├── test_api_request_history.py
    │   ├── test_api_serializers.py
    │   ├── test_api_supervision.py
    │   ├── test_api_throttling.py
    │   ├── test_api_throttling_redis.py
    │   ├── test_concurrency.py
    │   ├── test_models.py
    │   ├── test_selectors.py
    │   └── test_services.py
    │
    ├── api/
    │   ├── __init__.py
    │   ├── exceptions.py
    │   ├── serializers.py
    │   ├── throttling.py
    │   ├── urls.py
    │   └── views.py
    │
    ├── __init__.py
    ├── apps.py
    ├── exceptions.py
    ├── models.py
    ├── permissions.py
    ├── selectors.py
    └── services.py
```

La estructura final separa dominio, queries, HTTP y mecanismos compartidos de locking.

---

# 33. Secuencia de implementación

Secuencia efectivamente ejecutada:

```text
1. Models + migraciones
2. Constraints + model tests
3. Selectors
4. Services base
5. Discovery / QR / request workflows
6. Decisions / cancel / revoke / block / resolve
7. can_communicate()
8. Helper transaccional compartido
9. API foundation + throttling Redis
10. Discovery API
11. Requests API
12. Approvals API
13. Contacts / block API
14. Supervisión parental
15. Gestión parental
16. Revisión y ampliación de concurrencia
17. Regresión local completa
18. Smoke HTTP local
19. Integración del main actualizado
20. Regresión Backend/Web/Mobile
21. Backup pre-deploy
22. Build + migrate plan en staging
23. Migraciones + recreate backend
24. Smoke remoto por Tailscale
25. Reboot completo
26. Persistencia y smoke remoto post-reboot
27. Consolidación documental
28. Commit documental y merge a main
```

Los pasos 1–28 fueron completados. La implementación, validación, consolidación documental y merge a `main` quedaron finalizados.

---

# 34. Estado final

Estado del milestone:

```text
M3.1 Lifecycle                    IMPLEMENTADO / VALIDADO
M3.2 Discovery / QR               IMPLEMENTADO / VALIDADO
M3.3 Relationship / Blocking      IMPLEMENTADO / VALIDADO
M3.4 Models / Constraints         IMPLEMENTADO / VALIDADO
M3.5 Services / Selectors / ACL   IMPLEMENTADO / VALIDADO
M3.6 API REST                     IMPLEMENTADO / VALIDADO
M3.7 Throttling / Privacy         IMPLEMENTADO / VALIDADO
M3.8 Tests / Concurrencia         IMPLEMENTADO / VALIDADO
M3.9 Smoke local                  VALIDADO
M3.10 Staging / Migraciones       VALIDADO
M3.11 Reboot / Persistencia       VALIDADO
M3.12 Documentación               CONSOLIDADA EN ESTE DOCUMENTO
M3.13 Merge final a main          COMPLETADO
```

Candidato funcional validado:

```text
cf3ae9c2919b6acc3d3ac92ccb6dd5cc4ffc35c1
```

Resultado:

> **M3 — Contacts & Authorization está CERRADO: implementado, validado, documentado e integrado a `main`.**

El cierre administrativo del milestone fue completado. La documentación quedó consolidada, M3 fue integrado a `main` y los fixtures de smoke fueron retirados de forma controlada tanto en local como en staging.

La frontera técnica siguiente es **M4 — Messaging 1:1**, que deberá consumir la autorización de Contacts de forma transaccional antes de persistir o entregar mensajes.
