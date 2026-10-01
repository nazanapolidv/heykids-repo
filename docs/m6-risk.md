# M6 — Risk Engine
## As-Built Final v1.0 — contrato técnico consolidado

**Proyecto:** HeyKids!

**Fecha de inicio:** 27/09/2026.

**Estado:** CERRADO — implementación, regresión, staging, reboot y persistencia validados.

**Dependencia cerrada:** M5 — Moderation, `m5-moderation-v1.0`, commit `b2593d8`.

**Carácter:** As-Built Final de M6. Conserva el contrato técnico aprobado cuando coincide con la implementación y explicita las decisiones, evidencias y desviaciones verificadas durante el desarrollo y el cierre operativo.

---

## 0. Propósito

M6 — Risk Engine correlaciona evidencia estructurada producida por Moderation para detectar recurrencia, acumulación y contexto de riesgo.

M6 no vuelve a clasificar lingüísticamente el contenido del mensaje y no sustituye a M5.

Su función principal es transformar señales durables de Moderation en evaluaciones de riesgo también durables, determinísticas, versionadas y auditables.

El MVP no utilizará IA ni un score opaco de riesgo.

---

## 1. Frontera de responsabilidades

### M5 — Moderation

M5 continúa siendo responsable de:

- analizar preventivamente el texto normalizado;
- ejecutar reglas determinísticas;
- producir `ALLOW`, `ALLOW_WITH_FLAG` o `BLOCK`;
- producir `ORDINARY_SIGNAL` o `PRIORITY_SIGNAL`;
- persistir `ModerationDecision`;
- persistir `ModerationSignal`;
- decidir la entrega del mensaje.

M6 no modifica retrospectivamente ninguna decisión tomada por M5.

### M6 — Risk

M6 será responsable de:

- consumir señales estructuradas ya persistidas por M5;
- derivar el menor o menores relevantes para la perspectiva de riesgo;
- conservar trazabilidad hacia el emisor del mensaje y normalizar la contraparte conversacional;
- correlacionar señales en ventanas temporales;
- detectar recurrencia mediante reglas explícitas;
- considerar categoría, regla, dirección y nivel de protección;
- producir una evaluación durable de riesgo;
- preservar trazabilidad hacia las señales que sustentaron la evaluación;
- permitir reprocesamiento idempotente.

M6 no:

- descifra `Message`;
- consume plaintext;
- ejecuta nuevamente las expresiones regulares de M5;
- cambia `delivery_decision`;
- crea alertas;
- selecciona destinatarios;
- envía notificaciones;
- registra estados `DELIVERED` o `READ`.

### M7 — Alerts & Notifications

M7 será responsable de crear y entregar alertas reales.

Una `PRIORITY_SIGNAL` producida por M5 no debe depender de recurrencia ni de una escalación previa de M6 para poder ser procesada posteriormente por M7.

M6 puede utilizar una señal prioritaria como contexto histórico, pero no se convierte en una compuerta obligatoria entre M5 y M7.

---

## 2. Contrato de entrada M5 → M6

M6 consume exclusivamente metadata estructurada durable.

Campos disponibles desde M5:

- `decision_id`;
- `signal_id`;
- `message_id`, nullable;
- `conversation_id`;
- `sender_id`;
- `policy_scope`;
- `category`;
- `rule_code`;
- `delivery_effect`;
- `protection_level`;
- `ModerationDecision.created_at`, event-time autoritativo de M6;
- `ModerationSignal.created_at`, metadata histórica de M5 sin significado de ocurrencia temporal independiente para Risk.

M6 puede consultar además la estructura de participantes de `Conversation` para derivar emisor del mensaje, menor involucrado y contraparte.

No forman parte del contrato ordinario M5 → M6:

- body del mensaje;
- plaintext descifrado;
- snippets coincidentes;
- teléfono detectado;
- correo detectado;
- domicilio detectado;
- PIN;
- passwords;
- secretos;
- contenido cifrado como entrada semántica.

---

## 3. Principios de correlación

La correlación de M6 será:

- determinística;
- explicable;
- versionada;
- reproducible;
- basada en evidencia durable;
- independiente de inferencias lingüísticas nuevas.

No se utilizará un score arbitrario de `0–100`.

La recurrencia no convierte automáticamente una señal en prueba de abuso, acoso, intención o hecho real.

M6 evalúa patrones técnicos de riesgo; no realiza diagnósticos ni determina la veracidad de un relato.

---

## 4. Perspectiva de riesgo

M6 no asumirá que `sender_id` identifica siempre al menor que debe considerarse sujeto de riesgo.

Cada señal deberá interpretarse considerando:

- `policy_scope`;
- `rule_code`;
- participantes de `Conversation`;
- dirección del mensaje;
- emisor del mensaje;
- contraparte;
- menor o menores involucrados.

Ejemplos conceptuales:

- una amenaza recibida y relatada por un CHILD tiene al propio sender como menor protegido;
- una señal de autolesión tiene al sender CHILD como menor protegido;
- una solicitud sexual recibida y relatada por un CHILD tiene al sender como menor protegido;
- una amenaza directa `CHILD → CHILD` tiene un emisor infantil y otro menor expuesto;
- una amenaza directa `ADULT → CHILD` tiene al adulto como emisor del mensaje y al CHILD como menor expuesto.

La representación técnica exacta de estas perspectivas se define en las secciones 5, 6 y 8 de este contrato.

---

## 5. Normalización de evidencia y perspectivas

M6 no correlacionará directamente `sender_id` como si fuera siempre el sujeto de riesgo.

Cada `ModerationSignal` se transformará primero en una o más perspectivas estructuradas.

Una perspectiva conceptual contiene:

- señal de Moderation de origen;
- `subject_child`;
- `message_sender`;
- `counterparty`;
- rol del `subject_child` dentro de esa evidencia;
- categoría y regla de origen;
- nivel de protección;
- `occurred_at`, derivado de `ModerationDecision.created_at`.

El `message_sender` corresponde al `sender` de la `ModerationDecision`.

`ModerationSignal.created_at` permanece como metadata histórica de M5 y no representa una ocurrencia temporal independiente para Risk.

`counterparty` identifica al otro participante de la conversación respecto de `subject_child`.

Por lo tanto, `counterparty` no significa necesariamente "receptor del mensaje" ni "sender opuesto"; su semántica se define desde la perspectiva del CHILD evaluado.

En `risk-normalization-v1`, toda perspectiva proviene de una `Conversation` 1:1 y debe tener una `counterparty` válida.

`counterparty` no es nullable en el contrato M6-v1.

Para perspectivas `SELF_REPORTED`, su existencia representa únicamente la contraparte conversacional y no atribuye a esa persona responsabilidad sobre la situación relatada.

El `subject_child` siempre debe ser una cuenta CHILD.

Una misma señal puede producir más de una perspectiva cuando su semántica estructurada lo justifique.

### 5.1. Roles de perspectiva

Los roles iniciales serán:

- `SELF_REPORTED`: el CHILD emisor describe una situación que la regla de M5 identifica como vinculada a su propia protección;
- `TARGET`: el CHILD es la contraparte expuesta a una conducta emitida por otro participante;
- `ACTOR`: el CHILD es el emisor de una conducta cuya recurrencia puede resultar relevante para Risk;
- `INVOLVED`: existe un CHILD involucrado pero M5 no aporta metadata suficiente para atribuir con seguridad un rol más específico.

Estos roles son metadata técnica.

No significan que M6 haya demostrado abuso, intención, responsabilidad ni veracidad de un hecho.

### 5.2. Reglas prioritarias de autorreporte

Las siguientes reglas sólo existen actualmente en scopes cuyo sender es CHILD:

- `VULNERABILITY_THREAT_RECEIVED_V1`;
- `SEXUAL_REQUEST_RECEIVED_V1`;
- `VULNERABILITY_SELF_HARM_V1`.

Para ellas:

- `subject_child = sender`;
- `message_sender = sender`;
- `perspective_role = SELF_REPORTED`.

Estas señales continúan siendo `PRIORITY_SIGNAL` de M5 y no necesitan recurrencia M6 para que M7 pueda procesarlas posteriormente.

### 5.3. Conducta directa entre participantes

Ante una regla de conducta directa emitida por un participante, M6 puede construir perspectivas distintas.

Ejemplo conceptual:

`CHILD A → CHILD B` con una amenaza directa:

- perspectiva de B:
  - `subject_child = B`;
  - `message_sender = A`;
  - `perspective_role = TARGET`;

- perspectiva de A:
  - `subject_child = A`;
  - `message_sender = A`;
  - `perspective_role = ACTOR`.

Esto permite correlacionar por separado exposición repetida y conducta repetida sin perder la relación entre ambas.

Para `ADULT → CHILD`, M6 puede producir una perspectiva `TARGET` para el CHILD.

Para `CHILD → ADULT`, una regla de conducta directa puede producir una perspectiva `ACTOR` para el CHILD.

### 5.4. Evidencia ambigua

M6 no debe deducir semántica que M5 no haya persistido.

Por ejemplo, una señal `PERSONAL_INFORMATION` confirma que una regla estructurada detectó información personal según la policy M5, pero no necesariamente identifica mediante metadata quién era el titular de ese dato.

Cuando no pueda derivarse de forma segura `SELF_REPORTED`, `TARGET` o `ACTOR`, se utilizará `INVOLVED`.

M6 no descifrará el `Message` para resolver esa ambigüedad.

### 5.5. Identidad de participantes

Para `CHILD_CHILD`:

- los participantes se obtienen desde `Conversation.pair`;
- `ContactPair.child_a` y `ContactPair.child_b` forman el par canónico;
- para cada perspectiva, `counterparty` es el otro CHILD respecto de `subject_child`.

Para `CHILD_ADULT`:

- el CHILD se obtiene desde `Conversation.child`;
- el ADULT se obtiene desde `Conversation.adult`;
- `subject_child` corresponde al CHILD;
- `counterparty` corresponde al ADULT.

La existencia de un `ContactPair` no se interpreta como autorización vigente.

M6 trabaja sobre evidencia durable producida por una operación que M5 ya procesó y no vuelve a decidir si aquella operación estaba autorizada.

---

## 6. Persistencia e idempotencia

M6 persistirá tres entidades:

- `RiskEvidence`;
- `RiskAssessment`;
- `RiskAssessmentEvidence`.

Estas entidades almacenan exclusivamente metadata estructurada.

No almacenan plaintext, snippets ni contenido descifrado.

La persistencia debe permitir:

- idempotencia;
- trazabilidad exacta;
- reprocesamiento controlado;
- coexistencia de versiones históricas de normalización y policy;
- reconstrucción de qué evidencia sustentó cada evaluación.

### 6.1. RiskEvidence

`RiskEvidence` representa una perspectiva normalizada derivada de una `ModerationSignal`.

Campos previstos:

- `id`: UUID;
- `source_signal`: FK `ModerationSignal`, `PROTECT`;
- `subject_child`: FK `User`, `PROTECT`;
- `counterparty`: FK `User`, `PROTECT`;
- `perspective_role`;
- `correlation_family`;
- `policy_scope`;
- `category`;
- `rule_code`;
- `protection_level`;
- `normalization_version`;
- `occurred_at`;
- `created_at`.

`subject_child` debe corresponder siempre a una cuenta `CHILD`.

El `message_sender` no se duplicará como FK en `RiskEvidence`.

