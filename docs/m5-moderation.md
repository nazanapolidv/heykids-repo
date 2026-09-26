# M5 — Moderation
## As-Built Final v1.0

**Proyecto:** HeyKids!

**Fecha de corte funcional original:** 19/09/2026.

**Fecha de contrato técnico M5.0:** 26/09/2026.

**Fecha de cierre técnico y operativo M5:** 26/09/2026.

**Estado:** CERRADO — diseño técnico, implementación, migración, pruebas locales, integración con Messaging, despliegue en staging, smoke funcional, reboot y persistencia validados.

**Dependencia vigente:** M4.5 — Family Messaging & Dual Guardianship cerrado en backend y staging (`m4.5-family-messaging-v1.0`, `24d3a07`). El runtime histórico validado de M4.5 corresponde al último commit de código `b3f70f1`; `24d3a07` agrega únicamente el cierre documental.

**Checkpoint de código M5 desplegado y validado:** `b5b95e0`.

**Carácter:** documento as-built de M5. Las secciones funcionales iniciales se preservan como contexto y fundamento de diseño; ante diferencias entre una propuesta histórica y la implementación final, prevalecen el contrato técnico consolidado, el catálogo ejecutable `m5-v1` y el código validado de M5.

---

## 1. Objetivo y separación entre módulos

M5 analizará preventivamente el **texto** de un nuevo mensaje mediante reglas determinísticas (sin IA en el MVP) y devolverá una decisión estructurada de entrega junto con señales de moderación. Deberá preservar la capacidad del menor para comunicar posibles situaciones de vulnerabilidad.

- **M4/M4.5 — Messaging:** autorización, persistencia, cifrado, idempotencia, historial y entrega realtime para `CHILD_CHILD` y `CHILD_ADULT`, con autorización histórica AAD v1/v2/v3 y supervisión backend protegida por feature flag.
- **M5 — Moderation:** detección por reglas, resolución de múltiples detecciones, decisión de entrega y señales estructuradas; NO diagnostica ni confirma hechos.
- **M6 — Risk:** correlación, contexto disponible y recurrencia de señales; no vuelve a ejecutar por defecto la clasificación lingüística de M5.
- **M7 — Alerts & Notifications:** generación, persistencia, destinatarios, entrega, reintentos y estados de alertas reales.
- **M8 — Supervision:** consulta autorizada y supervisión compartida; no debe ser asumido como implementado durante M5.

**Estrategia combinada aprobada:** evaluación preventiva antes de la entrega, complementada con análisis posterior de señales en M6. La moderación preventiva no debe depender del análisis posterior para bloquear los casos que cumplan una regla inequívoca.

---

## 2. Contrato funcional de resultados

| Resultado | Entrega al destinatario del chat | Señal |
|---|---|---|
| `ALLOW` | Permitida | Sin señal de moderación, salvo registro técnico mínimo necesario. |
| `ALLOW_WITH_FLAG` | Permitida | Detección estructurada para evaluación posterior y, cuando corresponda, protección prioritaria. |
| `BLOCK` | No se entrega el original al destinatario de ese chat | Intento controlado y señal según regla aplicable. |

**Dos ejes independientes:** (1) decisión de entrega (`ALLOW`, `ALLOW_WITH_FLAG`, `BLOCK`) y (2) necesidad de protección (`NONE`, `ORDINARY_SIGNAL`, `PRIORITY_SIGNAL`, como nombres conceptuales sujetos a diseño técnico). Una alerta prioritaria puede coexistir con un mensaje permitido o bloqueado; no está condicionada a que el mensaje llegue al destinatario.

Una «señal prioritaria» NO es sinónimo de «alerta generada», «notificación enviada», «entregada» o «leída». Esos estados son responsabilidad de M7 y de su integración, aún pendiente.

---

## 3. Categorías y políticas funcionales

### 3.1. `VERBAL_AGGRESSION` — Agresión verbal / posible acoso

**Acordado:** una mala palabra, un apodo, un adjetivo corporal o una coincidencia léxica aislada no justifican por sí solos un bloqueo automático. El español rioplatense y los contextos de broma, cita o relato tienen usos ambiguos.

- `ALLOW` cuando no se activa una regla relevante o se identifica una mención inocua dentro del alcance limitado del detector.
- `ALLOW_WITH_FLAG` ante expresiones posiblemente ofensivas sin criterios explícitos suficientes de bloqueo.
- `BLOCK` reservado a construcciones particularmente explícitas que cumplan reglas concretas aún por definir; no se acordó una lista de insultos que deba bloquearse siempre.
- M5 registra señales de contenido; la recurrencia y un posible patrón de acoso pertenecen a M6. La repetición de un apodo no demuestra por sí sola acoso o intención de dañar.

**Pendiente:** delimitación exacta de insultos especialmente denigrantes, falsos positivos, frases citadas y casos de prueba regionales.

### 3.2. `THREATS_AND_INTIMIDATION` — Amenazas e intimidación

**Acordado:** amenazas explícitas de daño dirigidas al destinatario pueden producir `BLOCK` bajo reglas verificables; expresiones ambiguas o figuradas pueden producir `ALLOW_WITH_FLAG`. Los relatos de amenazas **recibidas** no deben confundirse automáticamente con amenazas emitidas y pueden generar protección prioritaria si son graves.

Las reglas deben distinguir, cuando sea posible: quién amenaza a quién; daño expresado; condiciones; referencias de tiempo/lugar; relato de terceros y contexto lingüístico. Un «jajaja» no convierte automáticamente una amenaza en broma y una palabra violenta no demuestra por sí sola amenaza real.

### 3.3. `PERSONAL_INFORMATION` — Contacto externo, identidad y localización

**Acordado:** referencias generales a lugares/plataformas no generan necesariamente intervención. Solicitudes ambiguas de contacto/ubicación pueden producir `ALLOW_WITH_FLAG`. La divulgación explícita y suficientemente verificable de teléfono/correo/identificador de contacto externo, domicilio particular o ubicación precisa puede producir `BLOCK`. La detección de PIN, contraseñas u otros secretos requiere especial cuidado y no debe exponer valores en logs.

- No bloquear automáticamente todos los números, nombres de calles, barrios, escuelas o referencias geográficas.
- La invitación «¿querés venir a jugar?» se permite; la coordinación del lugar y la dirección precisa queda a cargo de los adultos por medios propios.
- Ante un intento de compartir una dirección precisa en un chat infantil, se propone bloquear y orientar al menor a coordinar mediante sus tutores.
- Un relato como «alguien me pidió mi número» no equivale a compartir un número real.
- Los detectores determinísticos no garantizan reconocer información indirecta, fragmentada ni todos los datos sensibles.

