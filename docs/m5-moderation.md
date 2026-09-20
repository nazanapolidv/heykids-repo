# M5 — Moderation
## Baseline de decisiones funcionales y preguntas abiertas

**Proyecto:** HeyKids!

**Fecha de corte:** 19/09/2026.

**Estado:** DISEÑO FUNCIONAL AVANZADO; diseño técnico, implementación, pruebas y staging NO iniciados.

**Dependencia:** M4 — Messaging 1:1 cerrado (`m4-messaging-v1.0`, `8cf8193`); ampliación familiar y doble tutela registradas en `docs/heykids-roadmap-post-m4.md`, pendientes de diseño e implementación.

**Carácter:** documento evolutivo de requisitos y decisiones. Los ejemplos y las reglas propuestas NO son detectores ya aprobados ni garantías de clasificación correcta.

---

## 1. Objetivo y separación entre módulos

M5 analizará preventivamente el **texto** de un nuevo mensaje mediante reglas determinísticas (sin IA en el MVP) y devolverá una decisión estructurada de entrega junto con señales de moderación. Deberá preservar la capacidad del menor para comunicar posibles situaciones de vulnerabilidad.

- **M4 — Messaging:** autorización, persistencia, cifrado, idempotencia, historial y entrega realtime; su implementación actual admite sólo CHILD↔CHILD.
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
- El menor podrá comunicar información necesaria para pedir ayuda a sus **propios** tutores a través del futuro chat CHILD↔ADULT autorizado. El canal no existe todavía en el M4 cerrado.
- Un relato grave sin divulgación de información prohibida puede entregarse con observación y señal prioritaria de acuerdo con la política de su categoría.
- No se aprueba por ahora redacción automática ni sustitución silenciosa del texto por una versión editada.
- La UI no debe decir «tus padres ya recibieron el aviso» si solamente se creó una señal, hay una alerta pendiente o la entrega falló. Si la ruta de alerta aún no está disponible, usar exclusivamente datos sintéticos y no habilitar este flujo para menores reales.

**Sin definición técnica todavía:** cómo representar el intento bloqueado sin `Message` entregable; cómo conservar evidencia estrictamente necesaria de un pedido de ayuda que contenga ubicación; cómo impedir señales/alertas duplicadas por reintentos; y qué comunicar si falla la persistencia o la entrega.

---

## 5. Políticas diferenciadas por tipo de conversación

| Conversación | Regla funcional |
|---|---|
| CHILD↔CHILD | Sólo participantes infantiles autorizados por Contacts; aplicar políticas de no divulgación personal y de prevención. |
| CHILD↔ADULT propio | Futuro chat permitido sólo si la relación de tutela específica está activa en Families; el menor puede pedir ayuda y facilitar datos necesarios a su tutor mediante ese canal. |
| CHILD↔adulto ajeno | No autorizado por ser ADULT ni por ser tutor de otro niño. |
| ADULT↔ADULT / grupos | Fuera del MVP. |

Los dos tutores con permisos activos sobre un menor podrán **supervisar también los chats individuales del menor con el otro tutor**. Esta decisión hace que el chat familiar NO sea privado frente al otro adulto. La implementación de acceso cruzado está pendiente y no se debe asumir resuelta por M4.

**Política para contenido ofensivo/sexual enviado por adultos en chat familiar:** falta definir alcance, medidas de bloqueo, trazabilidad y eventual tratamiento diferencial. «Chat de tutor propio» NO debe significar que cualquier contenido del adulto queda exento de moderación.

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

**Puerta de implementación:** antes de abrir una rama de M5, cerrar los contratos que condicionan autorización y decisión de entrega. Antes de utilizar mensajes de menores reales, validar el circuito efectivo de alertas, riesgos de acceso por tutores implicados, comunicación segura y manejo de fallos. M5 por sí solo NO satisface esta puerta.

---

## 8. Evidencia y estado

Al corte de este documento, las decisiones de M5 son **funcionales**. No se registran aquí nuevos commits, migraciones, tests ni despliegues de M5 porque todavía no existen. El tag `m4-messaging-v1.0` acredita únicamente M4.

**Próximo trabajo acordable:** auditar los contratos existentes de Families/Messaging para las extensiones, congelar el roadmap de implementación, definir el contrato técnico de Moderation y la política operativa de alertas antes de cualquier validación con menores reales.


---

# Adenda — Actualización de dependencias e integración con M4.5

**Fecha de corte:** 20/09/2026.

**Checkpoint de Messaging:** `c5c1c66`.

Esta sección actualiza el estado de las dependencias respecto de la baseline original de M5.

La mensajería familiar y las reglas de doble tutela ya fueron incorporadas al backend durante M4.5.

Las referencias anteriores que describen el chat familiar, la autorización adulto-menor o la supervisión HTTP como funcionalidades todavía inexistentes deben interpretarse como antecedentes históricos de diseño.

## A. Servicios actuales de Messaging

El backend dispone de dos servicios de envío:

- `modules.messaging.services.send_message()`: comunicación CHILD_CHILD.
- `modules.messaging.adult_message_services.send_child_adult_message()`: comunicación CHILD_ADULT.

Ambos implementan normalización, idempotencia, autorización transaccional, persistencia cifrada y publicación de eventos realtime después del commit.

La autorización efectiva de M4.5 se resuelve mediante `current_communication_authorization()`.

Las conversaciones adulto-menor admiten autorización histórica AAD v2 y AAD v3. Los mensajes históricos CHILD_CHILD conservan AAD v1.

## B. Contrato de integración pendiente de M5

Moderation deberá evaluar preventivamente el contenido de los mensajes nuevos antes de su persistencia como mensajes entregables.

La evaluación no reemplazará los servicios de autorización, cifrado, persistencia ni distribución de Messaging.

El punto definitivo de integración deberá respetar:

1. La normalización y validación de la solicitud.
2. La identidad del emisor y el alcance de la conversación.
3. La resolución de reintentos idempotentes.
4. La revalidación de la autorización actual.
5. La evaluación preventiva de mensajes nuevos.
6. La decisión de admisión o bloqueo.
7. La persistencia cifrada de los mensajes admitidos.
8. La publicación realtime posterior al commit.

Este orden es una referencia conceptual. La ubicación transaccional definitiva de Moderation, su persistencia y el tratamiento de fallos deberán resolverse durante el diseño técnico de M5.

El hook operacional `before_create` existente no constituye por sí mismo una decisión definitiva de autorización ni de moderación.

## C. Contratos que M5 debe definir antes de implementar

- Representación persistente de decisiones y mensajes bloqueados.
- Idempotencia de intentos bloqueados.
- Política de moderación diferenciada por modalidad de conversación y emisor.
- Combinación de decisiones de entrega y señales de protección.
- Comportamiento ante errores, timeouts y fallos de persistencia.
- Protección de plaintext y minimización de información sensible.
- Contrato estructurado de señales para los módulos posteriores.
- Política de acceso y protección de pedidos de ayuda.
- Respuesta HTTP para mensajes bloqueados y reintentos.
- Pruebas de concurrencia y compatibilidad con Messaging.

Estas decisiones no se consideran implementadas mediante la presente actualización documental.

## D. Alcance de seguridad

Una señal prioritaria de M5 no equivale a una alerta generada, enviada, entregada ni leída.

La entrega efectiva de alertas corresponde a M7.

La supervisión HTTP existente no garantiza confidencialidad frente a un tutor que pueda estar involucrado en una situación comunicada por un menor.

Antes de utilizar el sistema con menores reales será necesario validar el circuito efectivo de protección, los permisos de acceso, las alertas y el manejo de situaciones sensibles.
