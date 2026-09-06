# M2 — Families
## Documento de decisiones de diseño

**Proyecto:** HeyKids!
**Milestone:** M2 — Families
**Estado:** DISEÑO FUNCIONAL Y TÉCNICO CERRADO — implementación no iniciada
**Fecha:** 2026-09-01
**Base:** M1 — Backend Foundation & Accounts cerrado

**Carácter:** Documento canónico de diseño de M2. Cualquier cambio posterior debe discutirse y documentarse antes de consolidarse en código.

---

# 1. Objetivo del documento

Este documento consolida las decisiones de diseño tomadas para el módulo `families` antes de comenzar su implementación.

La intención es que funcione como contrato interno del equipo durante M2, evitando que el backend, Web o Mobile definan por separado reglas de negocio sobre familias, tutores y menores.

Las decisiones se separan en:

- **Base funcional heredada:** requisitos respaldados por el Manifiesto del Proyecto de Tesis.
- **Decisiones M2 confirmadas:** decisiones de diseño acordadas para la implementación actual.
- **Pendientes:** aspectos que todavía deben definirse antes de considerarlos contrato definitivo.

---

# 2. Base funcional heredada

El Manifiesto del Proyecto de Tesis establece los siguientes conceptos funcionales:

## Tutor principal

- crea la cuenta del hijo;
- puede agregar otros tutores;
- posee control sobre las cuentas asociadas.

## Tutor secundario

- es agregado por el tutor principal;
- posee capacidad de supervisión y gestión.

## Hijo

- es el usuario principal de la comunicación;
- se encuentra restringido a contactos autorizados;
- no controla la estructura administrativa del sistema.

## Relaciones

- un tutor puede tener múltiples hijos;
- un hijo puede tener múltiples tutores;
- existe un tutor principal por menor;
- un adulto autorizado es un concepto distinto de un tutor;
- el adulto autorizado puede estar asociado a un niño concreto para comunicarse con él, sin recibir por ello permisos de tutela.

Estas reglas constituyen el punto de partida funcional de M2.

---

# 3. Alcance de M2 — Families

El módulo `families` será responsable de modelar y gestionar:

```text
Family
FamilyMembership
GuardianRelationship
creación de menores dentro de una Family
pertenencia familiar
roles de tutela
reglas de aislamiento entre Families
```

No será responsable de:

```text
autenticación
credenciales
hash de PIN
mensajería
contactos
adultos autorizados como contactos
moderación
supervisión
dispositivos
alertas
```

Esos conceptos pertenecen a otros módulos del Modular Monolith.

---

# 4. Definición de `Family`

## 4.1 Concepto

Una `Family` representa una **unidad lógica de administración, supervisión y seguridad** dentro de HeyKids!.

Agrupa a los menores y a los adultos responsables que forman parte de un mismo espacio de gestión.

Una `Family`:

- no representa necesariamente una familia biológica;
- no representa un domicilio físico;
- no representa por sí sola permisos de tutela;
- funciona como frontera de aislamiento y autorización entre conjuntos familiares.

Ejemplo:

```text
Family A
├── Laura   ADULT
├── Martín  ADULT
├── Tomás   CHILD
└── Sofía   CHILD
```

Un adulto perteneciente a `Family A` no debe poder acceder a información privada de `Family B` únicamente por conocer sus identificadores.

Por lo tanto, `Family` actúa como **security boundary**.

---

# 5. Modelo confirmado de `Family`

```text
Family
────────────────────────
id
name
status
created_by
created_at
updated_at
```

## `id`

- UUID.

## `name`

- nombre administrativo o de presentación;
- editable;
- no se utiliza como identificador de seguridad.

Ejemplos:

```text
Familia Pérez
Familia de Tomás
Mi familia
```

## `status`

Ahora que el ciclo de vida de `Family` está definido, se incorporan:

```text
ACTIVE
ARCHIVED
```

`ACTIVE` representa una unidad familiar operativa.

`ARCHIVED` representa una Family cerrada que se conserva por trazabilidad y no admite nuevas operaciones de dominio.

No se utiliza borrado físico como operación normal.

## `created_by`

Referencia al usuario `ADULT` que creó la Family.

Su objetivo principal es:

- trazabilidad;
- auditoría;
- conocer el origen de la unidad familiar.

`created_by` **no convierte automáticamente al usuario en tutor principal de todos los menores futuros**.

## Timestamps

```text
created_at
updated_at
```

---

# 6. Datos que NO pertenecen a `Family`

No se incorporarán directamente:

```text
primary_tutor_id
secondary_tutor_id
child_ids
supervision_level
contacts
devices
alerts
```

Los roles de tutela pertenecen a `GuardianRelationship`.

---

# 7. Cardinalidad de Family

## Menores

Para el MVP:

```text
1 CHILD → máximo 1 Family ACTIVE
```

Un menor no podrá pertenecer simultáneamente a múltiples Families.

Esto evita:

- conflictos de supervisión;
- políticas contradictorias;
- ambigüedad sobre tutores;
- cruces accidentales de información privada.

La `Family` no representa un domicilio, por lo que tutores que vivan separados pueden continuar formando parte de la misma unidad lógica.

## Adultos

```text
1 ADULT → 0..N Families
```

Un adulto puede formar parte de múltiples unidades familiares.

---

# 8. Adultos autorizados

Un `Adulto autorizado` no debe confundirse con un tutor.

Por lo tanto, no se incorporará automáticamente al modelo de `FamilyMembership`.

Conceptualmente:

```text
Tutor
→ Families

Adulto autorizado para comunicarse con un menor
→ Contacts / Relationships
```

La relación con adultos autorizados se diseñará en otro módulo.

---

# 9. `FamilyMembership`

## 9.1 Concepto

`FamilyMembership` representa la **pertenencia de un usuario a una Family**.

Responde:

> ¿Este usuario pertenece a esta unidad familiar?

No responde:

> ¿Qué autoridad tiene este adulto sobre este menor?

Esa responsabilidad pertenece a `GuardianRelationship`.

---

# 10. Modelo de `FamilyMembership`

```text
FamilyMembership
────────────────────────
id
family
user
status
created_at
updated_at
```

## `id`

- UUID.

## `family`

- FK obligatoria a `Family`.

## `user`

- FK obligatoria a `accounts.User`.

No se duplican datos que ya pertenecen a `accounts`, por ejemplo:

```text
email
alias
birth_date
user_type
```

## `status`

Estados definidos:

```text
ACTIVE
REMOVED
```

Se prefiere conservar historial mediante cambio de estado en lugar de eliminar físicamente registros.

---

# 11. `membership_type` no se almacena

No se guardará:

```text
membership_type = ADULT | CHILD
```

porque esa información ya existe en:

```text
User.user_type
```

Duplicarla permitiría estados inconsistentes.

Ejemplo inválido que se evita:

```text
User.user_type = CHILD
FamilyMembership.membership_type = ADULT
```

---

# 12. `joined_at` no se incorpora por ahora

Mientras no existan memberships pendientes o invitaciones representadas mediante el mismo modelo:

```text
created_at
```