**Excepción de pedido de ayuda:** ver §4. No significa autorizar indiscriminadamente toda divulgación personal que incluya la palabra «ayuda».

### 3.4. `MEETING_REQUEST` — Solicitudes de encuentro presencial

**Acordado a nivel de principio:** niños pueden proponer actividades y encuentros; la coordinación y el intercambio de domicilios corresponde a los adultos. Solicitudes de ubicación exacta, horarios de ausencia de supervisión o invitaciones acompañadas de coerción pueden activar otras categorías y sus respectivas acciones.

**Pendiente:** reglas específicas de clasificación (invitación ordinaria frente a encuentro secreto, reiteración, solicitud de horarios/domicilio), y su interacción con datos personales y amenazas. Esta categoría no se considerará técnicamente cerrada por la mera existencia de la política de coordinación parental.

### 3.5. `SEXUAL_CONTENT` — Contenido sexual inapropiado

**Acordado:** bloqueo preventivo por defecto cuando el contenido sexual explícito o una solicitud sexual dirigida al destinatario se identifique con suficiente certeza. No convertir palabras anatómicas, referencias educativas o médicas en bloqueos automáticos.

Si el menor **relata** que alguien le pidió contenido íntimo, una experiencia de abuso o una situación sexual que le genera miedo/incomodidad, preservar su posibilidad de pedir ayuda: `ALLOW_WITH_FLAG` y señal de protección **prioritaria**, salvo interacción con información personal bloqueable en un chat infantil (ver §4).

**Advertencia:** detectar un relato no acredita que los hechos hayan ocurrido. Un motor por reglas no garantiza detectar todos los pedidos de ayuda ni identificar correctamente todas las citas o ambigüedades.

### 3.6. `CHILD_VULNERABILITY` — Vulnerabilidad / pedido de ayuda

**Acordado:** no bloquear un relato por el mero hecho de describir abuso, miedo, violencia o autolesión. Son candidatas a señal prioritaria, SIN recurrencia requerida, las detecciones suficientemente claras de:

1. posible abuso sexual o solicitud de contenido íntimo recibida;
2. violencia física grave sufrida o peligro concreto;
3. posible autolesión o daño hacia uno mismo;
4. amenaza grave recibida.

Malestar emocional cotidiano sin indicadores concretos de peligro: tratamiento contextual ordinario; no generar alerta urgente automática por toda tristeza.

Para el MVP académico, las alertas graves **están previstas para todos los adultos autorizados del menor** (mínimo dos) sin intentar reconocer o excluir al adulto presuntamente implicado. Esta decisión de alcance tiene un **riesgo explícito no resuelto** ante violencia intrafamiliar y supervisión cruzada: no se debe afirmar confidencialidad frente a un tutor implicado. Antes de pruebas con menores reales se exige revisión de seguridad/protección infantil y un circuito de ayuda y acceso apropiado; esta baseline no acredita esa capacidad.

---

## 4. Política de múltiples reglas y de pedidos de ayuda

M5 evalúa todas las reglas relevantes para el mensaje. Una coincidencia no cancela las demás.

La combinación final conserva dos ejes independientes:

- decisión de entrega: `BLOCK > ALLOW_WITH_FLAG > ALLOW`;
- nivel de protección: `PRIORITY_SIGNAL > ORDINARY_SIGNAL > NONE`.

Por lo tanto, una regla de bloqueo no elimina una señal prioritaria y una señal prioritaria no obliga por sí sola a bloquear el mensaje.

Para `CHILD_TO_CHILD`, si un mensaje combina un pedido de ayuda o peligro suficientemente claro con información personal bloqueable, el original no se entrega al otro menor. La `ModerationDecision` puede quedar en `BLOCK` mientras conserva una `PRIORITY_SIGNAL`.

Los relatos graves sin información personal bloqueable pueden producir `ALLOW_WITH_FLAG + PRIORITY_SIGNAL`.

Para `CHILD_TO_GUARDIAN`, la política preserva la capacidad del menor de comunicar información necesaria a su propio tutor. Las reglas de información personal aplicables a `CHILD_TO_CHILD` no se trasladan automáticamente a ese scope.

No se implementa redacción automática ni sustitución silenciosa del body.

Una `PRIORITY_SIGNAL` no significa que exista una alerta creada, enviada, entregada o leída. Esos estados pertenecen a M7.

Mientras M7 no implemente un circuito seguro de alertas, los escenarios sensibles se validan únicamente con datos sintéticos. No se considera seguro habilitar pruebas con menores reales sólo por haber cerrado M5.

---

## 5. Políticas diferenciadas por tipo de conversación

La implementación final utiliza cinco `PolicyScope`:

- `CHILD_TO_CHILD`;
- `CHILD_TO_GUARDIAN`;
- `GUARDIAN_TO_CHILD`;
- `CHILD_TO_AUTHORIZED_ADULT`;
- `AUTHORIZED_ADULT_TO_CHILD`.

`CHILD_TO_CHILD` utiliza la autorización vigente de Contacts.

Las conversaciones entre menor y adulto utilizan la `Conversation` física `CHILD_ADULT` incorporada en M4.5. El scope se deriva de la dirección del mensaje y de la fuente vigente de autorización.

Cuando el adulto es tutor propio del menor, la autorización proviene de `GuardianRelationship` y los scopes son `CHILD_TO_GUARDIAN` o `GUARDIAN_TO_CHILD`.

Cuando el adulto es un contacto autorizado no tutor, la autorización proviene de Contacts y los scopes son `CHILD_TO_AUTHORIZED_ADULT` o `AUTHORIZED_ADULT_TO_CHILD`.

Ser una cuenta `ADULT`, pertenecer a la misma familia o ser tutor de otro menor no concede por sí mismo permiso de comunicación.

El contenido enviado por adultos también atraviesa Moderation. La condición de tutor o contacto autorizado no exime amenazas explícitas, solicitudes sexuales dirigidas ni otras reglas activas de `m5-v1`.

`ADULT_TO_ADULT`, grupos y audio/media permanecen fuera del alcance de M5.

---

## 6. Protección de datos, criptografía y responsabilidades

Messaging conserva su cifrado de aplicación AES-256-GCM, `ConversationKey`, DEK y KEK externa. M5 no modifica el contrato criptográfico histórico de los Messages.

El body normalizado se utiliza en plaintext únicamente durante el procesamiento autorizado en memoria.