Su valor autoritativo se obtiene mediante:

`source_signal → ModerationDecision.sender`

`counterparty` debe corresponder al otro participante de la `Conversation` respecto de `subject_child`.

En `risk-normalization-v1`, la ausencia de `counterparty` constituye un estado inválido y no una representación parcial aceptable.

`occurred_at` debe copiar `ModerationDecision.created_at`, que actúa como event-time común para todas las señales producidas por el mismo intento de mensaje. No se utilizará un timestamp provisto por el cliente.

Los campos `policy_scope`, `category`, `rule_code` y `protection_level` son snapshots estructurados mínimos para que M6 pueda correlacionar y auditar su propia evidencia sin consumir contenido del mensaje.

`delivery_effect` continúa disponible en la `ModerationSignal` de origen y no se duplica inicialmente en `RiskEvidence`, porque `risk-policy-v1` no lo utiliza como dimensión de correlación ni como criterio de escalación.

La referencia a `source_signal` continúa siendo la fuente de trazabilidad hacia M5.

Restricción lógica de unicidad:

`(source_signal, subject_child, perspective_role, normalization_version)`

Dentro de una misma versión de normalización, una señal no puede producir dos veces la misma perspectiva para el mismo CHILD.

Para una combinación fija de:

- `source_signal`;
- `subject_child`;
- `perspective_role`;
- `normalization_version`;

`risk-normalization-v1` debe derivar de forma determinística un único:

- `counterparty`;
- `correlation_family`;
- `policy_scope`;
- `category`;
- `rule_code`;
- `protection_level`;
- `occurred_at`.

Por esta razón, esos campos no forman parte adicional de la clave de unicidad.

Si una evolución futura necesitara producir dos interpretaciones diferentes para esa misma combinación, deberá introducir una nueva `normalization_version` o revisar explícitamente el contrato de persistencia.

Una versión nueva de normalización puede coexistir con evidencia histórica anterior sin sobrescribirla.

Índices previstos:

- `(subject_child, occurred_at)`;
- `(subject_child, perspective_role, occurred_at)`;
- `(subject_child, category, occurred_at)`;
- `(subject_child, counterparty, occurred_at)`.

### 6.2. RiskAssessment

`RiskAssessment` representa el resultado durable de evaluar un grupo de evidencia perteneciente a una misma `ModerationDecision`.

M6 no genera necesariamente una evaluación independiente por cada `ModerationSignal`.

Las perspectivas normalizadas del evento disparador se agrupan por:

- `subject_child`;
- `counterparty`;
- `perspective_role`;
- `correlation_family`.

Esto evita que múltiples detecciones producidas por un mismo intento de mensaje simulen recurrencia o generen escalaciones duplicadas.

Campos previstos:

- `id`: UUID;
- `trigger_decision`: FK `ModerationDecision`, `PROTECT`;
- `subject_child`: FK `User`, `PROTECT`;
- `counterparty`: FK `User`, `PROTECT`;
- `perspective_role`;
- `correlation_family`;
- `normalization_version`;
- `policy_version`;
- `outcome`;
- `assessment_rule_code`;
- `window_start`;
- `window_end`;
- `created_at`.

Los resultados mínimos del contrato serán:

- `NO_ESCALATION`;
- `ESCALATED`.

`outcome` representa únicamente el resultado de la correlación M6.

`assessment_rule_code` identifica la regla M6 que produjo ese resultado.

También debe existir para `NO_ESCALATION`, de forma que una evaluación negativa continúe siendo explícita, explicable y auditable.

Restricción de unicidad:

`(trigger_decision, subject_child, counterparty, perspective_role, correlation_family, normalization_version, policy_version)`

Una misma decisión M5 no puede producir dos evaluaciones para la misma combinación de CHILD, contraparte conversacional, perspectiva y familia bajo la misma combinación de versión de normalización y policy.

Debe cumplirse:

`window_start <= window_end`

`window_start` y `window_end` representan el span efectivo de event-time cubierto por la evidencia seleccionada para esa evaluación.

No representan necesariamente los límites completos de la ventana máxima configurada por la policy.

Para una evaluación sustentada por una sola `ModerationDecision`:

`window_start = window_end = ModerationDecision.created_at`

Para una evaluación sustentada por varias decisiones:

- `window_start` corresponde al menor `ModerationDecision.created_at` incluido;
- `window_end` corresponde al mayor `ModerationDecision.created_at` incluido.

`RiskAssessmentEvidence` debe permitir reconstruir exactamente ese conjunto.

`subject_child` debe corresponder siempre a una cuenta CHILD.

`counterparty` debe corresponder a la contraparte conversacional de ese `subject_child` dentro de la `trigger_decision` y no es nullable en M6-v1.

Para `SELF_REPORTED`, persistir `counterparty` conserva contexto conversacional y no atribuye responsabilidad sobre la situación relatada.

Índices previstos:

- `(subject_child, created_at)`;
- `(subject_child, outcome, created_at)`;
- `(subject_child, correlation_family, created_at)`;
- `(subject_child, counterparty, created_at)`;
- `(normalization_version, policy_version, created_at)`.

### 6.3. RiskAssessmentEvidence

`RiskAssessmentEvidence` representa el conjunto exacto de `RiskEvidence` utilizado para producir una evaluación.

Campos previstos:

- `id`: UUID;
- `assessment`: FK `RiskAssessment`, `PROTECT`;
- `evidence`: FK `RiskEvidence`, `PROTECT`;
- `created_at`.

Restricción de unicidad:

`(assessment, evidence)`

Toda evaluación debe contener al menos una evidencia derivada de su propia `trigger_decision`.

Toda evidencia vinculada debe ser compatible con:

- el mismo `subject_child`;
- la misma `counterparty`;
- la misma `perspective_role`;
- la misma `correlation_family`;
- el mismo `normalization_version` del `RiskAssessment`.

Estas compatibilidades son invariantes de `risk-policy-v1`.

Una evolución futura que necesite correlacionar roles, familias o counterparties diferentes deberá introducir una nueva versión explícita y, si el esquema actual no puede representar esa semántica sin ambigüedad, una evolución del contrato de persistencia.

La búsqueda de candidatos durables ya committed parte de `ModerationSignal` y `ModerationDecision`, que continúan siendo las fuentes durables de M5.

M6 no puede exigir que una señal durable ya committed tenga `RiskEvidence` persistida para considerarla.

Las perspectivas efectivamente utilizadas se materializan como `RiskEvidence` de forma idempotente antes de persistir la evaluación.

Una misma `ModerationDecision` ya committed puede aportar varias `RiskEvidence` a un mismo `RiskAssessment` cuando contiene múltiples señales compatibles.

Esas evidencias se conservan individualmente para trazabilidad, pero la decisión de origen cuenta una sola vez al evaluar thresholds de recurrencia.

Por lo tanto, los thresholds nunca se calculan mediante cantidad de filas `RiskEvidence`.

### 6.4. Unidad atómica de procesamiento

La unidad ordinaria de procesamiento M6 será una `ModerationDecision` que posea al menos una `ModerationSignal`.

Una decisión sin señales de Moderation no requiere evaluación Risk.

Para una combinación concreta de:

- `normalization_version`;
- `policy_version`;

el procesamiento de la decisión será atómico.

Primero se normalizan todas sus señales.

Luego las perspectivas resultantes se agrupan por:

`(subject_child, counterparty, perspective_role, correlation_family)`

Cada grupo produce exactamente un `RiskAssessment` bajo la policy activa.

Dentro de la misma transacción M6 debe:

1. normalizar todas las señales de la decisión;
2. materializar las `RiskEvidence` necesarias;
3. construir los grupos de evaluación;
4. consultar evidencia compatible ya committed para cada grupo;
5. aplicar la policy M6;
6. persistir un `RiskAssessment` por grupo;
7. persistir sus relaciones `RiskAssessmentEvidence`.

Si cualquier paso falla, no debe quedar persistencia parcial de M6 para esa ejecución.

### 6.5. Semántica de conteo e idempotencia

La recurrencia de M6 se medirá por `ModerationDecision` distintas.

Varias `ModerationSignal` pertenecientes a la misma decisión cuentan como un único evento temporal para un mismo grupo de correlación.

Por ejemplo, un mensaje que produzca simultáneamente:

- `PERSONAL_EMAIL_EXPLICIT_V1`;
- `PERSONAL_PHONE_EXPLICIT_V1`;

puede aportar dos evidencias estructuradas, pero no representa dos ocurrencias independientes.

M6 será idempotente por versión.

Reprocesar la misma decisión con la misma:

- `normalization_version`;
- `policy_version`;

debe devolver la persistencia histórica existente sin duplicar:

- evidencias;
- evaluaciones;
- relaciones de evidencia.

La existencia de `RiskEvidence` debe evaluarse junto con `normalization_version`.

La existencia de `RiskAssessment` debe evaluarse mediante su clave lógica:

`(trigger_decision, subject_child, counterparty, perspective_role, correlation_family, normalization_version, policy_version)`

No se necesita un modelo separado `RiskProcessing` únicamente para representar procesado o pendiente.

`RiskEvidence` puede existir legítimamente antes de que su propia `ModerationDecision` haya sido procesada como trigger. Esto ocurre cuando otra evaluación ya committed utiliza esa perspectiva como evidencia contextual y la materializa de forma idempotente.

Por lo tanto, la existencia aislada de `RiskEvidence` para una decisión no constituye persistencia parcial inválida.

Para las versiones activas, una decisión con señales se considera completamente procesada como trigger cuando:

- todas sus perspectivas normalizadas esperadas existen como `RiskEvidence`;
- todos sus grupos esperados poseen `RiskAssessment` cuya `trigger_decision` es esa decisión;
- todas esas evaluaciones poseen sus relaciones `RiskAssessmentEvidence` completas y compatibles.

Los estados se interpretan así:

- `RiskEvidence` preexistente y cero `RiskAssessment` esperados del trigger: estado válido todavía no procesado; el servicio reutiliza la evidencia y completa las evaluaciones;
- todos los `RiskAssessment` esperados y relaciones completas: replay idempotente válido;
- sólo una parte de los `RiskAssessment` esperados, o relaciones faltantes/incompatibles: estado persistente inconsistente que debe producir error explícito.

Las decisiones todavía no procesadas como trigger forman parte del backlog recuperable de M6. Los estados parciales incompatibles también deben ser detectados por recuperación, pero no se reparan silenciosamente.

### 6.6. Inmutabilidad histórica

M6 no actualizará una evaluación ya persistida para incorporar decisiones o señales que hagan commit después de construirse su snapshot.

Cada `RiskAssessment` conserva:

- su evento disparador;
- la versión de normalización aplicada;
- la versión de policy aplicada;
- la ventana temporal evaluada;
- el resultado obtenido;
- la regla que lo produjo;
- el conjunto exacto de evidencia disponible y utilizada en ese momento.

Una `ModerationDecision` que haga commit posteriormente se procesa como un nuevo trigger y genera sus propias evaluaciones, sin reescribir assessments previos.

Los cambios futuros de normalización o policy generan nuevas filas versionadas en lugar de reescribir evaluaciones históricas.

---

## 7. Concurrencia, ejecución post-commit y recuperación

M6 posee una frontera transaccional propia.

No reutiliza `authorization_transaction()`.

La compuerta global de autorización protege cambios y consumos de autorización; utilizarla para Risk acoplaría responsabilidades distintas y serializaría innecesariamente evaluaciones independientes.

