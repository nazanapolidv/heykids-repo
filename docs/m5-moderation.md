# M5 — Moderation
## Baseline de decisiones funcionales y preguntas abiertas

**Proyecto:** HeyKids!

**Fecha de corte funcional original:** 19/09/2026.

**Fecha de actualización técnica M5.0:** 26/09/2026.

**Estado:** DISEÑO FUNCIONAL AVANZADO + CONTRATO TÉCNICO M5.0 DEFINIDO; implementación, migraciones, pruebas y staging de M5 aún no iniciados.

**Dependencia vigente:** M4.5 — Family Messaging & Dual Guardianship cerrado en backend y staging (`m4.5-family-messaging-v1.0`, `24d3a07`). El runtime validado de M4.5 corresponde al último commit de código `b3f70f1`; `24d3a07` agrega únicamente el cierre documental.

**Carácter:** documento evolutivo de requisitos y decisiones. Los ejemplos y las reglas propuestas NO son detectores ya aprobados ni garantías de clasificación correcta.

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

**Regla general:** evaluar todas las detecciones relevantes; no seleccionar la primera coincidencia. Una regla de observación no anula una regla de bloqueo. Una regla de bloqueo no anula una señal de protección prioritaria. Un resultado debe poder explicar qué reglas se activaron, sin exponer el texto sensible en logs o notificaciones externas.

**Caso especial confirmado después de descartar una propuesta anterior:**

- Si un mensaje destinado a **otro menor** combina un pedido de ayuda/peligro identificado con suficiente certeza **y** información personal bloqueable (p. ej., domicilio exacto), **no entregar el original al menor destinatario**. Generar señal prioritaria y activar el circuito de alertas a los adultos autorizados cuando esté operativo.
- El menor puede comunicar información necesaria para pedir ayuda a sus **propios** tutores a través del chat `CHILD_ADULT` implementado en M4.5, sujeto a la política específica de Moderation definida para `CHILD_TO_GUARDIAN`.
- Un relato grave sin divulgación de información prohibida puede entregarse con observación y señal prioritaria de acuerdo con la política de su categoría.
- No se aprueba por ahora redacción automática ni sustitución silenciosa del texto por una versión editada.
- La UI no debe decir «tus padres ya recibieron el aviso» si solamente se creó una señal, hay una alerta pendiente o la entrega falló. Si la ruta de alerta aún no está disponible, usar exclusivamente datos sintéticos y no habilitar este flujo para menores reales.

**Sin definición técnica todavía:** cómo representar el intento bloqueado sin `Message` entregable; cómo conservar evidencia estrictamente necesaria de un pedido de ayuda que contenga ubicación; cómo impedir señales/alertas duplicadas por reintentos; y qué comunicar si falla la persistencia o la entrega.

---

## 5. Políticas diferenciadas por tipo de conversación

| Conversación | Regla funcional |
|---|---|
| CHILD↔CHILD | Sólo participantes infantiles autorizados por Contacts; aplicar políticas de no divulgación personal y de prevención. |
| CHILD↔ADULT propio | Implementado en M4.5 cuando existe autorización actual de tutela o contacto adulto válida. Moderation distingue dirección y fuente de autorización para aplicar políticas diferentes. |
| CHILD↔adulto ajeno | No autorizado por ser ADULT ni por ser tutor de otro niño. |
| ADULT↔ADULT / grupos | Fuera del MVP. |

Los tutores PRIMARY y SECONDARY vigentes pueden supervisar mediante backend las conversaciones autorizadas del menor conforme al contrato de M4.5. La API de supervisión permanece deshabilitada por defecto mediante `M45_SUPERVISION_API_ENABLED=False`. El chat familiar NO debe presentarse como confidencial frente al otro tutor autorizado.

**Nota histórica, supersedida por §20 y §26:** inicialmente quedó pendiente definir la política de contenido adulto→menor. El contrato técnico M5.0 posterior estableció que `GUARDIAN_TO_CHILD` y `AUTHORIZED_ADULT_TO_CHILD` también están sujetos a Moderation; ser tutor o adulto autorizado no exime amenazas, solicitudes sexuales ni otras reglas explícitamente habilitadas.

---

## 6. Protección de datos, criptografía y responsabilidades

- M4 implementa cifrado de aplicación con AES-256-GCM, `ConversationKey` lazy, KEK separada y autorización transaccional; M5 debe integrarse sin debilitar esas garantías.
- Propuesta pendiente de diseño técnico: la evaluación preventiva trabaja sobre plaintext sólo durante el procesamiento autorizado; evitar copias en claro persistidas por Moderation. El alcance exacto de la transacción y el lugar de evaluación no están decididos.
- Minimizar resultados, señales, auditoría y notificaciones: no registrar contraseñas, PIN, teléfonos, domicilios ni el texto íntegro del mensaje en logs/metricas/alertas externas.
- Asegurar aislamiento por menor, familia y conversación; las señales tampoco deben filtrar datos de un menor a los tutores de otro.
- La supervisión ordinaria de los adultos es una capacidad prevista, no una justificación para divulgar contenido indiscriminadamente por canales externos.