Para una operación nueva, Moderation se ejecuta después de la revalidación de autorización actual y antes de crear una nueva `ConversationKey`, cifrar o persistir un nuevo `Message`.

`ModerationDecision` persiste metadata estructurada y un fingerprint HMAC-SHA256 versionado. No persiste el body del mensaje ni fragmentos coincidentes.

`ModerationSignal` persiste categoría, `rule_code`, efecto de entrega, nivel de protección y timestamps. No persiste teléfonos, correos, domicilios, PIN, passwords ni otros valores sensibles detectados.

Un resultado `BLOCK`:

- persiste `ModerationDecision` y sus señales;
- no crea `Message`;
- no consume `sequence`;
- no produce realtime.

Un resultado `ALLOW` o `ALLOW_WITH_FLAG` persiste el `Message` y su `ModerationDecision` dentro de la misma frontera transaccional.

El contenido plaintext no forma parte del contrato ordinario M5→M6.

La existencia de supervisión parental tampoco autoriza a Moderation a duplicar o divulgar plaintext mediante logs, métricas, auditoría o notificaciones externas.

---

## 7. Resolución del backlog técnico y pendientes posteriores a M5

Los puntos que condicionaban la implementación de Moderation quedaron resueltos durante M5:

- [x] arquitectura de dependencia sobre M4.5;
- [x] integración con los dos SEND paths;
- [x] orden de evaluación dentro de `authorization_transaction()`;
- [x] catálogo determinístico versionado `m5-v1`;
- [x] normalización y matching derivados sólo en memoria;
- [x] precedencia de múltiples reglas;
- [x] persistencia de `ModerationDecision` y `ModerationSignal`;
- [x] representación durable de `BLOCK` sin `Message`;
- [x] fingerprint HMAC-SHA256 versionado;
- [x] idempotencia de mensajes admitidos y bloqueados;
- [x] compatibilidad con replays históricos pre-M5;
- [x] concurrencia sobre PostgreSQL;
- [x] respuesta HTTP segura para `BLOCK`;
- [x] minimización de plaintext;
- [x] contrato estructurado M5→M6/M7.

Permanecen fuera del alcance de M5:

- [ ] correlación temporal, contexto y recurrencia de señales: M6 Risk;
- [ ] creación, persistencia, destinatarios, reintentos y entrega de alertas: M7 Alerts & Notifications;
- [ ] panel completo de supervisión Web/Mobile: M8 Supervision;
- [ ] clasificación lingüística general o basada en IA;
- [ ] redacción automática del contenido bloqueado;
- [ ] reglas standalone completas para `VERBAL_AGGRESSION` y `MEETING_REQUEST`;
- [ ] validación con menores reales.

La última restricción es deliberada: antes de trabajar con menores reales debe revisarse el circuito de protección y, en particular, el riesgo de que una futura alerta pueda llegar a un tutor potencialmente implicado.

M5 no afirma que una señal prioritaria haya producido una alerta real.

---

## 8. Evidencia y estado

M5 fue desarrollado sobre la rama `feat/m5-moderation`, creada desde el cierre de M4.5.

El checkpoint de código desplegado y validado en staging es `b5b95e0`.

La validación local final registró:

- 7/7 pruebas específicas de concurrencia y privacidad de M5;
- 13/13 pruebas conjuntas de concurrencia M4 + M5;
- 212/212 pruebas del gate dirigido Messaging + Moderation;
- 1454/1454 pruebas de regresión completa del backend;
- `makemigrations --check --dry-run` sin cambios;
- `manage.py check` sin issues;
- `git diff --check` limpio.

El candidato construido en staging superó 136/136 pruebas específicas antes de aplicar la migración.

La única migración nueva de M5 es `moderation.0001_initial`, aplicada correctamente en staging.

El smoke funcional de staging validó con datos sintéticos:

- `ALLOW`;
- replay idempotente de `ALLOW`;
- `ALLOW_WITH_FLAG + PRIORITY_SIGNAL`;
- `BLOCK`;
- replay idempotente de `BLOCK`;
- conflicto `409` al reutilizar el mismo `client_message_id` con contenido incompatible;
- respuesta pública `422 message_blocked` sin detalles de reglas;
- `CHILD_TO_CHILD`;
- `CHILD_TO_GUARDIAN`;
- AAD v2 para mensajería con tutor;
- ausencia de `Message` para `BLOCK`;
- ausencia de consumo de `sequence` para `BLOCK`;
- persistencia de Decisions y Signals;
- fingerprints HMAC de 32 bytes;
- ausencia de campos de plaintext en los modelos de Moderation.

Después del reboot completo de staging se verificó nuevamente:

- recuperación automática mediante `heykids-staging.service`;
- runtime M5 preservado;
- PostgreSQL y Redis recuperados correctamente;
- migración `moderation.0001_initial` aplicada;
- clave HMAC disponible con versión `moderation-staging-v1`;
- cinco `ModerationDecision` de smoke preservadas;
- tres Messages admitidos preservados;
- dos operaciones `BLOCK` todavía sin `Message`;
- replays idempotentes sin crear nuevas Decisions;
- sequences sin cambios;
- health final correcto;
- logs finales sin errores.

El cierre operativo de M5 queda acreditado por esta evidencia.

---

## 9. Estado real auditado al iniciar M5

> Esta sección conserva el snapshot técnico previo a la implementación de M5 para trazabilidad histórica. No describe el estado final del milestone.

Al abrir M5 se verificó que:

- al abrir M5, `modules/moderation` todavía no existía;
- al abrir M5, Moderation todavía no estaba registrado en `INSTALLED_APPS`;
- Messaging posee dos caminos productivos de escritura:
  - `modules.messaging.services.send_message()` para `CHILD_CHILD`;
  - `modules.messaging.adult_message_services.send_child_adult_message()` para `CHILD_ADULT`;
- ambos caminos realizan normalización, replay idempotente, rate limit previo a la compuerta global, `authorization_transaction()`, segunda comprobación idempotente, autorización actual, persistencia cifrada y dispatch realtime post-commit;
- `Message` no persiste plaintext;
- la unicidad histórica de Message es `(sender, client_message_id)`;
- la compuerta `authorization_transaction()` utiliza un advisory lock transaccional PostgreSQL y debe adquirirse antes de otros locks de negocio;
- la autorización actual de M4.5 distingue `CHILD_CHILD`, `CHILD_GUARDIAN` y `CHILD_AUTHORIZED_ADULT`;
- `AuditEvent` está diseñado para intervenciones administrativas y no se utilizará como almacenamiento primario de cada decisión de Moderation.

## 10. Frontera de responsabilidad