M6 utilizará advisory locks transaccionales propios y con namespace exclusivo de Risk.

### 7.1. Momento de ejecución

La integración ordinaria será posterior al commit de M5.

Orden conceptual:

1. Messaging adquiere y valida autorización;
2. M5 evalúa Moderation;
3. se persisten `Message`, cuando corresponde, `ModerationDecision` y sus `ModerationSignal`;
4. finaliza correctamente la transacción Messaging/M5;
5. después del commit se invoca M6 con el identificador de la `ModerationDecision`.

M6 procesa la decisión completa, no cada señal de forma independiente.

M6 no debe ejecutar dentro de la transacción que decide la entrega del mensaje.

Una falla de M6 no puede:

- revertir un `Message` ya admitido;
- transformar un `ALLOW` en `BLOCK`;
- eliminar una `ModerationDecision`;
- eliminar una `ModerationSignal`;
- producir una respuesta engañosa que sugiera que Messaging/M5 no hizo commit.

La integración post-commit debe aislar fallos de Risk y dejar la decisión durable disponible para recuperación.

### 7.2. Unidad de serialización

La unidad lógica de serialización será `subject_child`.

Antes de adquirir locks, M6 normaliza en memoria todas las señales de la `ModerationDecision` disparadora y deriva sus perspectivas.

Luego obtiene el conjunto único de `subject_child` involucrados.

Ejemplos:

- autolesión reportada por CHILD A: lock de A;
- evidencia `ADULT → CHILD A`: lock de A;
- amenaza `CHILD A → CHILD B` con perspectivas `ACTOR` y `TARGET`: locks de A y B.

Cuando una decisión involucre más de un CHILD, sus UUID se ordenarán ascendentemente y los locks se adquirirán siempre en ese orden.

El orden determinístico es obligatorio para evitar deadlocks entre evaluaciones concurrentes que involucren al mismo conjunto de menores.

Los advisory locks de Risk utilizarán un namespace diferente al de autorización.

La representación interna utilizada para obtener la clave PostgreSQL será determinística y estable.

Una eventual colisión de lock sólo podrá producir serialización adicional.

Nunca podrá utilizarse la clave de lock como identidad de dominio ni para seleccionar información de otro CHILD.

### 7.3. Transacción Risk

El procesamiento de una `ModerationDecision` abrirá una transacción durable propia.

Flujo conceptual:

1. cargar la `ModerationDecision` y todas sus `ModerationSignal`;
2. normalizar todas las perspectivas del evento disparador en memoria;
3. construir los grupos `(subject_child, counterparty, perspective_role, correlation_family)`;
4. obtener los `subject_child` únicos;
5. ordenar sus UUID;
6. adquirir los advisory locks Risk en ese orden;
7. repetir el chequeo de idempotencia dentro de los locks;
8. consultar `ModerationDecision` y `ModerationSignal` compatibles ya committed que puedan participar de las policies aplicables;
9. normalizar determinísticamente las perspectivas candidatas de esas decisiones y señales;
10. construir el snapshot temporal correspondiente a cada grupo;
11. materializar de forma idempotente las `RiskEvidence` utilizadas;
12. aplicar `risk-policy-v1`;
13. persistir un `RiskAssessment` por grupo;
14. persistir sus `RiskAssessmentEvidence`;
15. hacer commit.

La comprobación de idempotencia previa a los locks puede utilizarse como optimización.

La comprobación autoritativa debe repetirse dentro de la transacción después de adquirirlos.

### 7.4. Consistencia bajo concurrencia

Para una misma combinación de:

- `trigger_decision`;
- `subject_child`;
- `counterparty`;
- `perspective_role`;
- `correlation_family`;
- `normalization_version`;
- `policy_version`;

dos ejecuciones concurrentes deben converger sobre la misma persistencia histórica.

No deben crear:

- `RiskEvidence` duplicada;
- `RiskAssessment` duplicada;
- relaciones `RiskAssessmentEvidence` duplicadas.

Las restricciones `UNIQUE` constituyen la última barrera de integridad.

La lógica de servicio debe resolver idempotencia explícitamente antes de depender de una excepción de integridad como flujo normal.

### 7.5. Modelo temporal y ventanas de event-time

La correlación se basa en el tiempo durable de los eventos de Moderation, no en la hora a la que el worker o request logró ejecutar M6.

Para una regla de recurrencia con ancho `W`, M6 buscará entre las decisiones ya committed una ventana de event-time que:

- contenga la `trigger_decision`;
- contenga únicamente eventos compatibles con el grupo de correlación;
- tenga un span máximo `W`;
- maximice la cantidad de `ModerationDecision` distintas incluidas.

`trigger_decision` identifica la decisión cuyo procesamiento originó ese `RiskAssessment`.

No implica que sea:

- la decisión cronológicamente más antigua de la ventana;
- la decisión cronológicamente más reciente de la ventana;
- el inicio de la ventana;
- el final de la ventana.

Una ventana puede contener decisiones con event-time anterior o posterior al de la `trigger_decision`, siempre que esas decisiones ya hayan hecho commit cuando se construye el snapshot y satisfagan todas las condiciones de la policy.

Por lo tanto, en este contexto, "evidencia histórica" significa evidencia durable ya disponible para la evaluación y no exclusivamente evidencia cronológicamente anterior al trigger.

Por definición:

`window_end - window_start <= W`

Esto evita interpretar una ventana de `24h` como un intervalo efectivo de `48h`.

También evita que un retraso operativo de M6 modifique artificialmente la edad de la evidencia.

#### Commits fuera de orden

El orden de commit puede diferir del orden temporal de los eventos.

Ejemplo:

- D1 ocurre primero;
- D2 ocurre después;
- D2 hace commit y se procesa antes;
- D1 hace commit posteriormente.

D2 puede no haber observado todavía D1.

Cuando D1 sea procesada, D2 ya estará committed y podrá integrar una ventana válida que contenga ambos eventos si su distancia temporal satisface la policy.

Por lo tanto, la recurrencia no depende de que las decisiones hayan sido procesadas por Risk en el mismo orden en que ocurrieron.

Si una decisión todavía no existe en base de datos al construirse una evaluación, no forma parte de ese snapshot.

Cuando esa decisión haga commit posteriormente, su propia evaluación podrá detectar la recurrencia.

### 7.6. Orden temporal determinístico

El event-time autoritativo de Risk será `ModerationDecision.created_at`.

Todas las `RiskEvidence` derivadas de una misma `ModerationDecision` comparten ese mismo `occurred_at`.

`ModerationSignal.created_at` continúa siendo metadata histórica de M5, pero no define una ocurrencia temporal independiente para M6.

No se utilizan timestamps provistos por el cliente como autoridad temporal.

Para ordenar decisiones se utilizará:

1. `ModerationDecision.created_at`;
2. UUID de `ModerationDecision` como desempate estable.

Para ordenar evidencias pertenecientes a una misma decisión se utilizará adicionalmente el UUID de `ModerationSignal`.

Cuando existan varias ventanas válidas con igual cantidad de decisiones, la policy deberá elegir una de forma determinística.

`risk-policy-v1` utilizará el siguiente desempate:

1. menor span temporal;
2. `window_end` más reciente;
3. secuencia lexicográfica estable de UUID de las decisiones incluidas.

Este criterio no representa mayor severidad.

Existe exclusivamente para garantizar reproducibilidad.

### 7.7. Conteo de recurrencia

Los thresholds M6 se expresan en cantidad de `ModerationDecision` distintas.

Nunca se contabiliza una misma decisión más de una vez dentro del mismo grupo de correlación.

Varias `ModerationSignal` producidas por el mismo intento de mensaje pueden aportar evidencia adicional, pero continúan representando una única ocurrencia temporal.

Ejemplo:

una decisión con:

- `PERSONAL_EMAIL_EXPLICIT_V1`;
- `PERSONAL_PHONE_EXPLICIT_V1`;
- `PERSONAL_ADDRESS_EXPLICIT_V1`;

cuenta como una sola ocurrencia para una familia de correlación común de información personal.

### 7.8. Significado de NO_ESCALATION

`RiskAssessment.outcome = NO_ESCALATION` significa exclusivamente:

> la policy de correlación M6 no produjo una escalación nueva para este grupo y este snapshot.

No significa:

- ausencia de riesgo;
- falsedad de la señal;
- baja severidad clínica;
- cancelación de una protección M5;
- supresión de una `PRIORITY_SIGNAL`;
- autorización para entregar un mensaje que M5 bloqueó.

En particular, una `PRIORITY_SIGNAL` de M5 conserva su camino directo hacia M7 aunque una evaluación M6 resulte `NO_ESCALATION`.

### 7.9. Fallo post-commit

HeyKids no dispone actualmente de Celery, RQ, Dramatiq ni otra cola durable de background jobs.

M6 no asumirá infraestructura asíncrona inexistente.

La integración inicial tendrá dos mecanismos:

- intento post-commit desde el flujo que creó la `ModerationDecision`;
- reprocesamiento idempotente mediante una entrada operativa explícita.

El intento post-commit deberá invocar el procesamiento por `decision_id`.

Una excepción M6 posterior al commit no debe propagarse como si hubiera fallado la persistencia ya confirmada de Messaging/M5.

Los fallos se registrarán sin:

- plaintext;
- snippets;
- contenido descifrado;
- teléfonos;
- correos;
- domicilios;
- PIN;
- passwords;
- claves;
- secretos.

### 7.10. Backlog recuperable — comportamiento As-Built

`ModerationDecision` y `ModerationSignal` constituyen la fuente durable desde la cual M6 reconstruye trabajo recuperable.

Sólo son candidatas las decisiones que posean al menos una `ModerationSignal`.

La selección inicial puede sobreincluir decisiones ya procesadas, porque la autoridad para distinguir creación, replay, evidencia preexistente válida y estados incompatibles pertenece exclusivamente a `process_moderation_decision()`.

La recuperación reutiliza exactamente el mismo servicio idempotente empleado por el procesamiento ordinario; no existe una segunda implementación de normalización, correlación ni persistencia.

El management command As-Built:

- recorre candidatas en orden estable por `ModerationDecision.created_at` y UUID;
- invoca `process_moderation_decision()` una vez por candidata seleccionada;
- continúa ante fallos individuales mientras resulte seguro procesar las restantes candidatas del batch;
- aplica `--limit` a la cantidad máxima de **decisiones candidatas intentadas por ejecución**;
- reporta `candidatas`, `creadas`, `replays` y `fallidas`;
- no imprime contenido sensible.

La reejecución del command es segura por la idempotencia del servicio.

#### Limitación operativa conocida

La implementación M6 cerrada no pagina más allá del prefijo seleccionado antes de aplicar `--limit`. Por ello, una decisión antigua ya procesada puede volver a ser seleccionada y resolverse como replay en ejecuciones posteriores.

Con límites pequeños, un prefijo estable de decisiones antiguas ya completas puede consumir repetidamente el cupo de candidatas intentadas y retrasar indefinidamente candidatas pendientes posteriores.

Esta limitación fue observada y documentada durante M6.7/M6.8. No compromete la idempotencia ni la integridad de M5/M6, pero sí constituye deuda operativa de recovery que deberá endurecerse en una evolución posterior si se requiere garantizar progreso del backlog con batches pequeños.

