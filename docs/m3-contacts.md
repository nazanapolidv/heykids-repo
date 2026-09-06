# M3 — Contacts & Authorization

## Estado

**DISEÑO CONFIRMADO — implementación pendiente.**

Fecha de definición inicial: 06/09/2026.

Este documento constituye la fuente de verdad técnica del milestone **M3 — Contacts & Authorization** de HeyKids!.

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

Antes de existir una relación:

```json
{
  "alias": "tomi_82",
  "avatar": null
}
```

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

M4 deberá consultar esta autorización de forma transaccional al persistir/enviar mensajes.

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

Operaciones principales:

```python
get_or_create_contact_pair(...)
resolve_child_by_alias(...)
generate_discovery_token(...)
resolve_discovery_token(...)
create_contact_request_by_alias(...)
create_contact_request_by_token(...)
decide_contact_request(...)
cancel_contact_request(...)
revoke_contact_relationship(...)
block_contact(...)
resolve_contact_block(...)
can_communicate(...)
```

Regla:

```text
services.py → mutaciones
selectors.py → lectura
```

Las operaciones críticas usan `transaction.atomic()`.

---

# 17. Selectors

Selectors previstos:

```python
get_discoverable_child_by_alias(...)
get_child_from_discovery_token(...)

list_sent_contact_requests(...)
list_received_contact_requests(...)

list_pending_contact_approvals_for_guardian(...)
list_contact_activity_for_guardian(...)

list_contacts_for_child(...)
list_blocks_for_child(...)
```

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

```text
200 → consultas/transiciones
201 → creaciones
400 → payload/token inválido
401 → autenticación
403 → rol insuficiente conocido
404 → fail-closed/no disponible
409 → conflicto de dominio
429 → throttling
```

Conflictos típicos:

```text
CONTACT_REQUEST_ALREADY_PENDING
CONTACT_ALREADY_EXISTS
CONTACT_BLOCK_ALREADY_ACTIVE
CONTACT_RELATIONSHIP_NOT_ACTIVE
CONTACT_APPROVAL_ALREADY_DECIDED
CONTACT_REQUEST_NOT_PENDING
```

---

# 22. Privacidad API

Antes de relationship:

```text
alias
avatar
```

No exponer:

```text
UUID target
birth_date
family
guardians
email
devices
```

El raw QR token solo aparece al generarlo.

Nunca debe aparecer en:

```text
logs
auditoría
errores
listados
```

`token_hash` tampoco se expone.

---

# 23. Throttling

Endpoints sensibles:

```text
POST discovery/alias
POST discovery/qr
POST discovery/qr/resolve
POST requests/by-alias
POST requests/by-qr
```

Los límites exactos se fijarán durante implementación/security review.

---

# 24. Tests

Estructura:

```text
modules/contacts/tests/
├── test_models.py
├── test_selectors.py
├── test_serializers.py
├── test_services.py
├── test_api.py
└── test_concurrency.py
```

## Models

Cubrir:

```text
ContactPair canónico
partial unique de request
lifecycle approvals
1 relationship ACTIVE
blocks direccionales
token único ISSUED
raw token no persistido
```

## Selectors

Cubrir:

```text
alias exacto
sin partial search
CHILD/ADULT/inactive
block oculta discovery
aislamiento parental
```

## Services

Cubrir:

```text
pair
QR generate/resolve
request alias/QR
rollback QR
double approval
reject
cancel
PRIMARY change
relationship revoke
block reciprocal
unblock
can_communicate
```

## API

Cubrir:

```text
HTTP
auth
roles
privacy
fail-closed
no lifecycle manipulation
no UUID target en discovery
no datos familiares
reason no cruza familias
raw token no reaparece
```

---

# 25. Concurrencia

Casos obligatorios:

```text
CONC-001 A→B y B→A simultáneos
→ 1 Pair / 1 Request / 2 Approvals

CONC-002 doble A→B
→ 1 Request

CONC-003 approvals A y B simultáneas
→ 1 Relationship ACTIVE

CONC-004 doble approval mismo lado
→ 1 transición

CONC-005 lock contract para Messaging

CONC-006 doble block A→B
→ 1 ACTIVE

CONC-007 block recíproco simultáneo
→ 2 ACTIVE

CONC-008 doble revoke
→ 1 REVOKED

CONC-009 dos QR generate simultáneos
→ máximo 1 ISSUED

CONC-010 mismo QR usado simultáneamente
→ un único uso exitoso
```

---

# 26. Regresión y checks