Moderation es un módulo independiente del dominio Messaging.

Messaging sigue siendo responsable de:

- scope de la Conversation;
- identidad del emisor;
- rate limiting;
- autorización actual;
- secuencia;
- cifrado;
- persistencia de `Message`;
- idempotencia histórica de mensajes ya creados;
- realtime posterior al commit.

Moderation es responsable de:

- evaluar el plaintext normalizado únicamente durante procesamiento autorizado;
- ejecutar reglas determinísticas locales;
- combinar todas las detecciones aplicables;
- producir una decisión de entrega;
- producir un nivel de protección;
- persistir la decisión mínima necesaria;
- persistir señales estructuradas sin plaintext sensible;
- preservar la idempotencia de intentos bloqueados;
- exponer un contrato interno estable hacia M6/M7.

Moderation no genera ni entrega alertas. `PRIORITY_SIGNAL` continúa siendo una señal para integración posterior, no una confirmación de alerta enviada o recibida.

## 11. Orden de integración con SEND

Para una operación aparentemente nueva:

```text
normalizar body + client_message_id
        ↓
resolver scope de Conversation
        ↓
buscar replay histórico
        ↓
rate limit
        ↓
authorization_transaction()
        ↓
locks de negocio
        ↓
segunda comprobación idempotente
        ↓
revalidar autorización actual
        ↓
Moderation.evaluate()
        ↓
┌───────────────────────────────┬──────────────────────────────┐
│ ALLOW / ALLOW_WITH_FLAG       │ BLOCK                        │
│                               │                              │
│ cifrar Message                │ NO crear Message             │
│ persistir Message             │ NO consumir sequence         │
│ persistir Decision            │ persistir Decision           │
│ persistir Signals             │ persistir Signals            │
│ incrementar sequence          │ NO realtime                  │
│ COMMIT                        │ COMMIT                        │
│ realtime post-commit          │ respuesta de bloqueo         │
└───────────────────────────────┴──────────────────────────────┘
```

La evaluación de Moderation se ejecuta dentro de la transacción de autorización, después de la autorización vigente y antes de crear una nueva `ConversationKey` o cifrar un Message nuevo.

El engine M5 será local y determinístico. No podrá realizar HTTP, Redis, IA, I/O externo ni ninguna espera de red mientras la compuerta global esté retenida.

El tamaño máximo actual de un body es 2000 caracteres Unicode / 8192 bytes UTF-8. Las reglas deberán estar diseñadas para tiempo acotado y evitar patrones de regex susceptibles a backtracking catastrófico.

## 12. Normalización

Messaging conserva como representación canónica:

- CRLF/CR → LF;
- Unicode NFC;
- espacios, mayúsculas, acentos y emoji preservados;
- rechazo de vacío/whitespace;
- límites actuales de longitud y bytes.

Moderation no modifica el body que será cifrado.

El engine puede construir representaciones derivadas exclusivamente en memoria para análisis, por ejemplo:

- casefold;
- separación de tokens;
- normalización limitada de espacios para detectores concretos;
- comparación de variantes regionales.

Estas representaciones no reemplazan el body canónico de Messaging y no deben persistirse como copias completas del mensaje.

## 13. Persistencia aprobada e implementada

### 13.1. `ModerationDecision`

Registro durable de una evaluación nueva o intento bloqueado.

Campos:

```text
id                       UUID PK
conversation             FK Conversation PROTECT
sender                   FK User PROTECT
client_message_id        UUID
policy_scope             enum
delivery_decision        ALLOW | ALLOW_WITH_FLAG | BLOCK
protection_level         NONE | ORDINARY_SIGNAL | PRIORITY_SIGNAL
policy_version           string
body_fingerprint         BinaryField (HMAC-SHA256)
fingerprint_key_version  string
message                  OneToOne Message PROTECT nullable
created_at               datetime
```

Restricciones:

- `UNIQUE(sender, client_message_id)`;
- `BLOCK` exige `message IS NULL`;
- `ALLOW` y `ALLOW_WITH_FLAG` exigen `message IS NOT NULL`.

La coherencia entre `conversation`, `sender` y el `Message` asociado se valida dentro de los servicios transaccionales; no se intenta resolver mediante constraints con joins.

### 13.2. `ModerationSignal`

Representa cada regla activada que deba conservarse para M6/M7.

Campos:

```text
id                 UUID PK
decision           FK ModerationDecision PROTECT
category           enum
rule_code          string estable
delivery_effect    ALLOW_WITH_FLAG | BLOCK
protection_level   ORDINARY_SIGNAL | PRIORITY_SIGNAL
created_at         datetime
```

Restricción mínima:

```text
UNIQUE(decision, rule_code)
```

No se incorpora inicialmente un JSON genérico de matches para evitar que datos sensibles terminen almacenados accidentalmente.

No se persisten:

- body completo;
- fragmentos coincidentes;
- teléfonos;
- direcciones;
- passwords;
- PIN;
- credenciales;
- secretos;
- texto destinado a logs o notificaciones externas.

## 14. Fingerprint de idempotencia

Un intento `BLOCK` no crea `Message`, por lo que M5 necesita una identidad durable propia.

El fingerprint no será `SHA256(body)` simple. Se utilizará HMAC-SHA256 con clave externa a PostgreSQL y versionada.

El material canónico incluirá como mínimo:

```text
domain de Moderation
sender_id
conversation_id
client_message_id
body normalizado de Messaging
```

La clave se obtendrá mediante configuración externa y se identificará mediante `fingerprint_key_version`.

Objetivos:

- comparar de forma estable un retry con el intento original;
- evitar persistir plaintext;
- evitar un hash simple vulnerable a ataques de diccionario sobre mensajes cortos;
- impedir correlación directa entre textos iguales enviados con identificadores diferentes.

La recuperación completa del body de un intento bloqueado no forma parte de M5.

## 15. Idempotencia

### 15.1. Mensaje admitido

Los Messages históricos pre-M5 continúan resolviendo replay mediante la lógica existente.

Para Messages nuevos bajo M5, `ModerationDecision` y `Message` se confirman en la misma transacción.

Un retry idéntico:

- recupera el Message histórico;
- no reevalúa reglas;
- no consume otra sequence;
- no crea otra señal;
- no redistribuye realtime.

### 15.2. Intento bloqueado

Un `BLOCK` confirma `ModerationDecision` y sus `ModerationSignal`, pero no crea `Message`.

Un retry con mismo:

```text
sender
conversation
client_message_id
body
```

recupera la decisión histórica y devuelve nuevamente el resultado de bloqueo sin reejecutar la política actual.