es suficiente para representar el momento de creación del membership.

Si en el futuro se separan:

```text
created
accepted
joined
```

se revisará esta decisión.

---

# 13. Reglas de negocio de `FamilyMembership`

## FM-01 — No duplicación

Un usuario no puede poseer memberships duplicados dentro de la misma Family.

Conceptualmente:

```text
UNIQUE(family, user)
```

Si una relación previamente removida debiera reactivarse, se evaluará reactivar el registro existente en lugar de crear duplicados históricos.

## FM-02 — Un CHILD tiene una sola Family activa

```text
CHILD
└── máximo 1 FamilyMembership ACTIVE
```

## FM-03 — Un ADULT puede pertenecer a múltiples Families

No se define un máximo en el MVP.

## FM-04 — Membership no implica tutela

La pertenencia de un adulto a una Family no le otorga automáticamente autoridad sobre todos los menores de esa Family.

La tutela requiere un `GuardianRelationship`.

## FM-05 — Guardian y child deben compartir Family

Para existir una tutela activa, ambos usuarios deben poseer:

```text
FamilyMembership ACTIVE
```

en la misma `Family`.

## FM-06 — Eliminación de un CHILD de la Family

Al pasar el membership de un menor a:

```text
REMOVED
```

deben revocarse las `GuardianRelationship` activas asociadas a ese menor en dicha Family.

La operación debe ser transaccional.

## FM-07 — Eliminación de un ADULT de la Family

Al remover un adulto deben revocarse sus relaciones activas de tutela.

Sin embargo, un adulto que sea `PRIMARY` de algún menor no podrá abandonar la Family hasta transferir previamente la tutela principal correspondiente.

## FM-08 — Una Family no debe quedar sin adulto responsable

Una Family activa con menores no debe quedar compuesta exclusivamente por usuarios `CHILD`.

## FM-09 — Creación de Family

Cuando un usuario adulto crea una Family, se debe crear atómicamente:

```text
Family
+
FamilyMembership ACTIVE del creador
```

## FM-10 — Un CHILD no puede crear una Family

Solo usuarios `ADULT` podrán crear unidades familiares.

---

# 14. `GuardianRelationship`

## 14.1 Concepto

`GuardianRelationship` representa la **relación de tutela entre un adulto concreto y un menor concreto dentro de una Family**.

Responde:

> ¿Qué autoridad posee este adulto respecto de este niño?

Ejemplo:

```text
Family A
│
├── Laura  ADULT
├── Martín ADULT
├── Tomás  CHILD
└── Sofía  CHILD

GuardianRelationship
├── Laura  → Tomás → PRIMARY
├── Martín → Tomás → SECONDARY
├── Martín → Sofía → PRIMARY
└── Laura  → Sofía → SECONDARY
```

Los roles son contextuales a la relación adulto-menor, no globales dentro de la Family.

---

# 15. Modelo de `GuardianRelationship`

```text
GuardianRelationship
────────────────────────────
id
family
guardian
child
role
status
created_by
revoked_by
created_at
updated_at
revoked_at
```

## `family`

Referencia explícita a la `Family`.

Aunque la Family podría inferirse a partir de los memberships, se almacena para:

- simplificar autorización;
- facilitar consultas;
- hacer explícito el security boundary;
- permitir constraints;
- evitar resoluciones indirectas repetitivas.

## `guardian`

FK a `accounts.User`.

Debe cumplir:

```text
user_type = ADULT
```

## `child`

FK a `accounts.User`.

Debe cumplir:

```text
user_type = CHILD
```

## `role`

Roles definidos:

```text
PRIMARY
SECONDARY
```

## `status`

Estados definidos:

```text
ACTIVE
REVOKED
```

## `created_by`

Usuario responsable de originar la relación.

## `revoked_by`

Usuario responsable de la revocación.

Nullable mientras la relación continúe activa.

## `revoked_at`

Timestamp de revocación.

---

# 16. Significado de los roles

## PRIMARY

Representa al adulto con autoridad administrativa principal sobre un menor.

Dentro de M2 puede:

```text
crear/vincular inicialmente al menor
agregar tutor secundario
revocar tutor secundario
transferir PRIMARY
administrar la estructura familiar del menor
gestionar futuras operaciones sensibles de baja o transferencia del menor
```

Los permisos correspondientes a:

```text
supervisión
mensajes
contactos
dispositivos
alertas
```

se definirán en sus respectivos módulos.

## SECONDARY

Representa un tutor adicional del menor.

Puede:

```text
consultar la relación con el menor
acceder a información familiar básica permitida
ejercer las capacidades de supervisión/gestión que definan otros módulos
```

No puede, dentro de M2:

```text
agregar otro SECONDARY
revocar PRIMARY
transferir PRIMARY
remover al menor de la Family
modificar la estructura crítica de tutela
```

---

# 17. Reglas de `GuardianRelationship`

## GR-01 — Guardian debe ser adulto

```text
guardian.user_type == ADULT
```

## GR-02 — Child debe ser menor

```text
child.user_type == CHILD
```

## GR-03 — Ambos deben ser miembros activos de la misma Family

Deben existir:

```text
FamilyMembership(family, guardian, ACTIVE)
FamilyMembership(family, child, ACTIVE)
```

## GR-04 — No duplicación

No puede existir más de una relación activa para el mismo:

```text
family + guardian + child
```

Un mismo adulto no puede ser simultáneamente `PRIMARY` y `SECONDARY` del mismo menor.

## GR-05 — Un único PRIMARY activo por menor

Cada menor activo dentro de una Family debe tener:

```text
exactamente 1 PRIMARY ACTIVE
```

No puede haber dos `PRIMARY` activos simultáneamente.

## GR-06 — SECONDARY opcional

Un menor puede tener:

```text
0..N SECONDARY
```

## GR-07 — Sin borrado físico como flujo normal

Una relación revocada conserva el registro:

```text
status = REVOKED
revoked_by = ...
revoked_at = ...
```

## GR-08 — SECONDARY es administrado por PRIMARY

El `PRIMARY` del menor puede:

```text
agregar
revocar
```

tutores secundarios.

Un `SECONDARY` no puede administrar la jerarquía de tutela.

## GR-09 — PRIMARY no se revoca directamente

La eliminación de la tutela principal debe realizarse mediante transferencia.

No se permitirá dejar un menor activo sin `PRIMARY`.

## GR-10 — Transferencia de PRIMARY

La transferencia se realizará mediante una operación atómica.

Estado inicial:

```text
Laura  PRIMARY
Martín SECONDARY
```

Transferencia:

```text
Laura  → SECONDARY
Martín → PRIMARY
```

Ambos cambios deben ocurrir en la misma transacción.

## GR-11 — Destinatario de transferencia

En el MVP, el nuevo `PRIMARY` debe ser previamente:

```text
SECONDARY ACTIVE
```

del mismo menor.

No se puede convertir directamente a un usuario arbitrario en `PRIMARY`.

## GR-12 — Salida del PRIMARY de la Family

Un adulto no puede abandonar la Family mientras continúe siendo `PRIMARY` de algún menor.