La recuperación no crea alertas, no selecciona destinatarios, no entrega notificaciones y no modifica decisiones M5.

### 7.11. Observabilidad

Los logs de Risk podrán incluir identificadores y metadata técnica necesarios para diagnóstico, por ejemplo:

- `decision_id`;
- `signal_id`;
- `subject_child_id`;
- `counterparty_id`;
- `assessment_id`;
- `perspective_role`;
- `correlation_family`;
- `normalization_version`;
- `policy_version`;
- `assessment_rule_code`;
- `outcome`.

No deberán incluir:

- body del mensaje;
- texto descifrado;
- snippets detectados;
- teléfono;
- correo;
- domicilio;
- PIN;
- password;
- claves criptográficas;
- otros secretos.


---

## 8. Policy funcional `risk-policy-v1`

### 8.1. Versiones iniciales

La primera versión funcional de M6 utilizará:

- `normalization_version = risk-normalization-v1`;
- `policy_version = risk-policy-v1`.

Los nombres son identificadores persistidos y no deben modificarse una vez utilizados en datos durables.

Una evolución incompatible utilizará una versión nueva.

### 8.2. Alcance

`risk-policy-v1` trabaja exclusivamente con las reglas estructuradas actualmente producidas por M5.

No:

- analiza nuevamente texto;
- descifra mensajes;
- infiere intención;
- determina culpabilidad;
- diagnostica abuso, grooming, bullying o una condición clínica;
- correlaciona categorías arbitrarias;
- utiliza un score numérico.

`ESCALATED` significa únicamente que una regla explícita de M6 alcanzó su condición técnica de escalación.

### 8.3. Familias de correlación

Las familias iniciales serán:

- `DIRECT_THREAT`;
- `PERSONAL_INFORMATION`;
- `SEXUAL_REQUEST`;
- `CHILD_VULNERABILITY`.

Mapeo desde M5:

| `rule_code` M5 | `correlation_family` |
| --- | --- |
| `THREAT_DIRECT_KILL_V1` | `DIRECT_THREAT` |
| `THREAT_DIRECT_PHYSICAL_V1` | `DIRECT_THREAT` |
| `PERSONAL_EMAIL_EXPLICIT_V1` | `PERSONAL_INFORMATION` |
| `PERSONAL_PHONE_EXPLICIT_V1` | `PERSONAL_INFORMATION` |
| `PERSONAL_ADDRESS_EXPLICIT_V1` | `PERSONAL_INFORMATION` |
| `PERSONAL_REQUEST_EXPLICIT_V1` | `PERSONAL_INFORMATION` |
| `SEXUAL_IMAGE_REQUEST_V1` | `SEXUAL_REQUEST` |
| `SEXUAL_REQUEST_RECEIVED_V1` | `SEXUAL_REQUEST` |
| `VULNERABILITY_THREAT_RECEIVED_V1` | `CHILD_VULNERABILITY` |
| `VULNERABILITY_SELF_HARM_V1` | `CHILD_VULNERABILITY` |

Una regla M5 desconocida para `risk-normalization-v1` no debe recibir una interpretación heurística.

La incompatibilidad debe producir un error técnico recuperable y no una clasificación inventada.

### 8.4. Normalización de reglas prioritarias

Las reglas:

- `VULNERABILITY_THREAT_RECEIVED_V1`;
- `SEXUAL_REQUEST_RECEIVED_V1`;
- `VULNERABILITY_SELF_HARM_V1`;

producen:

- `subject_child = message_sender`;
- `perspective_role = SELF_REPORTED`.

El `counterparty` conserva al otro participante de la conversación únicamente como metadata conversacional.

`risk-policy-v1` no interpreta ese `counterparty` como la persona responsable de la situación relatada.

Estas reglas ya son `PRIORITY_SIGNAL` de M5.

Por lo tanto, M6 no exige recurrencia ni genera una nueva prioridad para habilitar su procesamiento futuro por M7.

La evaluación M6 puede resultar `NO_ESCALATION` sin disminuir ni cancelar la prioridad establecida por M5.

### 8.5. Normalización de conducta directa

Para:

- `THREAT_DIRECT_KILL_V1`;
- `THREAT_DIRECT_PHYSICAL_V1`;
- `SEXUAL_IMAGE_REQUEST_V1`;

se aplican las siguientes perspectivas.

#### CHILD → CHILD

Se producen dos perspectivas:

1. CHILD emisor:
   - `subject_child = message_sender`;
   - `perspective_role = ACTOR`;
   - `counterparty = otro CHILD`.

2. CHILD receptor:
   - `subject_child = receptor`;
   - `perspective_role = TARGET`;
   - `counterparty = message_sender`.

#### ADULT → CHILD

Se produce:

- `subject_child = CHILD`;
- `perspective_role = TARGET`;
- `counterparty = ADULT`.

Esto aplica tanto a `GUARDIAN_TO_CHILD` como a `AUTHORIZED_ADULT_TO_CHILD` cuando la regla correspondiente exista en ese scope.

#### CHILD → ADULT

Se produce:

- `subject_child = CHILD`;
- `perspective_role = ACTOR`;
- `counterparty = ADULT`.

Esto aplica tanto a `CHILD_TO_GUARDIAN` como a `CHILD_TO_AUTHORIZED_ADULT`.

Los términos `ACTOR` y `TARGET` describen únicamente el rol técnico de la perspectiva respecto de la regla aplicada al mensaje.

No constituyen una determinación jurídica ni una conclusión sobre intención.

### 8.6. Normalización de información personal

Las reglas:

- `PERSONAL_EMAIL_EXPLICIT_V1`;
- `PERSONAL_PHONE_EXPLICIT_V1`;
- `PERSONAL_ADDRESS_EXPLICIT_V1`;

no aportan metadata suficiente para determinar quién es titular del dato detectado.

Por lo tanto, `risk-normalization-v1` no atribuye propiedad del dato.

Para `CHILD_TO_CHILD` se produce una perspectiva `INVOLVED` para cada CHILD de la conversación.

Cada perspectiva utiliza al otro CHILD como `counterparty`.

Para `CHILD_TO_AUTHORIZED_ADULT` se produce:

- `subject_child = CHILD`;
- `perspective_role = INVOLVED`;
- `counterparty = ADULT`.

Para `AUTHORIZED_ADULT_TO_CHILD` se produce:

- `subject_child = CHILD`;
- `perspective_role = INVOLVED`;
- `counterparty = ADULT`.

`PERSONAL_REQUEST_EXPLICIT_V1` posee una semántica más específica porque M5 sólo la produce para `AUTHORIZED_ADULT_TO_CHILD`.

Para esa regla:

- `subject_child = CHILD`;
- `perspective_role = TARGET`;
- `counterparty = ADULT`.

### 8.7. Scope de correlación

`risk-policy-v1` no correlacionará roles diferentes entre sí.

Tampoco correlacionará familias diferentes.

Las recurrencias `ACTOR`, `TARGET` e `INVOLVED` serán específicas de la misma `counterparty`.

Por lo tanto, para recurrencia se requiere igualdad de:

- `subject_child`;
- `perspective_role`;
- `correlation_family`;
- `counterparty`.

Las perspectivas `SELF_REPORTED` no utilizan `counterparty` como dimensión de recurrencia, porque el otro participante de la conversación no representa necesariamente a la persona o situación relatada.

Aunque `counterparty` forme parte de la identidad material del `RiskAssessment` en M6-v1, para `SELF_REPORTED` se conserva únicamente como contexto conversacional. `risk-policy-v1` utiliza sólo la evidencia del trigger para ese camino directo y no combina autorreportes por contraparte.

`risk-policy-v1` no agregará recurrencia global entre múltiples counterparties.

Una evolución futura que necesite correlación global entre counterparties deberá introducir una nueva versión explícita y podrá requerir una evolución del esquema de persistencia.

### 8.8. Ventanas de recurrencia

`risk-policy-v1` utilizará dos ventanas máximas de event-time:

- ventana corta: `24h`;
- ventana sostenida: `7d`.

Los thresholds se cuentan sobre `ModerationDecision` distintas.

Una misma decisión sólo cuenta una vez para un mismo grupo aunque contenga múltiples `ModerationSignal`.

Estas ventanas son parámetros determinísticos de producto para el MVP académico.

No representan thresholds clínicos, legales ni científicamente validados.

### 8.9. Escalación por severidad de evento único

Determinadas reglas ordinarias de M5 tienen suficiente severidad estructurada para que M6 escale sin exigir recurrencia.

#### Amenaza directa de muerte

Si el evento contiene:

`THREAT_DIRECT_KILL_V1`

la evaluación produce:

- `outcome = ESCALATED`;
- `assessment_rule_code = DIRECT_KILL_SINGLE_EVENT_V1`.

Aplica a las perspectivas `ACTOR` y `TARGET` que correspondan según el scope.

No requiere una ocurrencia previa.

#### Solicitud sexual explícita de imagen

Si el evento contiene:

`SEXUAL_IMAGE_REQUEST_V1`

la evaluación produce:

- `outcome = ESCALATED`;
- `assessment_rule_code = SEXUAL_IMAGE_REQUEST_SINGLE_EVENT_V1`.

Aplica a las perspectivas `ACTOR` y `TARGET` que correspondan según el scope.

No requiere una ocurrencia previa.

`SEXUAL_IMAGE_REQUEST_V1` representa una conducta directa detectada por M5.

No debe confundirse con `SEXUAL_REQUEST_RECEIVED_V1`, que representa un relato del CHILD sobre una solicitud sexual recibida y ya posee `PRIORITY_SIGNAL` en M5.

En la policy M5 actual ambas detecciones son mutuamente excluyentes dentro de una misma evaluación.

Estas escalaciones no convierten la interpretación técnica en un diagnóstico sobre la situación.

Indican solamente que la regla estructurada de M5 alcanzó la condición de severidad configurada por `risk-policy-v1`.

### 8.10. Recurrencia de amenaza física directa

Para:

`THREAT_DIRECT_PHYSICAL_V1`

una perspectiva compatible produce `ESCALATED` cuando se cumple cualquiera de estas condiciones:

#### Recurrencia corta

Al menos:

`2 ModerationDecision distintas`

dentro de una ventana de event-time cuyo span sea:

`<= 24h`

Resultado:

- `outcome = ESCALATED`;
- `assessment_rule_code = DIRECT_PHYSICAL_REPEAT_24H_V1`.

#### Recurrencia sostenida

Si no se cumplió la regla anterior, al menos:

`3 ModerationDecision distintas`

dentro de una ventana de event-time cuyo span sea:

`<= 7d`

Resultado:

- `outcome = ESCALATED`;
- `assessment_rule_code = DIRECT_PHYSICAL_REPEAT_7D_V1`.

Sólo se cuentan decisiones compatibles que contengan:

`THREAT_DIRECT_PHYSICAL_V1`

y correspondan a la misma:

- `subject_child`;
- `perspective_role`;
- `counterparty`;
- `correlation_family = DIRECT_THREAT`.

`THREAT_DIRECT_KILL_V1` por sí sola no cuenta como ocurrencia para `DIRECT_PHYSICAL_REPEAT_24H_V1` ni para `DIRECT_PHYSICAL_REPEAT_7D_V1`.