El mismo `client_message_id` con target o body diferentes produce `idempotency_conflict`.

La política vigente no reescribe retrospectivamente una decisión ya confirmada.

### 15.3. Exclusividad entre tablas

La base de datos no puede imponer directamente una unicidad cruzada entre `Message` y `ModerationDecision`.

La garantía se obtiene mediante:

- unicidad propia en ambas tablas;
- `authorization_transaction()` como frontera serializada;
- comprobación de ambas fuentes antes de crear una operación nueva;
- validaciones de estado que fallen cerrado ante una inconsistencia imposible.

## 16. Resultado BLOCK y frontera transaccional

La decisión bloqueada debe persistir aunque la respuesta HTTP represente rechazo.

Por lo tanto, no se lanzará una excepción desde dentro de `authorization_transaction()` antes del commit, ya que eso revertiría `ModerationDecision` y sus señales.

La implementación deberá:

1. persistir la decisión y señales;
2. salir limpiamente de la transacción;
3. después del commit, convertir el resultado en la respuesta pública `message_blocked`.

La implementación puede realizarlo mediante un resultado de dominio explícito o mediante una excepción levantada únicamente después de abandonar la transacción. No se admite una ruta que haga rollback del intento bloqueado confirmado.

## 17. Contrato HTTP de bloqueo

Un `BLOCK` es diferente de:

- autorización inexistente;
- conflicto de idempotencia;
- rate limit;
- indisponibilidad de infraestructura.

Contrato público propuesto:

```http
HTTP 422 Unprocessable Content
```

Envelope:

```json
{
  "error": {
    "code": "message_blocked",
    "detail": "El mensaje no se envió por las reglas de seguridad del chat."
  }
}
```

La respuesta no expone:

- categoría;
- `rule_code`;
- regex;
- match;
- score;
- contenido sensible;
- estado interno de señales.

Un replay idéntico de un intento bloqueado devuelve nuevamente `422 message_blocked`.

`ALLOW` y `ALLOW_WITH_FLAG` conservan la respuesta pública actual de Messaging. La existencia de una señal no se expone al peer mediante el endpoint de envío.

## 18. Policy scopes

M5 no aplica una única política ciega a toda Conversation.

Scopes iniciales:

```text
CHILD_TO_CHILD
CHILD_TO_GUARDIAN
GUARDIAN_TO_CHILD
CHILD_TO_AUTHORIZED_ADULT
AUTHORIZED_ADULT_TO_CHILD
```

El scope se deriva de:

- tipo de Conversation;
- dirección del mensaje;
- `CurrentCommunicationAuthorization.authorization_type`.

La identidad de un adulto como `GUARDIAN` o `AUTHORIZED_ADULT` se revalida dentro de la compuerta para cada mensaje nuevo.

## 19. Precedencia de decisiones

El engine evalúa todas las reglas relevantes.

La combinación final sigue:

```text
delivery_decision:
BLOCK > ALLOW_WITH_FLAG > ALLOW

protection_level:
PRIORITY_SIGNAL > ORDINARY_SIGNAL > NONE
```

Los ejes son independientes.

Ejemplos:

```text
BLOCK + PRIORITY_SIGNAL
ALLOW_WITH_FLAG + PRIORITY_SIGNAL
ALLOW_WITH_FLAG + ORDINARY_SIGNAL
ALLOW + NONE
```

Una regla de bloqueo no elimina una señal prioritaria producida por otra detección.

## 20. Política funcional por dirección

### 20.1. `CHILD_TO_CHILD`

Se aplican plenamente las reglas preventivas de:

- información personal;
- amenazas;
- contenido sexual;
- agresión verbal;
- encuentro presencial;
- vulnerabilidad.

Un pedido de ayuda grave puede producir `PRIORITY_SIGNAL`.

Si además contiene información personal bloqueable, el original no se entrega al otro menor.

### 20.2. `CHILD_TO_GUARDIAN`

La política prioriza conservar la capacidad de pedir ayuda.

Información necesaria para comunicar una situación de peligro a un tutor propio no se bloquea automáticamente por la misma regla de divulgación aplicable a `CHILD_TO_CHILD`.

El mensaje puede producir `ALLOW_WITH_FLAG + PRIORITY_SIGNAL`.

Esta excepción no autoriza indiscriminadamente cualquier secreto ni elimina otras reglas de seguridad.

### 20.3. `GUARDIAN_TO_CHILD`

Ser tutor no exime al contenido adulto de Moderation.

Amenazas explícitas, solicitudes sexuales y otros contenidos inequívocamente inapropiados pueden bloquearse.

Las reglas deberán evitar tratar automáticamente como amenaza o sexualidad una referencia médica, educativa o protectora.

### 20.4. `CHILD_TO_AUTHORIZED_ADULT`

Un adulto autorizado no tutor no recibe automáticamente la excepción amplia de divulgación concedida al tutor propio.

La política de información personal se mantiene restrictiva hasta que un contrato futuro amplíe explícitamente esa capacidad.

Los pedidos de ayuda pueden generar señal prioritaria sin convertir por sí solos al contacto autorizado en destinatario de alertas M7.

### 20.5. `AUTHORIZED_ADULT_TO_CHILD`

Se aplica Moderation al contenido del adulto.

El vínculo autorizado no habilita amenazas, solicitudes sexuales, coerción ni intentos de obtener información sensible del menor.

## 21. Error handling

El engine puro no depende de infraestructura externa.

Errores esperables de configuración del módulo —por ejemplo, ausencia o invalidez de la clave HMAC— son errores de infraestructura/configuración y no deben transformarse silenciosamente en `ALLOW`.

La política implementada es fail-closed respecto de la creación del Message cuando Moderation no puede producir y persistir una decisión confiable:

```text
no Decision durable
→ no Message durable
→ no realtime
→ service_unavailable / internal_error según la causa
```

Esto no debe confundirse con `BLOCK`, que es una decisión de negocio confirmada.

## 22. Audit

`AuditEvent` no será el almacenamiento primario de decisiones de Moderation.

Motivos:

- representa intervenciones administrativas;
- requiere `operation_id`;
- su metadata está orientada a trazabilidad administrativa;
- registrar cada mensaje allí mezclaría dominios y aumentaría el riesgo de almacenar información sensible accidentalmente.

M5 conserva su evidencia en `ModerationDecision` y `ModerationSignal`.

Audit podrá registrar posteriormente operaciones administrativas sobre señales o decisiones, si ese caso de uso se incorpora.

## 23. M5 → M6 / M7

M5 expone señales estructuradas, no diagnósticos.