Debe transferir todas sus relaciones `PRIMARY` antes de remover su membership.

---

# 18. Invitaciones de tutores

Se decidió **no mezclar invitación y relación efectiva**.

Por lo tanto:

```text
GuardianRelationship
```

representa únicamente una relación de tutela real.

No se utilizarán estados como:

```text
PENDING
INVITED
REJECTED
```

dentro de `GuardianRelationship`.

El flujo futuro podrá introducir un modelo separado, por ejemplo:

```text
GuardianInvitation
```

Flujo conceptual:

```text
PRIMARY
   ↓
invita adulto
   ↓
adulto acepta
   ↓
GuardianRelationship SECONDARY ACTIVE
```

El modelo y los endpoints definitivos de invitación se especifican en las secciones 42 a 46.

---

# 19. Permisos propios de M2

| Operación | PRIMARY | SECONDARY |
|---|---:|---:|
| Ver relación propia con el menor | Sí | Sí |
| Ver información familiar básica permitida | Sí | Sí |
| Agregar tutor secundario | Sí | No |
| Revocar tutor secundario | Sí | No |
| Transferir PRIMARY | Sí | No |
| Desvincular un menor de forma genérica | No expuesto en M2 | No |
| Modificar estructura crítica de tutela | Sí | No |

Los permisos de otros dominios no se incorporan en `families`.

---

# 20. Creación de una cuenta CHILD dentro de una Family

La creación de un menor constituye un caso de uso de `families`, aunque reutilice servicios internos de `accounts`.

No existirá un endpoint público independiente para registrar niños sin contexto familiar.

---

# 21. Autorización para crear un CHILD

Solo podrá ejecutar la operación un usuario:

```text
autenticado
+
user_type = ADULT
+
FamilyMembership ACTIVE en la Family objetivo
```

Para el MVP se acordó que **cualquier ADULT miembro activo de la Family puede crear un menor**.

Al hacerlo, pasa automáticamente a ser `PRIMARY` de ese menor.

Esto evita introducir un rol global de administrador/owner dentro de `FamilyMembership`.

---

# 22. Family previa obligatoria

El flujo normal será:

```text
1. ADULT se registra
2. ADULT crea Family
3. se crea FamilyMembership del ADULT
4. ADULT crea CHILD dentro de esa Family
```

No se creará una Family implícitamente durante el alta del menor.

---

# 23. Datos base para crear un CHILD

Input funcional mínimo:

```json
{
  "alias": "tomi82",
  "birth_date": "2018-04-12",
  "pin": "482731"
}
```

Estos datos ya pertenecen al dominio `accounts`.

El PIN debe cumplir el contrato de M1:

```text
exactamente 6 dígitos
+
validaciones contra PIN trivial
```

No se permitirá que el cliente envíe libremente:

```text
family_id
guardian_id
role
user_type
```

como decisiones de dominio.

---

# 24. Endpoint confirmado para creación de CHILD

```http
POST /api/v1/families/{family_id}/children/
```

La Family se expresa mediante la URL.

Esto facilita:

- semántica REST;
- autorización;
- aislamiento del recurso;
- control de pertenencia.

---

# 25. Operación atómica de creación

La operación debe crear, dentro de una única transacción:

```text
accounts.User CHILD
accounts.ChildProfile
accounts.ChildCredential
families.FamilyMembership ACTIVE
families.GuardianRelationship PRIMARY ACTIVE
```

Conceptualmente:

```text
ADULT
  │
  │ POST /families/{family_id}/children/
  ▼

BEGIN TRANSACTION

accounts.register_child(...)
        ↓
FamilyMembership(child, family, ACTIVE)
        ↓
GuardianRelationship(
    guardian = request.user,
    child = child,
    role = PRIMARY,
    status = ACTIVE
)

COMMIT
```

Si cualquier paso falla:

```text
ROLLBACK completo
```

Nunca debe quedar:

```text
CHILD sin Family
CHILD sin PRIMARY
Membership sin cuenta válida
GuardianRelationship incompleta
```

---

# 26. Fronteras del Modular Monolith

`families` no debe crear manualmente las entidades internas de `accounts`.

Incorrecto:

```python
User.objects.create(...)
ChildProfile.objects.create(...)
ChildCredential.objects.create(...)
```

desde `families`.

Correcto conceptualmente:

```python
child = accounts.register_child(...)
```

y luego:

```python
families.add_child_to_family(...)
```

Responsabilidades:

```text
accounts
────────────────────
User
ChildProfile
ChildCredential
PIN/hash
validaciones de cuenta

families
────────────────────
Family
FamilyMembership
GuardianRelationship
reglas familiares
autorización familiar
```

---

# 27. Orquestación entre módulos

El caso de uso de creación del menor nace desde `families`.

Se propone un servicio de aplicación equivalente a:

```python
create_child_for_family(
    family,
    guardian,
    child_data,
)
```

Responsabilidades:

```text
1. validar Family
2. validar ADULT y membership
3. llamar a accounts.register_child()
4. crear FamilyMembership
5. crear GuardianRelationship PRIMARY
6. garantizar transaction.atomic()
```

---

# 28. Seguridad y aislamiento en endpoints de Family

Para recursos familiares privados se aplicará una política **fail closed**.

Ante:

```text
Family inexistente
```

o:

```text
Family existente pero request.user sin acceso
```

se evitará filtrar innecesariamente la existencia del recurso.

La política definida es responder como recurso no disponible, típicamente:

```text
404
```

en ambos casos cuando corresponda.

Esta política deberá quedar reflejada explícitamente en permisos y tests.

---

# 29. Errores durante creación de CHILD

Si `accounts` rechaza datos como:

```text
alias duplicado
PIN inválido
fecha inválida
```

la operación completa debe fallar sin generar registros parciales.

El cliente recibirá el error de validación correspondiente.

Nunca se devolverán:

```text
PIN
pin_hash
credenciales sensibles internas
```

---

# 30. Estado inicial después de crear un menor

```text
FamilyMembership.status = ACTIVE

GuardianRelationship.role = PRIMARY
GuardianRelationship.status = ACTIVE
GuardianRelationship.guardian = request.user
GuardianRelationship.created_by = request.user
```

---

# 31. No asociación de CHILD existentes en el MVP

No se implementará inicialmente un flujo como:

```text
buscar CHILD existente
→ agregarlo a otra Family
```

Esto evita problemas relacionados con:

- apropiación de cuentas;
- transferencia de tutela;
- múltiples Families;
- enumeración de alias infantiles;
- conflictos de PRIMARY;
- validación de autoridad sobre una cuenta preexistente.

Si posteriormente se requiere transferir un menor entre Families, se diseñará como un caso de uso específico y sensible.

---

# 32. Baja y eliminación

Se distingue:

```text
remover de Family
≠
eliminar cuenta
```

## Families

Puede utilizar:

```text
FamilyMembership → REMOVED
GuardianRelationship → REVOKED
```

## Accounts

Puede eventualmente aplicar:

```text
User → DISABLED
```