---

## 7. Backlog de diseño técnico / decisiones que FALTAN antes de implementar

- [ ] **Arquitectura de dependencia:** ubicar la extensión de Families y chat familiar en el roadmap y verificar la compatibilidad de modelos actuales (`Conversation`/`ContactPair` y `GuardianRelationship`).
- [ ] **Activación por doble tutela:** identidad/autorización de los dos adultos, aceptación, cuentas existentes, revocaciones y estado del chat ante pérdida de un tutor.
- [ ] **Flujo de evaluación:** orden exacto con autorización, idempotencia, locks y transacciones de M4; latencia/timeout; fallo de reglas o infraestructura; comportamiento seguro sin bloquear injustificadamente pedidos de ayuda.
- [ ] **Detección concreta:** catálogo/versionado de reglas, normalización, español rioplatense, variaciones y pruebas de frases citadas, negación, apodos, relatos y false positives/negatives.
- [ ] **Precedencia final:** combinación de reglas de BLOCK, observación, señal prioritaria y mensajes dirigidos a adultos propios. Política explícita de contenido adulto→menor.
- [ ] **Persistencia:** qué se guarda de decisiones y mensajes bloqueados, retención/borrado, acceso, protección de metadatos y evidencia mínima para un pedido grave sin duplicar plaintext.
- [ ] **Idempotencia y concurrencia:** retry de `client_message_id`, cambios de política/reglas durante un retry, reintentos de alertas y eventos post-commit.
- [ ] **Contrato M5→M6/M7:** tipado de señales, severidad prioritaria, deduplicación y responsabilidades; no fingir disponibilidad de alertas M7 antes de implementarlas.
- [ ] **Alertas y supervisión:** experiencia de entrega fallida, exposición de contenido, acceso cruzado y límite de protección familiar; evaluación de seguridad/protección infantil antes de usar menores reales.
- [ ] **Pruebas de aceptación:** matriz de categorías, falsos positivos/negativos, seguridad, control de acceso, privacidad, cifrado, fallos, API/WebSocket y E2E Web/Mobile.
- [ ] **Salida al usuario:** copy infantil comprensible que distinga «mensaje no enviado», «se registró un aviso» y «adulto notificado» según el estado real.

**Puerta de implementación actualizada:** la rama `feat/m5-moderation` ya fue creada desde el cierre de M4.5. Antes de crear modelos o migraciones de M5 debe quedar versionado el contrato técnico de persistencia, idempotencia, integración con Messaging, protección de plaintext y respuesta de bloqueo. Antes de utilizar mensajes de menores reales sigue siendo obligatorio validar el circuito efectivo de alertas, los riesgos de acceso por tutores implicados, la comunicación segura y el manejo de fallos. M5 por sí solo NO satisface esa puerta de seguridad.

---

## 8. Evidencia y estado

Al corte de este documento, las decisiones de M5 son **funcionales**. No se registran aquí nuevos commits, migraciones, tests ni despliegues de M5 porque todavía no existen. El tag `m4-messaging-v1.0` acredita únicamente M4.

**Próximo trabajo acordable:** auditar los contratos existentes de Families/Messaging para las extensiones, congelar el roadmap de implementación, definir el contrato técnico de Moderation y la política operativa de alertas antes de cualquier validación con menores reales.

---

# Adenda M5.0 — Contrato técnico de Moderation sobre M4.5

**Fecha:** 26/09/2026.

**Branch:** `feat/m5-moderation`.

**Baseline de partida:** `m4.5-family-messaging-v1.0` / `24d3a07`.

**Estado:** contrato técnico aprobado para iniciar implementación incremental. Esta adenda no acredita modelos, migraciones, reglas, tests ni despliegue de M5 todavía.

## 9. Estado real auditado al iniciar M5

Al abrir M5 se verificó que:

- `modules/moderation` todavía no existe;
- Moderation todavía no está registrado en `INSTALLED_APPS`;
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

Moderation será responsable de:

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

## 13. Persistencia propuesta y aprobada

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

La política inicial será fail-closed respecto de la creación del Message cuando Moderation no puede producir y persistir una decisión confiable:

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

## 24. Primer bloque de implementación

El orden aprobado para iniciar código es:

```text
M5.1  scaffold modules.moderation
M5.2  enums + DTOs + fingerprint provider
M5.3  ModerationDecision + ModerationSignal + migration
M5.4  engine puro y combinación de resultados
M5.5  catálogo de reglas determinísticas v1
M5.6  integración CHILD_CHILD
M5.7  integración CHILD_ADULT
M5.8  BLOCK HTTP + replay idempotente
M5.9  concurrencia, privacidad y regresión
M5.10 staging / smoke / reboot
M5.11 cierre as-built
```

No se implementarán detectores antes de contar con persistencia e idempotencia probadas.

## 25. Definition of Ready para comenzar M5.1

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

**Resultado: M5.0 — Technical Contract listo para versionar y habilitar M5.1.**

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