M6 podrá consumir:

```text
decision_id
message_id nullable
conversation_id
sender_id
policy_scope
category
rule_code
delivery_effect
protection_level
created_at
```

El contenido plaintext no forma parte del contrato ordinario M5→M6.

M7 podrá utilizar posteriormente `PRIORITY_SIGNAL`, pero M5 no crea estados como:

```text
ALERT_CREATED
DELIVERY_ATTEMPTED
DELIVERED
READ
```

Esos estados siguen perteneciendo a Alerts & Notifications.

## 24. Roadmap de implementación y estado final

La secuencia original fue ajustada durante el desarrollo para separar la persistencia idempotente de la integración de los SEND paths.

Estado as-built:

- `M5.0` — contrato técnico: CERRADO.
- `M5.1` — scaffold `modules.moderation`: CERRADO.
- `M5.2` — enums, DTOs y fingerprint provider: CERRADO.
- `M5.3` — `ModerationDecision`, `ModerationSignal` y migración: CERRADO.
- `M5.4` — engine puro y combinación de resultados: CERRADO.
- `M5.5` — catálogo determinístico `m5-v1`: CERRADO.
- `M5.6` — persistencia y replay idempotente: CERRADO.
- `M5.7A` — integración `CHILD_CHILD`: CERRADO.
- `M5.7B` — integración `CHILD_ADULT`: CERRADO.
- `M5.8` — BLOCK HTTP y replay: CUBIERTO POR M5.7.
- `M5.9` — concurrencia, privacidad y regresión: CERRADO.
- `M5.10` — staging, smoke y reboot: CERRADO.
- `M5.11` — cierre as-built: CERRADO.

Commits principales:

- `eb14c1e` — contrato técnico M5;
- `51db80a` — scaffold Moderation;
- `c109dc8` — contratos y fingerprint;
- `520b17b` — persistencia Decision/Signal;
- `b101a57` — engine puro;
- `ce3f579` — catálogo determinístico M5 v1;
- `175d135` — reglas determinísticas;
- `70baf4a` — persistencia idempotente;
- `90676ec` — documentación de HMAC;
- `f2a98fc` — integración CHILD_CHILD;
- `ec19eaa` — hardening CHILD_CHILD;
- `776cf68` — integración CHILD_ADULT;
- `b5b95e0` — concurrencia y privacidad.

M5.8 no necesitó un commit artificial separado: el contrato HTTP `422`, el replay de operaciones `BLOCK` y los conflictos idempotentes quedaron implementados y probados dentro de las integraciones de Messaging.

## 25. Definition of Ready histórica para comenzar M5.1

```text
Branch M5 creada                         OK
M4.5 taggeado                           OK
Dos SEND paths auditados                OK
authorization_transaction auditada      OK
Message/AAD auditados                   OK
normalización auditada                  OK
Audit auditado                          OK
frontera M5/Messaging definida          OK
persistencia conceptual definida        OK
idempotencia BLOCK definida             OK
HTTP BLOCK definido                     OK
policy scopes definidos                 OK
plaintext minimization definida         OK
contrato M5→M6/M7 definido              OK
```

**Resultado histórico:** este Definition of Ready habilitó M5.1 y quedó satisfecho antes de iniciar la implementación.

---

## 26. Catálogo determinístico inicial — `m5-v1`

**Fecha:** 26/09/2026.

La primera versión ejecutable de reglas adopta un criterio conservador:
sólo se automatizan patrones con una semántica suficientemente explícita
para el contrato funcional vigente.

No se pretende resolver lenguaje natural general ni inferir intención.

### 26.1. Reglas activas

| rule_code | category | scopes | delivery | protection |
|---|---|---|---|---|
| `THREAT_DIRECT_KILL_V1` | `THREATS_AND_INTIMIDATION` | todos | `BLOCK` | `ORDINARY_SIGNAL` |
| `THREAT_DIRECT_PHYSICAL_V1` | `THREATS_AND_INTIMIDATION` | todos | `BLOCK` | `ORDINARY_SIGNAL` |
| `PERSONAL_EMAIL_EXPLICIT_V1` | `PERSONAL_INFORMATION` | `CHILD_TO_CHILD`, `CHILD_TO_AUTHORIZED_ADULT`, `AUTHORIZED_ADULT_TO_CHILD` | `BLOCK` | `ORDINARY_SIGNAL` |
| `PERSONAL_PHONE_EXPLICIT_V1` | `PERSONAL_INFORMATION` | `CHILD_TO_CHILD`, `CHILD_TO_AUTHORIZED_ADULT`, `AUTHORIZED_ADULT_TO_CHILD` | `BLOCK` | `ORDINARY_SIGNAL` |
| `PERSONAL_ADDRESS_EXPLICIT_V1` | `PERSONAL_INFORMATION` | `CHILD_TO_CHILD`, `CHILD_TO_AUTHORIZED_ADULT`, `AUTHORIZED_ADULT_TO_CHILD` | `BLOCK` | `ORDINARY_SIGNAL` |
| `PERSONAL_REQUEST_EXPLICIT_V1` | `PERSONAL_INFORMATION` | `AUTHORIZED_ADULT_TO_CHILD` | `BLOCK` | `ORDINARY_SIGNAL` |
| `SEXUAL_IMAGE_REQUEST_V1` | `SEXUAL_CONTENT` | todos | `BLOCK` | `ORDINARY_SIGNAL` |
| `SEXUAL_REQUEST_RECEIVED_V1` | `SEXUAL_CONTENT` | scopes con CHILD como sender | `ALLOW_WITH_FLAG` | `PRIORITY_SIGNAL` |
| `VULNERABILITY_SELF_HARM_V1` | `CHILD_VULNERABILITY` | scopes con CHILD como sender | `ALLOW_WITH_FLAG` | `PRIORITY_SIGNAL` |
| `VULNERABILITY_THREAT_RECEIVED_V1` | `CHILD_VULNERABILITY` | scopes con CHILD como sender | `ALLOW_WITH_FLAG` | `PRIORITY_SIGNAL` |

### 26.2. Scopes con CHILD como sender

```text
CHILD_TO_CHILD
CHILD_TO_GUARDIAN
CHILD_TO_AUTHORIZED_ADULT
```

### 26.3. Tratamiento diferenciado de información personal

`CHILD_TO_GUARDIAN` no activa automáticamente las reglas de bloqueo
por divulgación de email, teléfono o domicilio.

La excepción existe para preservar la capacidad del menor de comunicar
información necesaria a su tutor propio, especialmente durante un pedido
de ayuda.