No se utilizará `DELETE` físico como flujo normal para identidades o relaciones sensibles.

---

# 33. Clientes Web y Mobile

El contrato de `families` debe ser independiente del cliente.

La misma API podrá ser consumida por:

```text
Web
Mobile
```

No se diseñarán reglas backend basadas en que una funcionalidad exista actualmente solo en una de las interfaces.

---

# 34. Modelo conceptual consolidado

```text
                         Family
                            │
                  ┌─────────┴──────────┐
                  │                    │
           FamilyMembership     FamilyMembership
                  │                    │
              ADULT                  CHILD
                  │                    ▲
                  │                    │
                  └── GuardianRelationship
```

Ejemplo:

```text
Family A
│
├── Membership → Laura  ADULT
├── Membership → Martín ADULT
├── Membership → Tomás  CHILD
│
├── Laura  → Tomás → PRIMARY
└── Martín → Tomás → SECONDARY
```

---

# 35. Invariantes principales del dominio

Las siguientes invariantes quedan confirmadas:

```text
1. Una Family es una unidad lógica y de seguridad.
2. Un CHILD puede tener una sola Family activa en el MVP.
3. Un ADULT puede participar en múltiples Families.
4. Membership no implica tutela.
5. PRIMARY / SECONDARY pertenecen a GuardianRelationship.
6. Guardian debe ser ADULT.
7. Child debe ser CHILD.
8. Guardian y child deben compartir Family activa.
9. Un menor tiene exactamente un PRIMARY activo.
10. Puede tener cero o múltiples SECONDARY.
11. Un PRIMARY no se revoca sin transferencia.
12. Un SECONDARY no administra la jerarquía de tutores.
13. Las relaciones sensibles no se borran físicamente como flujo normal.
14. Todo CHILD creado dentro de una Family nace con Membership y PRIMARY.
15. La creación de CHILD es atómica.
16. Accounts continúa siendo dueño de identidad y credenciales.
17. Families continúa siendo dueño de pertenencia y tutela.
18. Adulto autorizado y tutor son conceptos diferentes.
19. Web y Mobile consumen el mismo contrato de dominio.
```

---

# 36. Decisiones explícitamente descartadas

No se adoptarán por ahora:

```text
Family.primary_tutor_id
Family.secondary_tutor_id
Family.child_ids[]
FamilyMembership.membership_type
GuardianRelationship.status = PENDING
registro público independiente de CHILD
deviceId como parte de Families
roles PRIMARY/SECONDARY globales para toda la Family
CHILD perteneciendo a múltiples Families
DELETE físico de relaciones como operación normal
```

---

# 37. Ciclo de vida de `Family`

## 37.1 Creación

Endpoint:

```http
POST /api/v1/families/
```

Solo puede ejecutarlo:

```text
usuario autenticado
+
user_type = ADULT
```

Input mínimo:

```json
{
  "name": "Familia de Tomás"
}
```

Reglas:

- `name` es obligatorio;
- se recortan espacios laterales;
- no puede quedar vacío;
- longitud definida: 1 a 100 caracteres;
- no requiere unicidad global.

La operación crea atómicamente:

```text
Family ACTIVE
+
FamilyMembership ACTIVE del creador
```

Respuesta conceptual:

```json
{
  "id": "uuid",
  "name": "Familia de Tomás",
  "status": "ACTIVE",
  "created_by": "uuid-adult",
  "created_at": "..."
}
```

Código esperado:

```text
201 Created
```

---

## 37.2 Listado

Endpoint:

```http
GET /api/v1/families/
```

Devuelve únicamente Families:

```text
status = ACTIVE
+
FamilyMembership(request.user) = ACTIVE
```

Un usuario no puede descubrir Families a las que no pertenece.

Los `CHILD` no utilizarán este endpoint administrativo en M2.

---

## 37.3 Detalle

Endpoint:

```http
GET /api/v1/families/{family_id}/
```

Solo estará disponible para un `ADULT` con membership activo.

Un recurso inexistente y un recurso ajeno deben tratarse con política fail-closed, evitando revelar su existencia.

Respuesta mínima:

```json
{
  "id": "uuid",
  "name": "Familia de Tomás",
  "status": "ACTIVE",
  "created_at": "...",
  "updated_at": "..."
}
```

El detalle de Family no otorga automáticamente acceso a todos los niños de dicha Family.

---

## 37.4 Cambio de nombre

Endpoint:

```http
PATCH /api/v1/families/{family_id}/
```

Input admitido en M2:

```json
{
  "name": "Nuevo nombre"
}
```

Puede modificar el nombre cualquier `ADULT` con `FamilyMembership ACTIVE`.

Esto no introduce un rol global de administrador de Family.

El nombre es metadata administrativa y no modifica permisos sobre menores.

---

## 37.5 Family vacía

Una Family puede existir temporalmente sin menores.

Caso válido:

```text
ADULT crea Family
↓
Membership ADULT ACTIVE
↓
todavía no creó ningún CHILD
```

Esto permite separar claramente `crear Family` de `crear CHILD dentro de Family`.

Sin embargo, una Family `ACTIVE` debe conservar al menos un adulto con membership activo.

---

## 37.6 Archivado

Se incorpora el estado:

```text
ARCHIVED
```

Endpoint:

```http
POST /api/v1/families/{family_id}/archive/
```

Puede archivar un `ADULT` con membership activo únicamente cuando:

```text
no existen CHILD memberships ACTIVE
no existen GuardianInvitation PENDING
```

Una Family con menores activos no puede archivarse.

La operación cambia `Family.status = ARCHIVED` y conserva todos los registros históricos. Las operaciones normales sobre una Family archivada quedan bloqueadas.

---

# 38. Salida de un adulto de una Family

Endpoint propuesto:

```http
POST /api/v1/families/{family_id}/leave/
```

Solo aplica a usuarios `ADULT`.

Reglas:

1. debe tener `FamilyMembership ACTIVE`;
2. no puede ser `PRIMARY ACTIVE` de ningún menor de esa Family;
3. si mantiene relaciones `SECONDARY ACTIVE`, estas se revocan;
4. finalmente `FamilyMembership.status = REMOVED`.

La operación es transaccional. Un `PRIMARY` debe transferir primero todas sus tutelas principales.

---

# 39. Revocación y limpieza de Membership adulto

Cuando un `SECONDARY` es revocado de un menor, su `GuardianRelationship` pasa a `REVOKED`.

Si ese adulto ya no conserva ninguna `GuardianRelationship ACTIVE` dentro de la misma Family, su membership puede pasar también a `REMOVED` para evitar que un ex tutor permanezca como miembro activo sin tutela.

La excepción natural es el creador de una Family todavía sin menores, que puede poseer membership activo sin `GuardianRelationship` durante el bootstrap.

Una invitación futura aceptada puede reactivar un membership `REMOVED` existente en lugar de crear un registro duplicado.

---

# 40. Visibilidad de menores dentro de una Family

`FamilyMembership` por sí solo no permite listar todos los niños de una Family.

Endpoint:

```http
GET /api/v1/families/{family_id}/children/
```