Antes de cerrar M3:

```text
Accounts 191/191
Families 253/253
Contacts 100%
```

Además:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --plan
```

Los resultados deben ser consistentes con la migración oficial del milestone.

---

# 27. Smoke local

Flujo mínimo:

```text
ADULT A → Family A → CHILD A
ADULT B → Family B → CHILD B

CHILD A login
→ descubre B
→ request

PRIMARY A approve
PRIMARY B approve
→ Relationship ACTIVE

A lista B
B lista A

A block B
→ can_communicate=False

PRIMARY A resolve block
→ can_communicate=True
```

Smoke QR:

```text
CHILD B genera QR
→ CHILD A resuelve
→ crea Request
→ token USED
```

---

# 28. Smoke staging

Después del deploy:

```text
GET /health/ → 200
Contacts sin JWT → 401

CHILD login
→ request
→ doble approval
→ relationship
→ block
→ unblock
```

Reboot completo solo si M3 modifica infraestructura o arranque.

---

# 29. Definition of Done

```text
[ ] docs/m3-contacts.md consolidado
[ ] migración Contacts revisada
[ ] 6 modelos implementados
[ ] constraints PostgreSQL verificadas
[ ] services implementados
[ ] selectors implementados
[ ] API REST implementada
[ ] discovery exacto por alias
[ ] QR efímero one-time
[ ] doble aprobación PRIMARY
[ ] ContactRelationship
[ ] revocación
[ ] ContactBlock
[ ] unblock
[ ] can_communicate()
[ ] fail-closed
[ ] throttling
[ ] privacy serializers
[ ] tests Models
[ ] tests Selectors
[ ] tests Serializers
[ ] tests Services
[ ] tests API
[ ] tests Concurrency
[ ] Accounts 191/191
[ ] Families 253/253
[ ] Contacts 100%
[ ] manage.py check
[ ] migrations clean
[ ] smoke local
[ ] deploy staging
[ ] smoke staging
[ ] cierre documental
```

---

# 30. Blockers de cierre

M3 no se considera cerrado si:

```text
BLOCKER-01
Relationship puede crearse sin ambas approvals.

BLOCKER-02
A→B y B→A generan dos workflows pendientes.

BLOCKER-03
SECONDARY puede aprobar/rechazar.

BLOCKER-04
Guardian ajeno puede consultar otro CHILD.

BLOCKER-05
Discovery permite enumeración parcial.

BLOCKER-06
QR puede reutilizarse.

BLOCKER-07
QR vencido funciona.

BLOCKER-08
Block ACTIVE permite can_communicate=True.

BLOCKER-09
La familia contraria puede desbloquear.

BLOCKER-10
Relationship REVOKED puede reactivarse sin un nuevo workflow.
```

---

# 31. Frontera con M4

M3 entrega:

```python
can_communicate(child_a, child_b) -> bool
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

Regla futura:

> Ningún mensaje puede persistirse o entregarse si Contacts no autoriza la comunicación en ese instante.

---

# 32. Estructura prevista

```text
modules/
└── contacts/
    ├── migrations/
    ├── tests/
    │   ├── __init__.py
    │   ├── test_models.py
    │   ├── test_selectors.py
    │   ├── test_serializers.py
    │   ├── test_services.py
    │   ├── test_api.py
    │   └── test_concurrency.py
    ├── api/
    │   ├── __init__.py
    │   ├── serializers.py
    │   ├── urls.py
    │   ├── views.py
    │   └── exceptions.py
    ├── __init__.py
    ├── apps.py
    ├── exceptions.py
    ├── models.py
    ├── permissions.py
    ├── selectors.py
    └── services.py
```

---

# 33. Orden de implementación

```text
1. Models + migration
2. Constraints + model tests
3. Selectors
4. Services
5. Serializers
6. API
7. Concurrency
8. Regresión Accounts/Families
9. Smoke local
10. Deploy staging
11. Smoke staging
12. Cierre documental
```

---

# 34. Estado del diseño

```text
M3.1 Lifecycle                    CONFIRMADO
M3.2 Discovery / QR               CONFIRMADO
M3.3 Relationship / Blocking      CONFIRMADO
M3.4 Models / Constraints         CONFIRMADO
M3.5 Services / Selectors / ACL   CONFIRMADO
M3.6 API REST                     CONFIRMADO
M3.7 Tests / Definition of Done   CONFIRMADO
```

Con este documento, M3 queda preparado para iniciar implementación en una branch dedicada derivada de `main`.