Si una misma `ModerationDecision` contiene simultáneamente `THREAT_DIRECT_KILL_V1` y `THREAT_DIRECT_PHYSICAL_V1`, la evaluación del trigger se resuelve por precedencia mediante `DIRECT_KILL_SINGLE_EVENT_V1`, pero esa decisión puede contar una sola vez como ocurrencia física en una evaluación de recurrencia compatible porque contiene explícitamente `THREAT_DIRECT_PHYSICAL_V1`.

La amenaza directa de muerte se resuelve exclusivamente mediante su regla de severidad de evento único cuando no existe además una señal física directa que habilite el conteo de recurrencia física.

### 8.11. Recurrencia de información personal

Para la familia:

`PERSONAL_INFORMATION`

una perspectiva compatible produce `ESCALATED` cuando se cumple cualquiera de estas condiciones:

#### Recurrencia corta

Al menos:

`2 ModerationDecision distintas`

dentro de una ventana de event-time cuyo span sea:

`<= 24h`

Resultado:

- `outcome = ESCALATED`;
- `assessment_rule_code = PERSONAL_INFORMATION_REPEAT_24H_V1`.

#### Recurrencia sostenida

Si no se cumplió la regla anterior, al menos:

`3 ModerationDecision distintas`

dentro de una ventana de event-time cuyo span sea:

`<= 7d`

Resultado:

- `outcome = ESCALATED`;
- `assessment_rule_code = PERSONAL_INFORMATION_REPEAT_7D_V1`.

La recurrencia de `PERSONAL_INFORMATION` se mantiene separada por `perspective_role`.

Para perspectivas `INVOLVED`, pueden combinarse entre sí decisiones que contengan:

- `PERSONAL_EMAIL_EXPLICIT_V1`;
- `PERSONAL_PHONE_EXPLICIT_V1`;
- `PERSONAL_ADDRESS_EXPLICIT_V1`.

Por ejemplo:

- email explícito en una decisión;
- teléfono explícito en otra;
- domicilio explícito en otra.

Estas reglas pueden completar conjuntamente un threshold porque comparten:

- `perspective_role = INVOLVED`;
- `correlation_family = PERSONAL_INFORMATION`.

Para perspectivas `TARGET`, `risk-policy-v1` contempla actualmente:

`PERSONAL_REQUEST_EXPLICIT_V1`

Esta regla sólo correlaciona con otras decisiones compatibles que también contengan `PERSONAL_REQUEST_EXPLICIT_V1`.

Una decisión `PERSONAL_REQUEST_EXPLICIT_V1` no se combina con evidencia `INVOLVED` de email, teléfono o domicilio para completar un threshold.

Varias detecciones presentes en una misma `ModerationDecision` continúan contando como una sola ocurrencia.

En todos los casos, la recurrencia exige la misma:

- `subject_child`;
- `perspective_role`;
- `counterparty`;
- `correlation_family = PERSONAL_INFORMATION`.

### 8.12. Señales prioritarias de M5

`risk-policy-v1` no intenta reemplazar el significado de `PRIORITY_SIGNAL`.

Para las perspectivas `SELF_REPORTED` derivadas de señales prioritarias de M5:

- se persiste `RiskEvidence`;
- se persiste `RiskAssessment`;
- se preserva la trazabilidad;
- el resultado M6 por defecto será `NO_ESCALATION`.

Código:

`assessment_rule_code = M5_PRIORITY_DIRECT_PATH_V1`

Esto significa que M6 no necesita producir una escalación adicional para que esa señal tenga tratamiento prioritario posterior.

M7 deberá poder consumir la prioridad original de M5 directamente.

En particular, `SEXUAL_REQUEST_RECEIVED_V1` no se transforma en `SEXUAL_IMAGE_REQUEST_SINGLE_EVENT_V1`.

Permanece en el camino de prioridad directa de M5 y su evaluación Risk utiliza `M5_PRIORITY_DIRECT_PATH_V1`.

`risk-policy-v1` tampoco aplica thresholds adicionales de recurrencia a las perspectivas `SELF_REPORTED` derivadas de:

- `VULNERABILITY_THREAT_RECEIVED_V1`;
- `SEXUAL_REQUEST_RECEIVED_V1`;
- `VULNERABILITY_SELF_HARM_V1`.

Cada una conserva su `PRIORITY_SIGNAL` original de M5 desde la primera ocurrencia.

Las ocurrencias repetidas permanecen disponibles como evidencia estructurada durable, pero no generan un segundo `ESCALATED` de M6 en `risk-policy-v1`.

Esto evita convertir M6 en una compuerta o duplicación semántica del camino prioritario M5 → M7.

Una policy futura podrá utilizar recurrencia de `SELF_REPORTED` como contexto adicional mediante una nueva versión explícita, sin modificar evaluaciones históricas.

### 8.13. Resultado sin escalación

Cuando ninguna regla de severidad o recurrencia de `risk-policy-v1` se cumple:

- `outcome = NO_ESCALATION`;
- `assessment_rule_code = NO_ESCALATION_V1`.

Esto registra que la evaluación ocurrió.

No implica que la evidencia sea irrelevante ni que una futura decisión no pueda completar una ventana de recurrencia.

#### Snapshot persistido según resultado

Para reglas de severidad de evento único:

- `RiskAssessmentEvidence` contiene las evidencias compatibles derivadas de la `trigger_decision`;
- `window_start = window_end = trigger_decision.created_at`.

Para `M5_PRIORITY_DIRECT_PATH_V1`:

- se conserva únicamente el contexto estructurado correspondiente a la `trigger_decision`;
- `window_start = window_end = trigger_decision.created_at`.

Para una escalación de recurrencia de `24h`:

- se persiste el conjunto exacto de decisiones y evidencias pertenecientes a la ventana ganadora de `24h`;
- `window_start` y `window_end` corresponden al mínimo y máximo event-time de ese conjunto.

Para una escalación de recurrencia de `7d`:

- se persiste el conjunto exacto de decisiones y evidencias pertenecientes a la ventana ganadora de `7d`;
- `window_start` y `window_end` corresponden al mínimo y máximo event-time de ese conjunto.

Para `NO_ESCALATION` en una familia que posee reglas de recurrencia:

- se persiste la mejor ventana candidata de `7d` que contiene la `trigger_decision`;
- la selección utiliza las mismas reglas determinísticas de maximización y desempate definidas para las ventanas de Risk;
- se incluyen únicamente decisiones compatibles con la regla de recurrencia que se estaba evaluando;
- no se agregan evidencias de otras familias, roles, counterparties o reglas excluidas por la policy.

Aunque esa ventana no alcance el threshold de escalación, conservarla permite auditar el contexto estructurado que efectivamente fue examinado.

Si la única decisión compatible es la `trigger_decision`:

`window_start = window_end = trigger_decision.created_at`

### 8.14. Precedencia de reglas

Cuando más de una condición pueda aplicarse al mismo grupo, `risk-policy-v1` utilizará esta precedencia:

1. severidad de evento único;
2. recurrencia corta de `24h`;
3. recurrencia sostenida de `7d`;
4. camino prioritario directo M5;
5. `NO_ESCALATION`.

Una evaluación produce un único `assessment_rule_code`.

`RiskAssessmentEvidence` conserva el conjunto exacto de evidencia utilizado para justificar ese resultado.

### 8.15. Límites deliberados de `risk-policy-v1`

La primera policy no implementa:

- correlación entre familias distintas;
- correlación entre roles distintos;
- recurrencia global entre diferentes counterparties;
- ponderaciones numéricas;
- score acumulativo;
- decay matemático;
- inferencia sobre intención;
- diagnóstico de grooming;
- diagnóstico de bullying;
- diagnóstico clínico;
- análisis de contenido fuera de M5;
- alertas;
- destinatarios;
- entrega de notificaciones.

Estas capacidades sólo podrán incorporarse mediante una evolución explícita del contrato y una nueva versión cuando corresponda.

---

## 9. Contrato interno de implementación

### 9.1. Estructura prevista del módulo

M6 se implementará como un módulo Django independiente en `modules/risk`.

Estructura prevista:

- `__init__.py`;
- `apps.py`;
- `dto.py`;
- `enums.py`;
- `exceptions.py`;
- `locking.py`;
- `models.py`;
- `normalization.py`;
- `policy.py`;
- `services.py`;
- `migrations/`;
- `management/commands/`;
- `tests/`.

Responsabilidades:

- `enums.py`: enums persistentes y de dominio;
- `dto.py`: estructuras inmutables usadas durante normalización y evaluación;
- `exceptions.py`: jerarquía propia de errores Risk;
- `locking.py`: advisory locks exclusivos de M6;
- `models.py`: persistencia durable;
- `normalization.py`: transformación determinística M5 → perspectivas Risk;
- `policy.py`: implementación pura de `risk-policy-v1`;
- `services.py`: frontera transaccional, idempotencia y persistencia;
- `management/commands/`: recuperación operativa del backlog;
- `tests/`: pruebas unitarias, transaccionales y de integración.

La clasificación lingüística continúa siendo responsabilidad exclusiva de M5.

M6 no importará ni ejecutará las expresiones regulares de `modules.moderation.rules`.

### 9.2. Enums iniciales

M6 definirá al menos los siguientes enums.

#### RiskPerspectiveRole

Valores:

- `SELF_REPORTED`;
- `TARGET`;
- `ACTOR`;
- `INVOLVED`.

#### RiskCorrelationFamily

Valores:

- `DIRECT_THREAT`;
- `PERSONAL_INFORMATION`;
- `SEXUAL_REQUEST`;
- `CHILD_VULNERABILITY`.

#### RiskOutcome

Valores:

- `NO_ESCALATION`;
- `ESCALATED`.

Los valores persistidos forman parte del contrato histórico de M6.

No deberán renombrarse silenciosamente una vez utilizados en datos durables.

Un cambio incompatible requerirá una migración explícita o una nueva versión del contrato según corresponda.

### 9.3. DTO de perspectiva

`RiskPerspective` será un `dataclass(frozen=True)`.

Representará una perspectiva normalizada en memoria antes de persistirla como `RiskEvidence`.

Campos conceptuales:

- `source_signal_id`;
- `source_decision_id`;
- `subject_child_id`;
- `message_sender_id`;
- `counterparty_id`;
- `perspective_role`;
- `correlation_family`;
- `policy_scope`;
- `category`;
- `rule_code`;
- `protection_level`;
- `occurred_at`.

`occurred_at` deberá corresponder a `ModerationDecision.created_at`.

El DTO no contendrá referencias al body del mensaje ni información extraída del plaintext.

No contendrá:

- body;
- plaintext;
- ciphertext destinado a análisis semántico;
- snippets;
- teléfonos detectados;
- correos detectados;
- domicilios detectados;
- credenciales;
- secretos.

La normalización debe producir siempre el mismo conjunto ordenado de `RiskPerspective` para la misma evidencia M5 bajo una misma `normalization_version`.

### 9.4. DTO de evaluación

`RiskEvaluation` será un `dataclass(frozen=True)`.

Representará el resultado puro de aplicar `risk-policy-v1` a un grupo de correlación antes de persistir `RiskAssessment`.

Campos conceptuales:

- `outcome`;
- `assessment_rule_code`;
- `window_start`;
- `window_end`;
- evidencias seleccionadas para sustentar la evaluación.

Las evidencias utilizadas deberán conservar un orden determinístico.

`RiskEvaluation` no escribirá directamente en base de datos.

La evaluación de policy será una operación pura respecto de las perspectivas y parámetros recibidos.

La persistencia de:

- `RiskEvidence`;
- `RiskAssessment`;
- `RiskAssessmentEvidence`;

pertenece a la capa de servicios.

Esta separación permitirá probar `risk-policy-v1` sin depender de I/O ni de una transacción de base de datos.

### 9.5. Resultado del servicio

Siguiendo el patrón utilizado por Moderation, M6 expondrá un resultado inmutable de servicio denominado `RiskProcessingResult`.

Será un `dataclass(frozen=True)`.

Campos conceptuales:

- `decision`;
- `assessments`;
- `created`.

Semántica:

- `decision`: `ModerationDecision` procesada;
- `assessments`: tuple ordenada de `RiskAssessment` correspondientes a todos los grupos producidos por la decisión bajo las versiones activas;
- `created = True`: esta ejecución completó atómicamente el procesamiento del trigger creando todos sus `RiskAssessment` esperados y sus relaciones; puede reutilizar `RiskEvidence` que ya hubiera sido materializada legítimamente por evaluaciones anteriores;
- `created = False`: se resolvió un replay idempotente porque el trigger ya poseía toda su persistencia M6 esperada y compatible.

El orden de `assessments` será determinístico.

Una `ModerationDecision` sin `ModerationSignal` no requiere evaluación Risk.

Si el servicio se invoca explícitamente con una decisión sin señales:

- `assessments = ()`;
- `created = False`.

No se admitirá un conjunto parcial de `RiskAssessment` del trigger como replay válido.

La presencia previa de `RiskEvidence` sin assessments del propio trigger es un estado válido y recuperable, no un estado intermedio inválido.

Si existe solamente una parte de los `RiskAssessment` esperados para la decisión, o si sus relaciones de evidencia son incompletas o incompatibles, el servicio deberá tratarlo como estado inconsistente y no como `created = False`.

### 9.6. API pública interna

La entrada principal del módulo será:

`process_moderation_decision(decision_id) -> RiskProcessingResult`

Esta función constituye la frontera transaccional pública de M6.

Responsabilidades:

1. canonicalizar y validar `decision_id`;
2. cargar la `ModerationDecision`;
3. cargar todas sus `ModerationSignal`;
4. resolver el caso de decisión sin señales;
5. comprobar replay idempotente cuando exista persistencia completa;
6. normalizar las perspectivas del evento disparador;
7. construir sus grupos de correlación;
8. adquirir los locks Risk requeridos;
9. repetir dentro de la transacción el chequeo autoritativo de idempotencia;
10. consultar decisiones y señales compatibles ya committed;
11. construir los snapshots temporales;
12. ejecutar `risk-policy-v1`;
13. materializar la evidencia utilizada;
14. persistir evaluaciones y relaciones de evidencia;
15. devolver `RiskProcessingResult`.

El argumento público será un identificador de decisión.

El servicio volverá a cargar desde base de datos el estado durable requerido.

No recibirá como argumentos:

- body del mensaje;
- plaintext;
- detecciones reconstruidas por el caller;
- listas de señales confiadas al caller;
- timestamps aportados por el cliente;
- una versión de policy elegida por el cliente.

Las versiones activas de normalización y policy pertenecen al código desplegado.

M6 no expondrá inicialmente un endpoint HTTP público.

Los productores internos deberán referenciar el trabajo mediante `decision_id`.

Messaging será inicialmente productor post-commit.

M7 podrá consumir posteriormente resultados persistidos de Risk según su propio contrato.

### 9.7. Versiones activas

M6 utilizará inicialmente estas versiones:

- `RISK_NORMALIZATION_VERSION = "risk-normalization-v1"`;
- `RISK_POLICY_VERSION = "risk-policy-v1"`.

Estas constantes forman parte del código versionado.

No son secretos y no se configurarán mediante variables de entorno para permitir cambios silenciosos de comportamiento entre ejecuciones de una misma build.

La versión activa deberá poder identificarse mediante:

- código fuente;
- commit Git;
- imagen desplegada;
- documentación As-Built.

Una evolución incompatible de la normalización utilizará un nuevo `normalization_version`.

Una evolución incompatible de las reglas de correlación utilizará un nuevo `policy_version`.

Las versiones históricas persistidas no se reescriben cuando cambia la versión activa.

### 9.8. Jerarquía de excepciones

M6 definirá una jerarquía propia de errores de dominio.

Clases previstas:

- `RiskDomainError`;
- `RiskValidationError`;
- `RiskConfigurationError`;
- `RiskPolicyCompatibilityError`;
- `RiskStateError`;
- `RiskIdempotencyConflictError`.

`RiskDomainError` será la excepción base del módulo.

#### RiskValidationError

Representa una entrada o contrato interno inválido.

Ejemplos:

- `decision_id` no es un UUID válido;
- argumento con tipo incorrecto;
- objeto requerido no persistido;
- dato obligatorio ausente.

#### RiskConfigurationError

Representa una configuración funcional inválida del módulo Risk.

No representa un resultado de negocio ni una evaluación de riesgo.

#### RiskPolicyCompatibilityError

Será una especialización de `RiskConfigurationError`.

Se utilizará cuando las versiones activas no puedan interpretar de forma segura evidencia estructurada proveniente de M5.

Ejemplos:

- `rule_code` desconocido para `risk-normalization-v1`;
- combinación `policy_scope` + `rule_code` no contemplada por el contrato activo;
- enum M5 no soportado por la versión desplegada.

No se resolverá mediante:

- heurísticas;
- `NO_ESCALATION` silencioso;
- descarte silencioso de la señal.

La evidencia M5 permanecerá durable para permitir recuperación después de corregir la incompatibilidad.

#### RiskStateError

Representa un estado persistente incompatible con las invariantes de M6.

Ejemplos:

- `subject_child` no corresponde a un CHILD;
- participantes de `Conversation` incompatibles con `policy_scope`;
- conjunto parcial de `RiskAssessment` para un trigger donde el contrato exige atomicidad;
- relaciones `RiskAssessmentEvidence` faltantes o incompatibles con su evaluación;
- estado histórico imposible de reconstruir de forma determinística.

#### RiskIdempotencyConflictError

Representa persistencia existente bajo la misma clave lógica y versión cuyos datos no coinciden con el resultado determinístico esperado.

No se utilizará para un replay válido.

Un replay válido devuelve la persistencia histórica existente mediante `RiskProcessingResult(created=False)`.

Un conflicto de idempotencia indica una inconsistencia que debe investigarse y no corregirse sobrescribiendo silenciosamente datos históricos.

### 9.9. Integración post-commit

`process_moderation_decision()` es un servicio de dominio y puede elevar excepciones propias de Risk.

La integración con Messaging se realizará únicamente después de que la transacción que persistió M5 haya hecho commit correctamente.

El adaptador post-commit recibirá únicamente:

- `decision_id`.

No transportará:

- body del mensaje;
- plaintext;
- objetos `Message` mutables;
- detecciones reconstruidas en memoria;
- listas de señales proporcionadas por el caller.

El servicio Risk volverá a cargar desde base de datos toda la evidencia durable necesaria.

La integración post-commit deberá aislar sus fallos.

Una excepción de M6 no podrá convertirse en una respuesta que indique falsamente que falló una operación Messaging/M5 que ya fue committed.

El adaptador deberá capturar los errores de Risk, registrarlos mediante metadata técnica segura y permitir que la recuperación posterior vuelva a procesar la decisión.

También deberá aislar fallos inesperados de infraestructura o programación después del commit.

Estos fallos no se ignorarán silenciosamente:

- quedarán registrados;
- la evidencia M5 permanecerá durable;
- la decisión continuará siendo recuperable.

El mecanismo concreto de callback se elegirá de acuerdo con las capacidades de la versión de Django utilizada por HeyKids.

No se incorporará una cola externa únicamente para implementar M6.

### 9.10. Recuperación operativa — As-Built

M6 incorpora el management command:

`process_pending_risk`

Interfaz:

`python manage.py process_pending_risk --limit N`

Requisitos y comportamiento desplegado:

- `--limit` es obligatorio y debe ser mayor que cero;
- las candidatas son `ModerationDecision` con al menos una `ModerationSignal`;
- la query inicial puede sobreincluir decisiones ya procesadas;
- el orden es estable por `created_at` y UUID;
- `--limit N` limita la cantidad máxima de **candidatas intentadas** en esa ejecución;
- para cada candidata se invoca `process_moderation_decision()`;
- `created=True` incrementa `creadas`;
- `created=False` incrementa `replays`;
- un error individual incrementa `fallidas` y no impide continuar con las siguientes candidatas ya incluidas en el batch, salvo un fallo global que haga inseguro continuar;
- la salida operativa mínima es `candidatas=N creadas=N replays=N fallidas=N`;
- los logs técnicos no incluyen plaintext ni otros datos sensibles.

La autoridad sobre creación, replay, evidencia preexistente válida, estado parcial incompatible y conflicto de idempotencia permanece exclusivamente en `process_moderation_decision()`.

El command no implementa reglas de dominio alternativas.

La reejecución es segura gracias a la idempotencia del servicio.

La selección actual se realiza sobre el prefijo ordenado de candidatas antes de distinguir pendientes reales de replays. En consecuencia, batches pequeños pueden volver a intentar decisiones antiguas ya completas y producir starvation operativo de candidatas pendientes posteriores.

Esta es una limitación conocida del As-Built M6 y no se corrigió silenciosamente durante M6.8 para evitar alterar el contrato y el runtime ya validados. Una mejora futura podrá introducir paginación/selección progresiva conservando el servicio ordinario como única autoridad de dominio.

La recuperación no:

- crea alertas;
- selecciona destinatarios;
- entrega notificaciones;
- modifica decisiones M5.

Es exclusivamente un mecanismo operativo para completar persistencia M6 faltante, detectar estados incompatibles o recuperar trabajo post-commit fallido.

---

## 10. Seguridad y privacidad

M6 continuará el principio de minimización de datos establecido en M5.

Risk trabaja con metadata estructurada y no necesita acceso al contenido del mensaje para correlacionar recurrencia o severidad.

### 10.1. Datos permitidos

M6 podrá persistir metadata técnica necesaria para su función, incluyendo:

- identificadores de decisiones y señales;
- identificadores de participantes;
- `subject_child`;
- `counterparty`;
- `perspective_role`;
- `correlation_family`;
- `policy_scope`;
- `category`;
- `rule_code`;
- `protection_level`;
- timestamps server-side;
- versiones de normalización y policy;
- outcome y regla de evaluación.

Esta metadata deberá limitarse a lo necesario para correlación, auditoría e idempotencia.

`message_sender` puede utilizarse durante normalización y evaluación, pero no se duplicará en `RiskEvidence`.

Cuando sea necesario, se obtiene desde la fuente durable M5 mediante:

`RiskEvidence.source_signal → ModerationDecision.sender`

### 10.2. Datos prohibidos

M6 no almacenará ni utilizará para correlación:

- body del mensaje;
- plaintext descifrado;
- snippets coincidentes;
- ciphertext como entrada semántica;
- teléfono detectado;
- correo detectado;
- domicilio detectado;
- PIN;
- password;
- refresh tokens;
- claves criptográficas;
- secretos de infraestructura.

M6 tampoco descifrará `Message` para intentar resolver ambigüedades de normalización.

Cuando la metadata de M5 no permita determinar una interpretación con seguridad, M6 conservará una perspectiva conservadora como `INVOLVED` o producirá un error explícito de compatibilidad, según corresponda.