Para un adulto devuelve únicamente menores sobre los que posea `GuardianRelationship ACTIVE`.

Esto mantiene la regla:

```text
Membership = pertenencia
GuardianRelationship = autorización sobre CHILD
```

---

# 41. Desvinculación y baja de un CHILD

Durante M2 **no se expondrá un endpoint genérico para separar un CHILD de su Family**.

Motivo: con la regla `CHILD → máximo una Family activa`, una desvinculación simple produciría una cuenta infantil activa sin unidad familiar ni tutor principal.

Se descarta por tanto un endpoint tipo:

```http
DELETE /families/{family_id}/children/{child_id}/
```

Si posteriormente se requiere desactivar la cuenta infantil o transferir al CHILD a otra Family, se diseñará como un caso de uso explícito que coordine `accounts + families + audit`.

---

# 42. `GuardianInvitation`

`GuardianInvitation` representa una invitación pendiente para que un adulto se convierta en `SECONDARY` de un menor.

```text
Invitation → intención pendiente
GuardianRelationship → tutela efectiva
```

---

# 43. Alcance de invitaciones en el MVP

En M2 el adulto invitado debe poseer previamente una cuenta HeyKids de tipo `ADULT`.

La invitación se realiza mediante su email de cuenta.

No se implementará todavía invitación a personas sin cuenta, email transaccional externo ni registro mediante link mágico.

---

# 44. Modelo de `GuardianInvitation`

```text
GuardianInvitation
────────────────────────────
id
family
child
invited_by
invitee
status
created_at
updated_at
expires_at
resolved_at
```

Estados:

```text
PENDING
ACCEPTED
REJECTED
CANCELLED
EXPIRED
```

La invitación debe expirar. Valor inicial propuesto: **7 días**, configurable posteriormente. La expiración puede evaluarse de forma lazy; M2 no requiere Celery para ello.

---

# 45. Reglas de `GuardianInvitation`

- Solo el `PRIMARY ACTIVE` del menor puede invitar.
- `invitee.user_type` debe ser `ADULT`.
- No se permite auto-invitación.
- Menor e invitador deben pertenecer activamente a la Family.
- No se puede invitar a un tutor ya activo del menor.
- No puede existir más de una invitación `PENDING` para `family + child + invitee`.
- Solo el `invitee` puede aceptar o rechazar.
- Solo el PRIMARY correspondiente puede cancelar una invitación pendiente.
- Una invitación vencida pasa a `EXPIRED` y no puede aceptarse.

La aceptación es atómica:

```text
1. validar/bloquear Invitation PENDING
2. crear o reactivar FamilyMembership del invitee
3. crear GuardianRelationship SECONDARY ACTIVE
4. Invitation.status = ACCEPTED
5. resolved_at = now()
```

---

# 46. Endpoints de `GuardianInvitation`

Crear/listar por menor:

```text
POST /api/v1/families/{family_id}/children/{child_id}/guardian-invitations/
GET  /api/v1/families/{family_id}/children/{child_id}/guardian-invitations/
```

Input de creación:

```json
{
  "email": "tutor@example.com"
}
```

Invitaciones recibidas:

```text
GET /api/v1/families/guardian-invitations/
```

Resolver:

```text
POST /api/v1/families/guardian-invitations/{invitation_id}/accept/
POST /api/v1/families/guardian-invitations/{invitation_id}/reject/
POST /api/v1/families/guardian-invitations/{invitation_id}/cancel/
```

No se utiliza DELETE físico.

---

# 47. Endpoints de tutores

```text
GET  /api/v1/families/{family_id}/children/{child_id}/guardians/
POST /api/v1/families/{family_id}/children/{child_id}/guardians/{relationship_id}/revoke/
POST /api/v1/families/{family_id}/children/{child_id}/transfer-primary/
```

Transferencia:

```json
{
  "new_primary_relationship_id": "uuid"
}
```

El destinatario debe ser `SECONDARY ACTIVE` del mismo menor.

---

# 48. Contrato API consolidado de M2

## Family

```text
POST   /api/v1/families/
GET    /api/v1/families/
GET    /api/v1/families/{family_id}/
PATCH  /api/v1/families/{family_id}/
POST   /api/v1/families/{family_id}/archive/
POST   /api/v1/families/{family_id}/leave/
```

## Children

```text
GET    /api/v1/families/{family_id}/children/
POST   /api/v1/families/{family_id}/children/
```

## Guardians

```text
GET    /api/v1/families/{family_id}/children/{child_id}/guardians/
POST   /api/v1/families/{family_id}/children/{child_id}/guardians/{relationship_id}/revoke/
POST   /api/v1/families/{family_id}/children/{child_id}/transfer-primary/
```

## Guardian invitations

```text
POST   /api/v1/families/{family_id}/children/{child_id}/guardian-invitations/
GET    /api/v1/families/{family_id}/children/{child_id}/guardian-invitations/
GET    /api/v1/families/guardian-invitations/
POST   /api/v1/families/guardian-invitations/{invitation_id}/accept/
POST   /api/v1/families/guardian-invitations/{invitation_id}/reject/
POST   /api/v1/families/guardian-invitations/{invitation_id}/cancel/
```

---

# 49. Convención de errores HTTP

```text
401 → request sin autenticación válida
403 → autenticado pero sin rol funcional suficiente
404 → recurso inexistente o privado ajeno (fail closed)
400 → error de validación de datos
409 → conflicto con el estado actual del dominio
```

Ejemplos de 409:

```text
invitación PENDING duplicada
invitee ya es tutor
invitación expirada
transferencia hacia alguien que no es SECONDARY ACTIVE
intento de archivar Family con CHILD activo
PRIMARY intenta abandonar Family sin transferir tutela
```

---

# 50. Shapes conceptuales de respuesta

## Family

```json
{
  "id": "uuid",
  "name": "Familia de Tomás",
  "status": "ACTIVE",
  "created_at": "...",
  "updated_at": "..."
}
```

## Child summary para tutor

```json
{
  "id": "uuid",
  "alias": "tomi82",
  "birth_date": "2018-04-12",
  "guardian_role": "PRIMARY"
}
```

## Guardian relationship

```json
{
  "id": "uuid",
  "guardian": {
    "id": "uuid",
    "alias": "tutor.demo",
    "email": "tutor@example.com"
  },
  "role": "SECONDARY",
  "status": "ACTIVE",
  "created_at": "..."
}
```

## Invitation

```json
{
  "id": "uuid",
  "family_id": "uuid",
  "child": {
    "id": "uuid",
    "alias": "tomi82"
  },
  "invitee": {
    "id": "uuid",
    "email": "tutor@example.com"
  },
  "status": "PENDING",
  "expires_at": "..."
}
```

PIN y hashes nunca forman parte de estas respuestas.

---

# 51. Constraints de base de datos

## `FamilyMembership`

```text
UNIQUE(family, user)
```

La regla `CHILD → máximo una Family ACTIVE` no puede reforzarse limpiamente con una constraint parcial sin duplicar `user_type`, porque este vive en la tabla referenciada de Accounts.