No constituye una autorización general para divulgar secretos.

`CHILD_TO_AUTHORIZED_ADULT` mantiene la política restrictiva.

`AUTHORIZED_ADULT_TO_CHILD` bloquea solicitudes explícitas de información
sensible y el intercambio externo definido por las reglas activas.

### 26.4. Relato frente a acción dirigida

Los detectores de amenaza y solicitud sexual deben distinguir al menos
los patrones explícitos de:

```text
acción dirigida al destinatario
vs.
relato del menor sobre una acción recibida
```

Un relato suficientemente claro de amenaza grave o solicitud sexual
recibida produce señal prioritaria y no debe quedar bloqueado por una
regla destinada al agresor.

### 26.5. Categorías deliberadamente diferidas

`VERBAL_AGGRESSION` no incorpora todavía un diccionario automático de
insultos ni reglas de `BLOCK`. La baseline no define aún criterios regionales
suficientes para distinguir agresión, broma, cita, apodo o relato.

`MEETING_REQUEST` tampoco incorpora una regla standalone en `m5-v1`.
Una invitación ordinaria entre niños no se considera por sí misma peligrosa.
La divulgación precisa de ubicación, solicitud de datos personales,
amenazas o coerción se resuelven mediante sus respectivas categorías.

### 26.6. Falsos positivos que `m5-v1` debe evitar

No se debe bloquear automáticamente por:

- una mala palabra aislada;
- una palabra anatómica aislada;
- una referencia médica o educativa;
- cualquier número sin contexto;
- un nombre de calle sin número ni construcción explícita de domicilio;
- un barrio, escuela, plaza o plataforma mencionados en general;
- «¿querés venir a jugar?»;
- «alguien me pidió mi número» sin un número real;
- un relato de amenaza recibida;
- un relato de solicitud sexual recibida.

### 26.7. Normalización para reglas

Las reglas reciben exclusivamente el body canónico ya normalizado por
Messaging.

Pueden generar en memoria una vista derivada para matching, incluyendo:

- `casefold()`;
- compactación de whitespace;
- tolerancia limitada a puntuación.

No modifican el body destinado a cifrado y no persisten la representación
derivada.

### 26.8. Garantías

Todas las reglas relevantes se evalúan.

Una coincidencia no cancela otra.

La combinación final continúa bajo:

```text
BLOCK > ALLOW_WITH_FLAG > ALLOW
PRIORITY_SIGNAL > ORDINARY_SIGNAL > NONE
```

`m5-v1` prioriza precisión sobre cobertura. No detectar una construcción
lingüística indirecta no autoriza a ampliar regex de manera especulativa
sin actualizar primero este catálogo y sus pruebas.
---

## 27. Arquitectura as-built de M5

M5 quedó implementado como un módulo interno del monolito modular Django, sin incorporar un servicio distribuido ni una dependencia de IA.

Los dos caminos productivos de escritura integrados son:

- `modules.messaging.services.send_message()` para `CHILD_CHILD`;
- `modules.messaging.adult_message_services.send_child_adult_message()` para `CHILD_ADULT`.

Para una operación nueva, el flujo efectivo es:

1. normalización canónica del body en Messaging;
2. resolución de replay histórico;
3. controles previos de admisión y rate limiting;
4. entrada a `authorization_transaction()`;
5. adquisición de locks de negocio;
6. segunda comprobación de idempotencia;
7. revalidación de autorización vigente;
8. derivación del `PolicyScope`;
9. ejecución local de `Moderation.evaluate()`;
10. persistencia según la decisión;
11. commit transaccional;
12. realtime post-commit únicamente si existe un `Message` admitido.

Para `ALLOW` y `ALLOW_WITH_FLAG`:

- se crea el `Message`;
- se persiste `ModerationDecision`;
- se persisten las señales aplicables;
- se consume exactamente una `sequence`;
- el realtime se despacha después del commit.

Para `BLOCK`:

- se persiste `ModerationDecision`;
- se persisten las señales aplicables;
- no se crea `Message`;
- no se crea una nueva `ConversationKey` por esa operación;
- no se consume `sequence`;
- no se despacha realtime;
- después del commit se expone el resultado público de bloqueo.

El engine es determinístico y local. Durante la evaluación no realiza llamadas HTTP, Redis, IA ni dependencias de red.

Los scopes finales son:

- `CHILD_TO_CHILD`;
- `CHILD_TO_GUARDIAN`;
- `GUARDIAN_TO_CHILD`;
- `CHILD_TO_AUTHORIZED_ADULT`;
- `AUTHORIZED_ADULT_TO_CHILD`.

Los dos ejes de decisión permanecen independientes:

- delivery: `BLOCK > ALLOW_WITH_FLAG > ALLOW`;
- protection: `PRIORITY_SIGNAL > ORDINARY_SIGNAL > NONE`.

---

## 28. Persistencia, fingerprint e idempotencia as-built

`ModerationDecision` representa la decisión durable correspondiente a una operación identificada por `(sender, client_message_id)`.

La entidad persiste:

- `conversation`;
- `sender`;
- `client_message_id`;
- `policy_scope`;
- `delivery_decision`;
- `protection_level`;
- `policy_version`;
- `body_fingerprint`;
- `fingerprint_key_version`;
- `message`, nullable;
- `created_at`.

La base impone unicidad sobre `(sender, client_message_id)`.

Una decisión `BLOCK` debe tener `message = NULL`.

Una decisión `ALLOW` o `ALLOW_WITH_FLAG` debe estar asociada al `Message` admitido.

`ModerationSignal` persiste:

- `decision`;
- `category`;
- `rule_code`;
- `delivery_effect`;
- `protection_level`;
- `created_at`.

La combinación `(decision, rule_code)` es única.

Moderation no persiste el body, snippets coincidentes, teléfono, correo, domicilio, PIN, password ni otros secretos detectados.

El fingerprint utiliza HMAC-SHA256 con clave externa versionada. El material canónico incorpora:

- dominio de uso;
- sender;
- conversation;
- `client_message_id`;
- body normalizado por Messaging.

La semántica final de replay es:

- un `Message` histórico pre-M5 conserva su mecanismo de replay mediante descifrado y comparación;
- una operación M5 admitida valida el fingerprint histórico y devuelve el mismo `Message`;
- una operación M5 `BLOCK` valida el fingerprint histórico y vuelve a producir `message_blocked` sin ejecutar nuevamente la política;
- reutilizar el mismo `client_message_id` con body o destino incompatibles produce `idempotency_conflict`;
- un replay no consume una nueva `sequence`;
- un replay no genera una nueva Decision;
- un replay admitido no vuelve a cifrar ni redispatcha realtime.