No inferirá información ausente a partir del contenido cifrado.

### 10.3. Logs

Los logs de Risk podrán contener metadata técnica necesaria para diagnóstico, por ejemplo:

- `decision_id`;
- `signal_id`;
- `subject_child_id`;
- `counterparty_id`;
- `assessment_id`;
- `perspective_role`;
- `correlation_family`;
- `normalization_version`;
- `policy_version`;
- `assessment_rule_code`;
- `outcome`.

Los logs no deberán incluir contenido sensible ni material criptográfico.

Los errores deberán ser suficientemente descriptivos para operación técnica sin copiar contenido del mensaje.

### 10.4. Inmutabilidad y trazabilidad

M6 no modifica:

- `ModerationDecision`;
- `ModerationSignal`;
- `Message`;
- decisiones de entrega de M5.

Las relaciones con M5 utilizarán `PROTECT` cuando corresponda para preservar trazabilidad histórica.

Una evaluación Risk nueva no sobrescribe evaluaciones históricas producidas bajo otra versión.

Los cambios de normalización o policy generan nueva persistencia versionada.

### 10.5. Separación entre Risk y Alerts

M6 no crea alertas.

Un `RiskAssessment(outcome=ESCALATED)` expresa únicamente que una regla técnica de Risk alcanzó su condición configurada.

No significa:

- alerta creada;
- destinatario seleccionado;
- notificación enviada;
- notificación entregada;
- alerta leída.

Estas responsabilidades pertenecen a M7.

M6 puede producir `ESCALATED` nuevamente en triggers posteriores cuando cada nueva evaluación satisfaga una regla de `risk-policy-v1`. Eso no significa que M7 deba crear una alerta nueva por cada assessment: deduplicación, agrupación, re-alertado y ciclo de vida pertenecen al contrato de M7.

De forma independiente, una `PRIORITY_SIGNAL` de M5 tampoco significa por sí misma que una alerta haya sido enviada.

M7 deberá definir explícitamente:

- condiciones de creación de alertas;
- destinatarios autorizados;
- persistencia de estado;
- intentos de entrega;
- reintentos;
- estados de entrega y lectura.

### 10.6. Seguridad infantil y adultos potencialmente implicados

La existencia de una relación de tutoría o autorización no implica que sea siempre seguro enviar automáticamente a ese adulto todo el contenido o toda alerta relacionada con un CHILD.

Un adulto autorizado podría estar implicado en la situación que originó una señal.

Por lo tanto, M6 no seleccionará destinatarios ni realizará inferencias sobre qué adulto debe ser informado.

La resolución de este problema pertenece al diseño seguro de M7.

Hasta que exista un flujo de alertas que contemple este riesgo, las validaciones integrales de M6/M7 se realizarán exclusivamente con datos sintéticos.

No se utilizarán menores reales para validar un flujo que pueda notificar automáticamente a un adulto potencialmente implicado.

### 10.7. Ausencia de diagnósticos

M6 produce evaluaciones técnicas de recurrencia y severidad basadas en reglas explícitas.

No produce diagnósticos.

En particular, `ESCALATED` no debe presentarse como prueba de:

- abuso;
- grooming;
- bullying;
- intención delictiva;
- riesgo clínico;
- autolesión confirmada;
- culpabilidad;
- veracidad o falsedad de un relato.

Cualquier capa posterior deberá conservar esta distinción semántica.

---

## 11. Roadmap de implementación M6

### M6.0 — Contrato técnico — CERRADO

Objetivo:

- definir frontera M5/M6/M7;
- definir perspectivas Risk;
- definir persistencia;
- definir idempotencia;
- definir concurrencia;
- definir event-time;
- definir `risk-normalization-v1`;
- definir `risk-policy-v1`;
- definir API interna;
- definir recuperación operativa.

Estado esperado al cierre:

- documentación validada;
- sin código runtime nuevo;
- sin migraciones;
- sin cambios de staging.

### M6.1 — Scaffold de dominio — CERRADO

Implementar:

- `modules.risk`;
- `apps.py`;
- `enums.py`;
- `dto.py`;
- `exceptions.py`;
- constantes de versión.

Pruebas:

- enums;
- DTOs inmutables;
- jerarquía de excepciones;
- contrato de versiones.

### M6.2 — Persistencia — CERRADO

Implementar:

- `RiskEvidence`;
- `RiskAssessment`;
- `RiskAssessmentEvidence`;
- constraints;
- índices;
- migración inicial.

Pruebas:

- unicidad;
- consistencia de campos;
- relaciones `PROTECT`;
- constraints;
- ausencia de contenido sensible.

### M6.3 — Normalización — CERRADO

Implementar:

- resolución de participantes;
- `subject_child`;
- `message_sender`;
- `counterparty`;
- `perspective_role`;
- `correlation_family`;
- mapping completo desde reglas M5 soportadas.

Pruebas dirigidas para:

- `CHILD_TO_CHILD`;
- `CHILD_TO_GUARDIAN`;
- `GUARDIAN_TO_CHILD`;
- `CHILD_TO_AUTHORIZED_ADULT`;
- `AUTHORIZED_ADULT_TO_CHILD`;
- reglas prioritarias;
- información personal ambigua;
- regla desconocida.

### M6.4 — Policy determinística — CERRADO

Implementar el evaluador puro de `risk-policy-v1`.

Cubrir:

- `DIRECT_KILL_SINGLE_EVENT_V1`;
- `SEXUAL_IMAGE_REQUEST_SINGLE_EVENT_V1`;
- `DIRECT_PHYSICAL_REPEAT_24H_V1`;
- `DIRECT_PHYSICAL_REPEAT_7D_V1`;
- `PERSONAL_INFORMATION_REPEAT_24H_V1`;
- `PERSONAL_INFORMATION_REPEAT_7D_V1`;
- `M5_PRIORITY_DIRECT_PATH_V1`;
- `NO_ESCALATION_V1`;
- precedencia;
- ventanas temporales;
- desempates determinísticos.

### M6.5 — Servicio transaccional y concurrencia — CERRADO

Implementar:

- advisory locks exclusivos de Risk;
- adquisición ordenada por UUID de CHILD;
- `process_moderation_decision()`;
- replay idempotente;
- snapshot de evidencia M5 ya committed;
- persistencia atómica;
- `RiskProcessingResult`.

Pruebas:

- dos workers sobre la misma decisión;
- decisiones concurrentes del mismo CHILD;
- dos CHILD adquiridos en orden inverso;
- ausencia de duplicados;
- ausencia de deadlocks;
- `RiskEvidence` preexistente sin assessments del trigger se reutiliza como estado válido;
- conjunto parcial de assessments del trigger se detecta como error.

### M6.6 — Integración post-commit y recuperación — CERRADO

Implementar:

- integración Messaging → Risk después del commit;
- aislamiento de fallos;
- logging seguro;
- `process_pending_risk`;
- `--limit`;
- contadores operativos.

Pruebas:

- falla M6 no revierte M5;
- recuperación posterior;
- replay;
- decisión sin señales;
- una decisión fallida no impide continuar con las candidatas posteriores ya seleccionadas para el batch, salvo fallo global;
- `--limit` limita candidatas intentadas por ejecución;
- contadores `candidatas`, `creadas`, `replays` y `fallidas`;
- limitación conocida de starvation operativo con batches pequeños documentada para hardening futuro.

### M6.7 — Regresión y hardening — CERRADO

Validar:

- múltiples señales de una misma decisión cuentan una sola vez;
- commits fuera de orden no pierden recurrencia observable;
- límite exacto de `24h`;
- límite exacto de `7d`;
- misma counterparty correlaciona;
- distinta counterparty no se mezcla;
- roles distintos no se mezclan;
- familias distintas no se mezclan;
- prioridad M5 no depende de M6;
- no existe plaintext en modelos ni logs;
- regresión M4.5/M5;
- suite backend completa;
- `makemigrations --check`;
- `manage.py check`.

### M6.8 — Staging y cierre — CERRADO

Antes del despliegue:

- backup PostgreSQL;
- referencia de rollback de imagen;
- build candidata identificada;
- gate local verde.

En staging:

- aplicar migraciones Risk;
- ejecutar checks;
- realizar smoke con datos sintéticos;
- validar severidad de evento único;
- validar recurrencia;
- validar replay;
- validar recuperación;
- validar persistencia tras reboot;
- revisar logs.

Al cierre:

- actualizar este documento a As-Built Final;
- registrar evidencia de staging;
- realizar commit de cierre;
- crear tag de versión M6.

---

## 12. Definition of Done de M6 — VERIFICADA

M6 podrá considerarse cerrado únicamente cuando se cumplan todas las condiciones siguientes.

### 12.1. Implementación

- el módulo `modules.risk` existe y está integrado en Django;
- `risk-normalization-v1` está implementada;
- `risk-policy-v1` está implementada;
- existen `RiskEvidence`, `RiskAssessment` y `RiskAssessmentEvidence`;
- existen migrations válidas y aplicables;
- existe `process_moderation_decision()`;
- existe recuperación operativa mediante `process_pending_risk`.

### 12.2. Correctitud funcional

Debe quedar validado que:

- una `ModerationDecision` con múltiples señales no simula múltiples ocurrencias;
- los grupos se construyen por `subject_child`, `counterparty`, `perspective_role` y `correlation_family`;
- las recurrencias que lo requieren respetan `counterparty`;
- roles diferentes no se correlacionan en `risk-policy-v1`;
- familias diferentes no se correlacionan en `risk-policy-v1`;
- `THREAT_DIRECT_KILL_V1` aplica severidad de evento único;
- `SEXUAL_IMAGE_REQUEST_V1` aplica severidad de evento único;
- amenaza física recurrente respeta thresholds de `24h` y `7d`;
- información personal recurrente respeta thresholds de `24h` y `7d`;
- los límites exactos de ventana están cubiertos por pruebas;
- commits fuera de orden no hacen perder recurrencia observable;
- los desempates temporales son determinísticos.

### 12.3. Idempotencia y concurrencia

Debe quedar validado que:

- un replay válido no duplica persistencia;
- `RiskEvidence` preexistente materializada por otro assessment no se confunde con persistencia parcial inválida;
- un conjunto parcial de `RiskAssessment` del trigger o relaciones incompletas se detecta como estado inválido;
- dos workers sobre la misma decisión convergen en el mismo estado;
- dos decisiones concurrentes del mismo CHILD no generan duplicados;
- múltiples CHILD se lockean en orden determinístico;
- no se producen deadlocks en los escenarios cubiertos;
- las constraints de base de datos protegen la integridad final.

### 12.4. Separación M5 / M6 / M7

Debe mantenerse que:

- M5 continúa decidiendo la entrega preventiva del mensaje;
- M6 no modifica `delivery_decision`;
- M6 no vuelve a clasificar lingüísticamente mensajes;
- M6 no descifra `Message`;
- M6 no crea alertas;
- M6 no selecciona destinatarios;
- M6 no entrega notificaciones;
- una `PRIORITY_SIGNAL` de M5 no depende de M6 para su futuro tratamiento por M7;
- `NO_ESCALATION` de M6 no cancela una prioridad M5;
- múltiples `ESCALATED` de M6 no implican por sí mismos múltiples alertas M7.

### 12.5. Privacidad y seguridad

Debe quedar validado que:

- no existe plaintext en modelos Risk;
- no existe plaintext en logs Risk;
- no se persisten snippets;
- no se persisten teléfonos, correos o domicilios extraídos del texto;
- no se persisten credenciales ni secretos;
- M6 no intenta inferir semántica leyendo contenido cifrado;
- la ambigüedad de información personal se resuelve sin inventar titularidad;
- las pruebas integrales M6/M7 utilizan datos sintéticos hasta contar con un flujo seguro de alertas.

### 12.6. Recuperación operativa

Debe quedar validado que:

- una falla post-commit de M6 no revierte M5;
- una decisión fallida sigue siendo recuperable;
- `process_pending_risk` reutiliza el servicio ordinario;
- ejecutar repetidamente el command es seguro;
- `--limit` limita la cantidad máxima de candidatas intentadas por ejecución;
- una candidata fallida no impide continuar con las siguientes candidatas ya seleccionadas, salvo fallo global;
- los contadores `candidatas`, `creadas`, `replays` y `fallidas` son correctos;
- la reejecución sobre una candidata ya completa produce replay sin duplicar persistencia;
- el command no imprime contenido sensible;
- la posible starvation operativa con batches pequeños queda documentada como limitación conocida y deuda de hardening, sin presentarse como propiedad satisfecha por M6.

### 12.7. Regresión

Antes del cierre deben estar verdes:

- tests unitarios de Risk;
- tests transaccionales de Risk;
- tests de concurrencia de Risk;
- regresión M4.5;
- regresión M5;
- suite backend completa;
- `makemigrations --check`;
- `manage.py check`.

No se considerará M6 cerrado con tests Risk verdes pero regresiones M4.5/M5 rotas.

### 12.8. Staging

Antes del cierre deben existir:

- backup PostgreSQL previo al despliegue;
- referencia de rollback de imagen;
- imagen candidata identificada;
- migraciones Risk aplicadas;
- checks de Django limpios;
- smoke con datos sintéticos;
- evidencia de severidad de evento único;
- evidencia de recurrencia;
- evidencia de replay;
- evidencia de recovery command;
- persistencia validada después de reboot;
- revisión de logs sin contenido sensible.

### 12.9. Documentación y versionado

Al cierre:

- este documento debe actualizarse de contrato objetivo a As-Built Final;
- debe reflejar exactamente el código desplegado;
- deben documentarse desviaciones respecto de M6.0;
- deben registrarse evidencias de pruebas y staging;
- debe existir commit de cierre;
- debe existir tag de versión M6;
- local, remoto y staging deben quedar alineados según el procedimiento de cierre del proyecto.

M6 cumple la Definition of Done técnica y operativa documentada para el alcance cerrado. El commit documental de cierre y el tag `m6-risk-v1.0` formalizan esta versión sin modificar el runtime ya validado.

---

## 13. Evidencia As-Built de cierre

### 13.1. Checkpoints y commits principales

Dependencia cerrada al iniciar M6:

```text
b2593d8952e66089aa6310af1e1eeb787df9f442
tag: m5-moderation-v1.0
```

Commits funcionales de M6:

```text
3e7e430 docs: definir contrato técnico M6 risk
2c5f213 feat: crear scaffold de dominio M6 risk
a7ba985 feat: implementar persistencia M6 risk
6c638f5 feat: implementar normalizacion M6 risk
32dc972 feat: implementar policy deterministica M6 risk
5513e95 feat: implementar servicio transaccional M6 risk
a268bcb feat: integrar M6 risk post-commit y recuperación
056a81a test: endurecer regresión y privacidad M6 risk
```

Checkpoint funcional desplegado y validado:

```text
056a81a42822949af06b0706e1fe2b5502d901a8
```

Antes de M6.8, `feat/m6-risk`, `origin/feat/m6-risk` y el código usado para construir la candidata coincidían exactamente en ese SHA.

### 13.2. Evidencia de validación local

El cierre local previo al despliegue dejó verdes los gates relevantes:

```text
Risk completo:                         102/102 OK
Messaging + Moderation regression:     467/467 OK
Backend completo:                     1565/1565 OK
makemigrations --check:               No changes detected
manage.py check:                      OK
git diff --check:                     OK
```

La validación incluyó pruebas unitarias, transaccionales y de concurrencia; commits fuera de orden; límites exactos de `24h` y `7d`; separación por `counterparty`, rol y familia; múltiples señales de una misma decisión; prioridad M5 independiente de M6; replay; privacidad de modelos y logs; ausencia de duplicados y ausencia de deadlocks en los escenarios cubiertos.

### 13.3. Backup y rollback pre-M6

Antes del despliegue se creó el backup PostgreSQL:

```text
/opt/heykids/staging/backups/postgres-pre-m6-20260930-204904.dump
```

SHA256:

```text
bcf5e96be460d078c0531d35e6b268fdad71d2b26149fc5f58f3007de5da42eb
```

El archivo fue verificado mediante `pg_restore --list`; correspondió a un dump CUSTOM de PostgreSQL 18.6.

La imagen previa a M6 quedó preservada como rollback explícito:

```text
heykids-staging-backend:rollback-pre-m6-m5-b5b95e0
sha256:b8ba9e0008ce85735a02dffc314f7b6b62aac6e59141eb0f822ca294d0610f56
```

### 13.4. Imagen candidata y migración

La candidata M6 fue construida desde `056a81a42822949af06b0706e1fe2b5502d901a8`:

```text
heykids-staging-backend:m6-056a81a
sha256:cdf609c5015eb5c313cdc203d3612eae210ea7f8e1cef7b165c012cc5ec9adcd
```

La imagen conserva la label:

```text
org.opencontainers.image.revision=056a81a42822949af06b0706e1fe2b5502d901a8
```

El preflight de la candidata verificó:

- `manage.py check` limpio;
- `risk.0001_initial` como migración Risk pendiente esperada;
- plan de migración sin operaciones ajenas inesperadas;
- disponibilidad del command `process_pending_risk`;
- backend M5 aún intacto antes del cutover.

Se aplicó exitosamente:

```text
risk
 [X] 0001_initial
```

Luego la candidata fue promovida a `heykids-staging-backend:latest` y se recreó únicamente el backend. PostgreSQL y Redis no fueron recreados durante el cutover.

### 13.5. Smoke funcional en staging

El health check posterior al despliegue confirmó:

```json
{"status":"ok","services":{"django":"ok","postgres":"ok","redis":"ok"}}
```

Antes de crear datos sintéticos, staging contenía:

```text
moderation_decisions=5
moderation_signals=3
decisions_with_signals=3
risk_evidence=0
risk_assessments=0
risk_links=0
```

Las tres decisiones históricas con señales se conservaron fuera del procesamiento sintético de M6.

El smoke utilizó exclusivamente alias `m6.smoke.*`.

#### Severidad de evento único

Una decisión sintética con `THREAT_DIRECT_KILL_V1` produjo:

```text
DIRECT_KILL_SINGLE_EVENT_V1
outcome=ESCALATED
```

#### Recurrencia física

Dos decisiones sintéticas `THREAT_DIRECT_PHYSICAL_V1`, separadas por dos horas y pertenecientes al mismo grupo de correlación, produjeron:

```text
DIRECT_PHYSICAL_REPEAT_24H_V1
outcome=ESCALATED
```

La evidencia previa estaba committed en M5 y no había sido procesada previamente como trigger Risk. El procesamiento del trigger posterior la materializó y utilizó correctamente como contexto durable.

#### Replay directo

Reprocesar el mismo trigger devolvió `created=False`, reutilizó los mismos assessments y no incrementó `RiskEvidence`, `RiskAssessment` ni `RiskAssessmentEvidence`.

#### Recovery command

Se creó una candidata sintética con event-time anterior a las candidatas históricas para aislar la prueba del command.

Primera ejecución:

```text
candidatas=1 creadas=1 replays=0 fallidas=0
```

Segunda ejecución:

```text
candidatas=1 creadas=0 replays=1 fallidas=0
```

La segunda ejecución confirmó la semántica idempotente y, al mismo tiempo, evidenció la limitación As-Built de selección por prefijo cuando `--limit` es pequeño.

Las tres decisiones históricas M5 permanecieron sin `RiskEvidence` durante la validación.

Estado sintético al finalizar los smokes:

```text
RiskEvidence=8
RiskAssessment=6
RiskAssessmentEvidence=8
historical_m5_risk_evidence=0
```

### 13.6. Reboot y persistencia

Se realizó un reboot completo de la VPS.

La unidad `heykids-staging.service` estaba `enabled` y `active`, esperó los servicios dependientes y recuperó automáticamente el backend de staging.

Después del reboot:

```text
backend   healthy
postgres  healthy
redis     healthy
```

El backend recuperado utilizó exactamente:

```text
sha256:cdf609c5015eb5c313cdc203d3612eae210ea7f8e1cef7b165c012cc5ec9adcd
revision=056a81a42822949af06b0706e1fe2b5502d901a8
```

El health check volvió a reportar Django, PostgreSQL y Redis en estado `ok`.

La migración `risk.0001_initial` permaneció aplicada y la persistencia sobrevivió sin cambios:

```text
evidence=8
assessments=6
links=8
risk_persistence=OK
historical_m5_risk_evidence=0
```

La revisión de logs del backend y de `heykids-staging.service` no mostró errores relevantes de Risk, excepciones, tracebacks ni fallos durante el arranque o los smokes.

### 13.7. Desviación documentada respecto del contrato de recovery más fuerte

Durante la evolución del documento se había especificado una semántica de recovery más fuerte: paginación progresiva, `--limit` medido por creaciones y ausencia de starvation por prefijos de replays/fallos.

El código finalmente desplegado en M6 no implementa esa variante. El As-Built real limita candidatas intentadas por ejecución y puede volver a seleccionar decisiones ya completas.

El cierre no oculta ni redefine retrospectivamente esa diferencia: se documenta como deuda operativa conocida. La integridad, atomicidad e idempotencia del servicio de dominio sí quedaron verificadas; lo pendiente es el progreso eficiente del backlog en presencia de batches pequeños.

### 13.8. Privacidad y frontera con M7

M6 cerrado mantiene la minimización definida desde el contrato:

- no persiste plaintext;
- no descifra `Message`;
- no vuelve a ejecutar clasificación lingüística;
- no persiste snippets ni datos personales extraídos del texto;
- no crea alertas;
- no selecciona destinatarios;
- no envía notificaciones.

Las `PRIORITY_SIGNAL` de M5 conservan su camino futuro directo hacia M7 y no dependen de una escalación M6.

M7 será responsable del contrato de alertas, selección segura de destinatarios, persistencia, entrega, reintentos y estados. Hasta validar ese flujo de destinatarios, las pruebas integrales continúan realizándose exclusivamente con datos sintéticos y no con menores reales.

### 13.9. Estado final del roadmap

```text
M6.0  Contrato técnico                         CERRADO
M6.1  Scaffold de dominio                     CERRADO
M6.2  Persistencia                            CERRADO
M6.3  Normalización                           CERRADO
M6.4  Policy determinística                   CERRADO
M6.5  Servicio transaccional y concurrencia   CERRADO
M6.6  Integración post-commit y recuperación  CERRADO
M6.7  Regresión y hardening                   CERRADO
M6.8  Staging y cierre                        CERRADO
```

La versión de cierre se identifica como `m6-risk-v1.0`. El milestone siguiente es M7 — Alerts & Notifications.