Se garantiza mediante servicio de dominio, `transaction.atomic()`, locks cuando correspondan y tests de concurrencia.

## `GuardianRelationship`

Constraints parciales:

```text
UNIQUE ACTIVE (family, guardian, child)
UNIQUE ACTIVE PRIMARY (family, child)
```

## Consistencia de revocación

```text
ACTIVE  → revoked_at NULL, revoked_by NULL
REVOKED → revoked_at NOT NULL
```

## `GuardianInvitation`

```text
UNIQUE PENDING (family, child, invitee)
```

La aplicación valida además `expires_at > created_at` y la coherencia entre `status` y `resolved_at`.

---

# 52. Transacciones y concurrencia

Deben ser atómicas:

```text
crear Family
crear CHILD
aceptar Invitation
revocar SECONDARY
transferir PRIMARY
leave Family
archivar Family
```

La transferencia de PRIMARY debe utilizar bloqueo pesimista sobre las relaciones relevantes del menor para garantizar:

```text
nunca 0 PRIMARY
nunca 2 PRIMARY
```

La aceptación de Invitation debe bloquear la invitación para evitar doble aceptación concurrente.

---

# 53. Matriz detallada de tests

La suite se organizará conceptualmente en cuatro capas:

```text
1. Models / constraints
2. Services / dominio
3. API / permisos
4. Concurrencia e integración entre módulos
```

Convenciones de identificación:

```text
FAM   → Family
MEM   → FamilyMembership
GR    → GuardianRelationship
GI    → GuardianInvitation
CHILD → creación de menor
SEC   → seguridad / autorización
CONC  → concurrencia
INT   → integración cross-module
```

No se fija un número artificial de tests. Cada invariante, permiso, transición y condición sensible debe quedar cubierta.

---

# 54. Tests de `Family`

## FAM-001 — ADULT crea Family

```text
Given: User ADULT autenticado
When:  POST /api/v1/families/
Then:
  201 Created
  Family.status = ACTIVE
  Family.created_by = request.user
  FamilyMembership ACTIVE del creador
```

## FAM-002 — Creación atómica

Si falla la creación del Membership:

```text
Family ❌
Membership ❌
```

Nunca puede quedar una Family huérfana.

## FAM-003 — CHILD no crea Family

```text
CHILD autenticado
→ POST /families/
→ 403
```

## FAM-004 — Usuario anónimo

```text
sin JWT
→ POST /families/
→ 401
```

## FAM-005 — Nombre vacío

```text
name = ""
→ 400
```

## FAM-006 — Nombre solo espacios

```text
name = "      "
→ 400
```

## FAM-007 — Normalización de nombre

```text
"   Familia Pérez   "
→ "Familia Pérez"
```

## FAM-008 — Nombre superior al máximo

Más de 100 caracteres:

```text
→ 400
```

## FAM-009 — Nombres duplicados permitidos

Dos Families llamadas:

```text
"Mi familia"
```

son válidas.

## FAM-010 — Un ADULT puede crear múltiples Families

```text
Laura
├── Family A
├── Family B
└── Family C
```

válido.

## FAM-011 — Listado limitado a Families propias

`GET /families/` solo devuelve Families donde el usuario tiene Membership ACTIVE.

## FAM-012 — Membership REMOVED no aparece en listado activo

Una Family cuyo membership del usuario está `REMOVED` no aparece en el listado normal.

## FAM-013 — Detalle propio

```text
Membership ACTIVE
→ GET /families/{id}/
→ 200
```

## FAM-014 — Family ajena fail-closed

Con UUID conocido de una Family ajena:

```text
GET /families/{id}/
→ 404
```

## FAM-015 — Family inexistente

UUID válido inexistente:

```text
→ 404
```

El cliente no puede distinguir entre inexistencia y recurso privado ajeno.

## FAM-016 — Cambio de nombre

ADULT miembro:

```text
PATCH /families/{id}/
{ "name": "Nuevo nombre" }
→ 200
```

## FAM-017 — Campos protegidos

No se permite modificar por PATCH:

```text
status
created_by
archived_by
created_at
archived_at
```

## FAM-018 — Archivado válido

Family con:

```text
≥1 ADULT ACTIVE
0 CHILD ACTIVE
0 GuardianInvitation PENDING
```

puede archivarse:

```text
→ 200
status = ARCHIVED
archived_by = request.user
archived_at != NULL
```

## FAM-019 — No archivar con CHILD activo

```text
→ 409
```

## FAM-020 — No archivar con Invitation PENDING

```text
→ 409
```

## FAM-021 — ARCHIVED no admite cambio de nombre

```text
→ 409
```

## FAM-022 — ARCHIVED no admite crear CHILD

```text
→ 409
```

## FAM-023 — ARCHIVED no admite invitaciones

```text
→ 409
```

## FAM-024 — Constraint ACTIVE/archived_at

Estado inválido:

```text
ACTIVE
archived_at != NULL
```

debe ser rechazado por DB.

## FAM-025 — Constraint ARCHIVED/archived_by

Estado inválido:

```text
ARCHIVED
archived_by = NULL
```

debe ser rechazado por DB.

---

# 55. Tests de `FamilyMembership`

## MEM-001 — Unicidad family + user

Dos filas para el mismo:

```text
Family + User
```

deben producir `IntegrityError`.

## MEM-002 — ADULT en múltiples Families

Debe ser válido.

## MEM-003 — CHILD en una única Family ACTIVE

Estado en M2: N/A como caso de uso ejercitable.

La invariante de diseño continúa siendo que un CHILD no puede poseer Membership ACTIVE en más de una Family.

Sin embargo, M2 no expone ningún service ni endpoint para asociar un CHILD existente a otra Family. create_child_in_family() crea una nueva identidad CHILD y su Membership dentro de una única transacción, por lo que este escenario no puede producirse mediante la superficie funcional actual.

Si en una versión futura se incorpora transferencia o asociación de CHILD existentes entre Families, esta invariante deberá implementarse y probarse explícitamente.

## MEM-004 — Reactivación

Un Membership histórico:

```text
REMOVED
```

debe reutilizar la misma fila al volver a:

```text
ACTIVE
```

## MEM-005 — Membership no implica tutela

Un ADULT miembro de una Family sin `GuardianRelationship` con un CHILD no debe recibir ese menor en:

```text
GET /families/{id}/children/
```

---

# 56. Tests de `GuardianRelationship`

## GR-001 — PRIMARY inicial al crear CHILD

El creador obtiene:

```text
guardian = creator
role = PRIMARY
status = ACTIVE
```

## GR-002 — Guardian debe ser ADULT

Un CHILD como guardian debe ser rechazado por el service.

## GR-003 — Child debe ser CHILD

Un ADULT como child debe ser rechazado.

## GR-004 — Misma Family activa

Guardian y child deben poseer Membership ACTIVE en la misma Family.

## GR-005 — Relación activa duplicada

No puede existir más de una relación ACTIVE para:

```text
family + guardian + child
```

## GR-006 — Un único PRIMARY ACTIVE

La DB debe impedir dos PRIMARY ACTIVE para:

```text
family + child
```