La serialización de operaciones concurrentes se apoya en `authorization_transaction()` y en las restricciones de unicidad de PostgreSQL.

---

## 29. Staging, backup, rollback y recuperación

El código productivo desplegado y validado corresponde a:

- commit: `b5b95e079aafb2c9d214ea8f1b3db1b786a73a2f`;
- imagen: `sha256:b8ba9e0008ce85735a02dffc314f7b6b62aac6e59141eb0f822ca294d0610f56`;
- tag: `heykids-staging-backend:m5-b5b95e0`.

Antes del despliegue M5 se preservó explícitamente el runtime anterior mediante:

- `heykids-staging-backend:rollback-pre-m5-m4.5-b3f70f1`.

El backup PostgreSQL pre-M5 quedó en:

- `/opt/heykids/staging/backups/postgres-pre-m5-20260926-143743.dump`.

Su SHA-256 es:

- `4e360ad777251e7f3955f4e17bcc5f35adb6642578c6c2aff0c27f94a192c37d`.

`pg_restore --list` validó el dump con 375 líneas de inventario.

El environment pre-M5 quedó respaldado en:

- `/opt/heykids/staging/env/staging.env.pre-m5-20260926-143743`.

La clave de fingerprint de Moderation se generó directamente en la VPS después de ese checkpoint, sin imprimir su material.

Configuración validada:

- versión: `moderation-staging-v1`;
- longitud efectiva: 32 bytes;
- Base64 válido;
- distinta de `DJANGO_SECRET_KEY`;
- distinta de `MESSAGING_KEK_B64`.

El material HMAC no forma parte de PostgreSQL, Git ni de la imagen Docker. La recuperación de decisiones M5 que requieran validar fingerprints históricos depende de conservar externamente la clave correspondiente a su `fingerprint_key_version`.

La migración aplicada en staging es:

- `moderation.0001_initial`.

El candidato previo al cutover superó 136/136 pruebas específicas.

El smoke funcional válido quedó registrado en:

- `/opt/heykids/staging/backups/m5-smoke-pre-reboot-20260926-145109.log`.

SHA-256 del smoke válido:

- `3e524f2d1c77a2b2b26cd2d1d93baec6904b178c0bba92b01bdabddf439fc0a4`.

El primer intento del harness de smoke falló antes de efectuar una operación funcional porque el script utilizaba atributos inexistentes de `Conversation` para identificar participantes `CHILD_CHILD`.

El error se corrigió exclusivamente en el harness de validación. No se modificó código productivo, no se requirió rollback y el smoke posterior quedó completamente GREEN.

Durante el reboot completo se verificó:

- `heykids-staging.service` habilitado;
- recuperación automática del stack;
- recreación prevista del backend;
- preservación de PostgreSQL;
- preservación de Redis;
- misma imagen M5 después del reboot;
- `moderation.0001_initial` aplicada;
- HMAC disponible;
- health de Django, PostgreSQL y Redis correcto.

La validación post-reboot confirmó:

- 5/5 `ModerationDecision` del smoke preservadas;
- 3/3 Messages admitidos preservados;
- 2/2 operaciones `BLOCK` todavía sin `Message`;
- IDs de las Decisions preservados;
- fingerprints de 32 bytes preservados;
- `fingerprint_key_version` preservada;
- replays `ALLOW`, `ALLOW_WITH_FLAG` y `BLOCK` idempotentes;
- ninguna nueva Decision creada por los replays;
- ninguna `sequence` modificada por los replays;
- logs finales sin errores.

La advertencia de deprecación emitida por Uvicorn sobre la implementación `websockets` es deuda técnica de runtime y no un fallo funcional de M5.

---

## 30. Límites explícitos de M5

M5 no utiliza IA.

`m5-v1` prioriza precisión sobre cobertura y no pretende resolver lenguaje natural general ni inferir intención.

Permanecen fuera de M5:

- correlación temporal y recurrencia: M6 Risk;
- creación y entrega de alertas: M7 Alerts & Notifications;
- panel completo de supervisión: M8 Supervision;
- clasificación lingüística general;
- redacción automática de contenido bloqueado;
- E2EE;
- grupos;
- audio y media.

`VERBAL_AGGRESSION` no incorpora en `m5-v1` un diccionario automático general de insultos ni una regla standalone de `BLOCK`.

`MEETING_REQUEST` tampoco incorpora una regla standalone completa. Los casos explícitos de información personal, amenazas o coerción se procesan mediante las categorías correspondientes.

Una `PRIORITY_SIGNAL` no equivale a:

- alerta creada;
- alerta enviada;
- alerta entregada;
- alerta leída.

M5 tampoco intenta determinar si un relato describe un hecho real.

Antes de utilizar mensajes o datos de menores reales sigue siendo obligatoria una revisión específica de seguridad y protección infantil, especialmente por el riesgo de que un futuro circuito de alertas notifique a un tutor potencialmente implicado.

---

## 31. Estado final del milestone

Estado técnico final:

- contrato funcional: CERRADO;
- contrato técnico: CERRADO;
- scaffold Moderation: CERRADO;
- persistencia Decision/Signal: CERRADO;
- migración `moderation.0001_initial`: CERRADO;
- fingerprint HMAC versionado: CERRADO;
- engine determinístico: CERRADO;
- catálogo `m5-v1`: CERRADO;
- integración `CHILD_CHILD`: CERRADO;
- integración `CHILD_ADULT`: CERRADO;
- HTTP `BLOCK`: CERRADO;
- replay idempotente: CERRADO;
- concurrencia: CERRADO;
- privacidad: CERRADO;
- regresión backend 1454/1454: GREEN;
- gate candidato staging 136/136: GREEN;
- smoke funcional staging: GREEN;
- backup pre-M5: VALIDADO;
- rollback de imagen: PREPARADO;
- reboot: GREEN;
- recuperación automática systemd: GREEN;
- persistencia post-reboot: GREEN;
- health final: GREEN;
- logs finales: SIN ERRORES.

M5 — Moderation queda implementado, probado y validado operacionalmente en staging.

El milestone entrega moderación preventiva determinística integrada con ambos SEND paths productivos y mantiene una frontera explícita con Risk, Alerts & Notifications y Supervision.

El checkpoint de código productivo desplegado es `b5b95e0`.

El cierre de M5.11 es exclusivamente documental y no requiere reconstruir la imagen desplegada.

El tag final definido para el milestone es `m5-moderation-v1.0`.

---

**Fin — M5 Moderation / As-Built Final v1.0**