incluso si se saltea el service.

## GR-007 — Múltiples SECONDARY permitidos

```text
1 PRIMARY
0..N SECONDARY
```

es válido.

## GR-008 — ACTIVE no puede tener revocación

```text
ACTIVE
revoked_at != NULL
```

debe fallar por constraint.

## GR-009 — REVOKED debe tener datos de revocación

```text
REVOKED
revoked_at = NULL
```

debe fallar.

## GR-010 — Transferencia válida de PRIMARY

Inicial:

```text
Laura  PRIMARY
Martín SECONDARY
```

Final:

```text
Laura  SECONDARY
Martín PRIMARY
```

Debe quedar exactamente un PRIMARY.

## GR-011 — SECONDARY no transfiere PRIMARY

```text
→ 403
```

## GR-012 — Target no elegible

Transferencia hacia quien no sea `SECONDARY ACTIVE` del mismo menor:

```text
→ 409
```

## GR-013 — PRIMARY no se revoca con endpoint de revoke

Debe rechazarse como conflicto de dominio.

## GR-014 — PRIMARY revoca SECONDARY

Resultado:

```text
status = REVOKED
revoked_by = PRIMARY
revoked_at != NULL
```

## GR-015 — SECONDARY no revoca otro tutor

```text
→ 403
```

## GR-016 — Limpieza de Membership

Si un adulto pierde su última tutela activa dentro de la Family:

```text
FamilyMembership → REMOVED
```

según la regla definida.

## GR-017 — Membership se conserva si existen otras tutelas

Si el adulto sigue siendo tutor de otro menor dentro de la misma Family:

```text
Membership continúa ACTIVE
```

---

# 57. Tests de creación de CHILD e integración Accounts/Families

## CHILD-001 — Creación completa

Input válido:

```json
{
  "alias": "tomi82",
  "birth_date": "2018-04-12",
  "pin": "482731"
}
```

Debe crear exactamente:

```text
User CHILD
ChildProfile
ChildCredential
FamilyMembership ACTIVE
GuardianRelationship PRIMARY ACTIVE
```

y responder:

```text
201
```

## CHILD-002 — PIN nunca persistido en texto plano

```text
pin_hash != PIN original
check_pin(PIN original) == True
```

## CHILD-003 — PIN no aparece en response

Nunca se devuelve:

```text
pin
pin_hash
```

## CHILD-004 — Alias duplicado

Accounts rechaza la operación:

```text
→ 400
```

y no quedan Memberships ni Relationships parciales.

## CHILD-005 — PIN con longitud incorrecta

```text
→ 400
```

## CHILD-006 — PIN trivial

```text
→ 400
```

con rollback completo.

## CHILD-007 — Family ajena

```text
→ 404
```

y no debe quedar creado ningún User CHILD.

## CHILD-008 — CHILD intentando crear CHILD

```text
→ 403
```

## CHILD-009 — Family ARCHIVED

```text
→ 409
```

---

# 58. Tests de `GuardianInvitation`

## GI-001 — Creación válida

PRIMARY invita a un ADULT existente:

```text
→ 201
status = PENDING
expires_at ≈ now + 7 días
resolved_at = NULL
```

## GI-002 — SECONDARY no invita

```text
→ 403
```

## GI-003 — Miembro sin tutela no invita

```text
→ 404
```

por fail-closed sobre el menor.

## GI-004 — CHILD no invita

```text
→ 403
```

## GI-005 — Email inexistente

Debe utilizar respuesta pública genérica de no elegibilidad.

## GI-006 — Email correspondiente a CHILD

Estado en M2: N/A como escenario resoluble por email.

Las cuentas CHILD no poseen un email utilizable para la resolución de GuardianInvitation. El flujo de invitaciones resuelve exclusivamente cuentas existentes y elegibles de tipo ADULT.

Por lo tanto, no existe en el modelo actual un email de CHILD que pueda ser encontrado por este caso de uso. La política pública genérica de no elegibilidad continúa aplicando a cualquier email que no resuelva a un ADULT elegible.

## GI-007 — Auto-invitación

Misma política pública genérica.

## GI-008 — Tutor ya activo

```text
→ 409
```

## GI-009 — PENDING duplicada

```text
→ 409
```

y la DB debe impedir igualmente la duplicación.

## GI-010 — Historial permite nueva invitación

Después de:

```text
REJECTED
CANCELLED
EXPIRED
```

puede crearse una nueva `PENDING`.

## GI-011 — Aceptación normal

Debe producir atómicamente:

```text
Invitation → ACCEPTED
resolved_at != NULL
FamilyMembership → ACTIVE
GuardianRelationship → SECONDARY ACTIVE
```

## GI-012 — Invitee ya miembro de la Family

No duplica Membership; solo crea la relación correspondiente.

## GI-013 — Membership histórico REMOVED

Al aceptar se reactiva la misma fila:

```text
REMOVED → ACTIVE
```

## GI-014 — Otro usuario intenta aceptar

```text
→ 404
```

## GI-015 — Invitación expirada

```text
→ 409
Invitation → EXPIRED
resolved_at != NULL
```

## GI-016 — Invitación ya aceptada

Segundo intento de aceptación:

```text
→ 409
```

## GI-017 — Rechazo

```text
PENDING → REJECTED
resolved_at != NULL
```

No crea Membership ni Relationship nuevos.

## GI-018 — Cancelación

PRIMARY actual:

```text
PENDING → CANCELLED
```

## GI-019 — Transferencia de PRIMARY durante una invitación

Ejemplo:

```text
Laura PRIMARY
→ invita Martín
→ transfiere PRIMARY a Ana
→ Ana cancela invitation
```

Debe ser válido.

## GI-020 — Tutor aceptado y luego revocado

La Invitation permanece:

```text
ACCEPTED
```

aunque la `GuardianRelationship` pase posteriormente a `REVOKED`.

---

# 59. Tests de salida de Family

## LEAVE-001 — SECONDARY abandona

Debe:

```text
revocar sus SECONDARY ACTIVE
Membership → REMOVED
→ 204
```

## LEAVE-002 — PRIMARY no puede abandonar

Mientras sea PRIMARY de al menos un menor:

```text
→ 409
```

## LEAVE-003 — PRIMARY puede salir después de transferir

Luego de transferir todas las tutelas principales y cumplir las demás reglas, `leave` es válido.

## LEAVE-004 — Family ACTIVE no puede quedar sin ADULT

Si el último adulto de una Family ACTIVE intenta salir:

```text
→ 409
```

Debe archivar primero cuando corresponda.

---

# 60. Tests de seguridad y aislamiento

## SEC-001

UUID conocido de Family ajena:

```text
→ 404
```

## SEC-002

UUID conocido de CHILD ajeno:

```text
→ 404
```

## SEC-003

UUID conocido de GuardianRelationship ajena:

```text
→ 404
```

## SEC-004

UUID conocido de GuardianInvitation ajena:

```text
→ 404
```

## SEC-005 — Membership no eleva privilegios

Pertenecer a una Family no habilita operaciones sobre menores sin `GuardianRelationship ACTIVE`.

## SEC-006 — SECONDARY no hereda permisos de PRIMARY

Debe fallar en:

```text
invite
revoke
transfer-primary
```

## SEC-007 — CHILD no accede al API administrativo

Probar al menos:

```text
create Family
PATCH Family
archive
leave
create child
invite
transfer
revoke
```

## SEC-008 — Child serializer sin credenciales

No devuelve `pin_hash`.

## SEC-009 — Guardian listing minimiza datos

No devuelve credenciales ni datos sensibles innecesarios.

## SEC-010 — Invitation listing minimiza datos

No expone otros miembros de la Family.

## SEC-011 — Family detail no expone todos los CHILD automáticamente

La pertenencia no equivale a tutela.

---

# 61. Tests de concurrencia e integración

## CONC-001 — Doble aceptación

Dos requests concurrentes sobre una Invitation PENDING deben terminar con:

```text
1 ACCEPTED
1 Membership
1 GuardianRelationship
```

La segunda request debe observar el estado ya resuelto y fallar con conflicto.

## CONC-002 — Transferencia concurrente de PRIMARY

Dos transferencias simultáneas hacia distintos SECONDARY nunca pueden producir:

```text
0 PRIMARY
2 PRIMARY
```

Resultado final:

```text
exactamente 1 PRIMARY ACTIVE
```

## CONC-003 — Archive vs create CHILD

Dos resultados son válidos:

```text
create gana
→ Family ACTIVE + CHILD
→ archive 409
```

o:

```text
archive gana
→ Family ARCHIVED
→ create CHILD 409
```

Resultado prohibido:

```text
Family ARCHIVED + CHILD ACTIVE
```

## CONC-004 — Revocación concurrente

Dos requests intentando revocar la misma relación deben producir una sola transición efectiva.

## CONC-005 — CHILD en dos Families simultáneamente

Estado en M2: N/A para la superficie funcional actual.

M2 no posee una operación que permita asociar un CHILD existente a una Family adicional. create_child_in_family() crea una nueva identidad CHILD, por lo que no existen dos operaciones válidas del dominio actual capaces de intentar asociar concurrentemente el mismo CHILD a dos Families.

La propiedad de diseño se conserva: un CHILD no debe terminar con dos Memberships ACTIVE.

Si posteriormente se implementa transferencia, vinculación o recuperación de un CHILD existente, este caso deberá convertirse en un test de concurrencia obligatorio.

## INT-001 — Rollback cross-module

Si falla Families después de `accounts.register_child()`, deben revertirse también:

```text
User
ChildProfile
ChildCredential
```

creados dentro de la misma transacción PostgreSQL.

---

# 62. Criterio de cierre de M2

M2 no se considerará terminado hasta cumplir:

```text
[x] modelos implementados
[x] migraciones correctas
[x] constraints DB presentes
[x] services implementados
[x] 17 operaciones HTTP acordadas sobre 16 rutas
[x] permisos fail-closed
[x] creación CHILD integrada con Accounts
[x] GuardianInvitation completa
[x] PRIMARY transfer
[x] revoke SECONDARY
[x] leave Family
[x] archive Family
[x] matriz de tests cubierta o justificada como N/A cuando el flujo no existe en M2
[x] tests de concurrencia críticos ejercitables
[x] python manage.py check limpio
[x] makemigrations --check --dry-run limpio
[x] suite Accounts completa sigue pasando — 191/191
[x] suite Families completa pasa — 253/253
[x] documentación técnica actualizada
[x] smoke local
[x] deploy controlado staging
[x] smoke staging
[x] reboot y persistencia staging
```

La suite de `accounts` no puede degradarse como consecuencia de M2.

---

# 63. Estado de M2 previo a staging

```text
M2 — Families

Dominio general                        CERRADO
Family como security boundary          CERRADO
Modelo Family                          CERRADO
Creación de Family                     CERRADO
Ciclo de vida Family                   CERRADO
FamilyMembership                       CERRADO
GuardianRelationship                   CERRADO
GuardianInvitation                     CERRADO
Roles PRIMARY / SECONDARY              CERRADO
Creación de CHILD en Family            CERRADO
Transferencia de PRIMARY               CERRADO
Salida de adulto                       CERRADO
Visibilidad de CHILD                   CERRADO
Fronteras Accounts/Families            CERRADO
Contrato API — 17 operaciones HTTP     CERRADO
Rutas API — 16 rutas                   CERRADO
Convención de errores HTTP             CERRADO
Constraints DB                         CERRADO
Transacciones y concurrencia           CERRADO
Matriz detallada de tests              CERRADO

Implementación                         COMPLETA
Migraciones                            COMPLETAS
Tests Families                         253/253 OK
Regresión Accounts                     191/191 OK
Django system check                    OK
Migration check                        OK
Smoke local                            OK
Deploy staging                         OK
Smoke staging                          OK
Reboot / persistencia                  OK
Commit desplegado                      aae4998
```

---

# 64. Secuencia de cierre operativo de M2

La implementación funcional y la validación automatizada local fueron completadas antes del despliegue.

El cierre operativo se ejecutó en el siguiente orden:

```text
1. smoke local del contrato principal
2. revisión de git diff y git diff --check
3. checkpoint commit de implementación y documentación
4. deploy controlado a staging
5. verificación de migraciones en staging
6. smoke funcional sobre staging
7. reboot completo de la VPS
8. verificación de recuperación automática mediante systemd
9. verificación de persistencia PostgreSQL
10. documentación de evidencia de cierre
```

Cualquier desviación futura respecto de las decisiones consolidadas en este documento deberá discutirse y documentarse antes de incorporarse al diseño.

---

# 65. Evidencia de cierre operativo de M2

M2 fue desplegado y validado sobre el entorno de staging utilizando el commit:

```text
aae4998 — feat: completar API y cobertura de families
```

La validación realizada incluyó:

```text
Suite Families                         253/253 OK
Regresión Accounts                     191/191 OK
Django system check                    OK
Migration check                        OK
Smoke local                            OK
Backup PostgreSQL pre-M2               OK
Migración families.0001_initial        OK
Deploy staging                         OK
Health staging                         200 OK
Smoke funcional staging               OK
Reboot VPS                             OK
Recuperación automática systemd       OK
Persistencia PostgreSQL                OK
```

El smoke funcional de staging verificó el flujo:

```text
ADULT
  ↓
Family ACTIVE
  ↓
CHILD
  ↓
GuardianRelationship PRIMARY ACTIVE
```

Luego del reinicio completo de la VPS se verificó nuevamente:

- autenticación del ADULT creado antes del reboot;
- recuperación de la misma Family;
- recuperación del mismo CHILD;
- persistencia de la relación PRIMARY;
- estado healthy de backend, PostgreSQL y Redis;
- recuperación automática del stack mediante `heykids-staging.service`.

El backup previo a la migración M2 fue generado y validado mediante `pg_restore -l` antes de aplicar `families.0001_initial`.

Con estas verificaciones, **M2 — Families cumple sus criterios de cierre funcionales, técnicos y operativos.**
