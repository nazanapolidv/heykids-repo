# HeyKids! — M7 Alerts & Notifications
## Estado técnico consolidado, despliegue en staging, automatización y evidencias (15/10/2026)

| Campo | Detalle |
|---|---|
| Proyecto | HeyKids! — tesis / MVP académico. |
| Milestone | M7 — Alerts & Notifications (M7.1–M7.4). |
| Estado técnico | **Backend M7 desplegado y operativo en staging**, con `alerts.0003` aplicada, reconciliador y worker de entregas automatizados. Cierre de infraestructura/staging verificado; **no equivale a habilitación para menores reales**. |
| Fecha y alcance del checkpoint | **15/10/2026, Argentina (UTC−3)**; último registro de auditoría operativa observado alrededor de las 21:12. Estado puntual, no certificación de operación permanente. |
| Repositorio y documento canónico | `heykids-repo` / `docs/m7-alerts-notifications.md`. |
| Desarrollo publicado | `feat/m7-recipient-authorization` en `4ddf4b5`, disponible en `origin/feat/m7-recipient-authorization`. Este documento incorpora **cambios documentales posteriores**, pendientes de revisión y nuevo commit/push. |
| Staging comprobado | `staging/m7-alerts`, commit **`4ddf4b5`**; imagen activa `heykids-staging-backend:m7-4ddf4b5` (`sha256:842b4c758d762997ea4ec4c246d9b97d4f714c1c1b5f2746f303db0ac66f2db1`). |
| Rollback de imagen | `heykids-staging-backend:rollback-pre-m7-delivery-c7b272c` (`sha256:5d7caf40d2881eec39fab01e9980320140fac2c763de3801ca1a6193f03468ed`); conservada, **reversión no ensayada después de `0003`**. |
| Migraciones de staging | `alerts.0001`, `0002` y **`0003_m7_delivery_outbox` aplicadas**. |
| Regresiones de desarrollo | **171/171 Alerts**, 64,044 s; **1.756/1.756 globales**, 847,782 s (15/10). |
| Pruebas funcionales en VPS | **176/176 OK**, 41,516 s: PostgreSQL 18 y Redis 8 temporales sobre red Docker interna aislada. |
| Automatización observada | `heykids-alerts-reconcile.timer` activo/habilitado (cada 15 min); `heykids-alerts-delivery.timer` activo/habilitado (cada minuto), con ejecuciones automáticas `success`. |
| Pruebas pospuestas | **HTTP con JWT de adulto, entrega WebSocket con datos reales en staging, acuse de recepción en dispositivo y experiencia Web/Mobile**. |

> **Alcance de la evidencia.** Este documento diferencia los checkpoints históricos, las regresiones locales, las 176 pruebas funcionales en infraestructura aislada de la VPS y los smoke tests/ejecuciones systemd en la base real de staging (outbox vacío). Un `TRANSPORT_ACCEPTED` no prueba lectura ni recepción en el cliente. No consta integración de `4ddf4b5` a `main`, release productiva ni autorización para uso con menores reales. El **Manifiesto del Proyecto** sigue siendo la fuente de verdad funcional.

---

## 1. Objetivo y alcance

M7 proporciona al monolito modular un circuito de alertas originadas en **Moderation (M5)** y **Risk (M6)**. Conserva evidencia estructurada, registra los tutores existentes **en el instante del evento**, selecciona destinatarios con permisos vigentes, habilita consulta y marcado de lectura por API y publica avisos livianos mediante **Redis/Channels/WebSocket**, con una **outbox durable en PostgreSQL**.

La integración comprende conversaciones `CHILD↔CHILD` y `CHILD↔ADULT`. No sustituye los mecanismos de autorización de Messaging, Families y Contacts; se apoya en su compuerta transaccional compartida.

### 1.1. Capacidades implementadas, publicadas y desplegadas en staging

| Capacidad | Estado y evidencia |
|---|---|
| Captura histórica de audiencia y materialización M5/M6 | Implementada y probada; pertenecía al checkpoint previo de staging. |
| Coordinación post-commit y reconciliación de decisiones | Implementadas y probadas, con comando `reconcile_alerts`. |
| M7.2: selección de `AlertRecipient` con política R-04 | Implementada, con revocación y revalidación de elegibilidad. |
| M7.3: listado, detalle y marcado de lectura de alertas | Implementados en API REST, con autorización vigente y controles de caché. |
| M7.4-A/B: `AlertDelivery` y sincronización de outbox | Implementadas; migración nueva `alerts.0003_m7_delivery_outbox`. |
| M7.4-C: leasing, reintentos y cancelación | Implementados y probados sobre PostgreSQL. |
| M7.4-D: aviso técnico y consumidor WebSocket | Implementados sobre el grupo existente de Messaging. |
| M7.4-E/F: runner y comando controlado | Implementados; integración PostgreSQL con transporte simulado: **4/4 OK**. |
| M7.4-G: workers concurrentes | **4/4 OK**, con conexiones PostgreSQL independientes. |
| M7.4-H: Redis y WebSocket ASGI real | **3/3 OK**, incluyendo revocación durante el evento. |
| Regresión Alerts / regresión global del commit publicado | **163/163 / 1.748/1.748 OK** en el checkpoint original. |
| Auditoría A.1–A.4 del 15/10 | Worker/estados, reconciliación, Redis/WebSocket y documentación revisados; sin cambios funcionales exigidos por la auditoría. |
| Prueba de recuperación publicada | **3/3 OK** en `test_recipient_pipeline`: `reconcile_alerts` reconstruye grants y outbox sin duplicados; incluida en `4ddf4b5`. |
| Automatización de entregas instalada | `heykids-alerts-delivery.service/.timer`: un minuto, `flock`, timeout 3 minutos, lote 50 y preflight `0003`; **instalados, habilitados y con ejecuciones automáticas exitosas**. |
| Inspección de outbox publicada y desplegada | `inspect_alert_deliveries` de solo lectura, **7/7 pruebas OK**; consultas reales en staging con `total=0` y sin anomalías observadas. |
| Regresiones de desarrollo (15/10) | **171/171 Alerts OK**, 64,044 s, y **1.756/1.756 global OK**, 847,782 s, sobre código publicado en `4ddf4b5`. |
| Ejecución funcional en la VPS (15/10) | **176/176 OK**, 41,516 s, con PostgreSQL/Redis temporales en red aislada y limpieza solicitada al finalizar. |

### 1.2. Capacidades o evidencias todavía pendientes

- **API autenticada sobre staging:** comprobado `GET /api/v1/alerts/` sin token → **HTTP 401** y `/health/` → **HTTP 200**. El contrato JWT se inspeccionó (`AdultMobileLoginView`, `access`, `refresh`, `user`, encabezado `Bearer`, vida útil de 15 min), pero **la prueba HTTP con JWT real fue pospuesta por decisión del equipo**.
- **Entrega efectiva con datos en staging:** las tablas `Alert`, `AlertRecipient` y `AlertDelivery` tenían cero registros; las ejecuciones manuales/automáticas del worker procesaron cero trabajos. Los flujos con datos sintéticos/Redis/ASGI se probaron en ambientes aislados, no como entrega real al dispositivo en staging.
- **Recepción efectiva en el dispositivo:** `TRANSPORT_ACCEPTED` no equivale a recepción, visualización ni lectura; no existe acuse de extremo a extremo acreditado.
- **Push móvil externo, correo o SMS:** no son parte del contrato `WS_REFRESH` implementado.
- **Frontend Web/Mobile:** integración de listado, lectura, `alerts.refresh` y resincronización tras reconexión por coordinar.
- **Alarmas automáticas y atención de `EXHAUSTED`:** existe inspección manual pero no un sistema de alertamiento/guardia probado.
- **Protección infantil y gobierno de datos:** pendiente revisar R-04 ante tutela insegura o violencia intrafamiliar, confidencialidad, retención, escalamiento y recuperación de desastres antes de usos reales.

**Semántica obligatoria:** una decisión de moderación, una alerta persistida, una concesión de acceso, una publicación aceptada por Channels y una alerta leída son **eventos distintos**. No utilizar la expresión «tutor notificado» basándose únicamente en una publicación aceptada.

---

## 2. Arquitectura y flujo funcional

**Stack desplegado en staging:** Django/DRF, PostgreSQL 18 Alpine, Redis 8 Alpine, Django Channels, Uvicorn y Docker Compose sobre VPS, con systemd para reconciliación y entregas. El módulo de Alerts forma parte del monolito modular.

```text
Messaging: envío CHILD↔CHILD o CHILD↔ADULT
    │
    ├── Autorización existente de conversación / usuario
    └── Moderation M5: ModerationDecision y señales, si corresponde
           │
           ├── Captura de audiencia histórica M7 dentro de la transacción
           └── COMMIT PostgreSQL
                  │
                  └── callback post-commit robusto
                         ├── materialización M7 por M5
                         ├── procesamiento Risk M6
                         ├── materialización/enriquecimiento M7 por M6
                         └── selección de tutores históricos elegibles
                                └── AlertRecipient + AlertDelivery
                                     (misma transacción de autorización)
                                           │
                                           ▼
                                  Outbox PostgreSQL
                                           │
                           process_alert_deliveries --execute
                                           │
                           claim → publicar → completar intento
                                           │
                                Redis / Channels
                                           │
                          grupo messaging.user.{user_id}
                                           │
                      MessagingConsumer conectado y autorizado
                                           │
                         {"type":"alerts.refresh",
                          "version":1,"data":{}}
                                           │
                 Cliente consulta API REST autorizada para sincronizar

Recuperación de decisiones incompletas (otro mecanismo):
    reconcile_alerts --since ...
        └── reejecuta materialización, Risk y selección
            └── crea/reconcilia grants y outbox cuando corresponde
```

### 2.1. Componentes principales

| Ruta del repositorio | Responsabilidad |
|---|---|
| `heykids-backend/modules/messaging/services.py` | Integración de mensajes CHILD↔CHILD con moderación y M7. |
| `heykids-backend/modules/messaging/adult_message_services.py` | Integración CHILD↔ADULT. |
| `heykids-backend/modules/alerts/capture_services.py` y `capture_integration.py` | Captura histórica dentro de la transacción original. |
| `heykids-backend/modules/alerts/materialization_services.py` | Alertas/evidencias idempotentes según M5/M6. |
| `heykids-backend/modules/alerts/integration.py` | Orquestación post-commit, incluida selección de destinatarios. |
| `heykids-backend/modules/alerts/recipient_services.py` | Candidatos, concesiones, revocación y sincronización de outbox. |
| `heykids-backend/modules/alerts/read_services.py` | Autorización actual, consulta y marcado de lectura. |
| `heykids-backend/modules/alerts/api/` | Serializers, permisos, vistas y rutas REST. |
| `heykids-backend/modules/alerts/delivery_processing_services.py` | Selección de trabajos, leases, reintentos y cierre transaccional. |
| `heykids-backend/modules/alerts/delivery_runner.py` | Orquestación del lote sin mantener transacciones abiertas durante la publicación. |
| `heykids-backend/modules/alerts/realtime.py` | Publicación técnica por Channels. |
| `heykids-backend/modules/alerts/realtime_services.py` | Revalidación de permisos antes de entregar un aviso al socket. |
| `heykids-backend/modules/messaging/consumers.py` | Consumidor existente; nuevo handler interno `internal_alerts_refresh`. |
| `heykids-backend/modules/alerts/management/commands/reconcile_alerts.py` | Recuperación de decisiones de moderación. |
| `heykids-backend/modules/alerts/management/commands/process_alert_deliveries.py` | Inspección de candidatos (dry-run) y procesamiento explícito de la outbox. |
| `heykids-backend/modules/alerts/management/commands/inspect_alert_deliveries.py` | Estadísticas agregadas de solo lectura, publicadas y verificadas en staging. |
| `deploy/systemd/heykids-alerts-reconcile.{service,timer}` | Automatización documentada para la reconciliación anterior. |
| `deploy/systemd/heykids-alerts-delivery.{service,timer}` | Unidades nuevas de publicación instaladas en staging y habilitadas tras smoke manual. |

### 2.2. Fronteras transaccionales

- La captura histórica se persiste en la transacción original de Messaging, antes de confirmar la decisión. No se recaptura al reintentar una decisión anterior.
- `transaction.on_commit(..., robust=True)` dispara el procesamiento posterior; su fallo no deshace un mensaje ya confirmado.
- Materialización, Risk y selección se intentan por separado. Una excepción se registra sin incluir el contenido del mensaje; el resultado fallido requiere reconciliación posterior.
- La selección de destinatarios y la creación de outbox ocurren bajo `authorization_transaction()`, que adquiere una compuerta global transaccional de PostgreSQL **antes** de los locks de negocio.
- El envío mediante Channels se realiza fuera de esa transacción: PostgreSQL y Redis no constituyen una transacción distribuida. Los reintentos y leases cubren fallos, pero no garantizan entrega exactamente una vez.
- La revalidación final del WebSocket ocurre al consumir el evento técnico; la consulta REST vuelve a evaluar autorización vigente.

---

## 3. Persistencia, evidencia y autorización

### 3.1. Modelos de Alerts

La versión ampliada utiliza **seis modelos** principales:

| Modelo | Finalidad y garantía |
|---|---|
| `Alert` | Una alerta por `(trigger_decision, subject_child)`; asociada al menor afectado. |
| `AlertEvidence` | Evidencia de señal M5 o evaluación M6; evita duplicar fuentes y no almacena texto plano del mensaje. |
| `AlertAudienceCapture` | Captura histórica por decisión/menor; `completed_at` permite distinguir captura completa de ausente/incompleta. |
| `AlertAudienceAtEvent` | Adulto y relación de tutela registrados al momento del evento, sin otorgar permisos por sí solos. |
| `AlertRecipient` | Concesión explícita por alerta y adulto, con candidato histórico asociado y eventual revocación. |
| `AlertDelivery` | Trabajo durable por concesión/canal, con estado, intentos, planificación, lease y resultado del transporte. |

`alerts.0001_initial` y `alerts.0002_alter_alertaudiencecapture_completed_at` pertenecen al despliegue anterior. **`alerts.0003_m7_delivery_outbox` se aplicó en PostgreSQL de staging el 15/10/2026**, con la creación de `alerts_alertdelivery`, restricciones e índices. La base persistente local de desarrollo no se migró para las pruebas: Django utilizó bases temporales.

### 3.2. Captura histórica y materialización

- `completed_at = NULL`: captura no certificada como completa; la ausencia de candidatos no puede deducirse de una captura faltante.
- `completed_at` no nulo: captura terminada, incluso con cero candidatos.
- En CHILD↔CHILD se capturan contextos separados para cada menor; en CHILD↔ADULT se captura el del menor participante.
- `PRIORITY_SIGNAL` de M5 puede materializar una alerta sin evaluación `ESCALATED` de Risk; M6 puede materializar o enriquecer cuando corresponde.
- La atribución de una alerta al menor sigue las perspectivas normalizadas M5/M6; **no** se crean automáticamente alertas para todos los menores de una conversación.
- La materialización puede repetirse sin duplicar la alerta lógica ni la evidencia.

### 3.3. R-04: destinatarios históricos con autorización vigente

La política funcional adoptada para M7.2 es **incluir a todos los tutores registrados históricamente que sigan autorizados**, no únicamente al tutor no participante de la conversación. Esto **incluye al adulto contraparte** de una conversación CHILD↔ADULT cuando también es tutor elegible del menor. No se incorporan adultos sin relación de tutela pertinente.

La selección exige, entre otras condiciones, cuenta adulta activa, familia activa, pertenencia vigente del menor y el tutor a esa familia, `GuardianRelationship` activa y coincidente con el candidato histórico, y evidencia completa de la alerta. Se comprueba la integridad de la captura y de las concesiones anteriores.

- Un candidato histórico **no equivale** a permiso de lectura.
- Un grant existente que pierde elegibilidad se revoca; un grant revocado **no se reactiva** por volver a resultar elegible.
- Los trabajos no terminales relacionados con una pérdida de autorización se cancelan; los estados terminales se conservan como historial.
- La lectura y la publicación requieren comprobaciones adicionales de autorización actual.

**Riesgo de protección infantil pendiente:** R-04 puede resultar inapropiada ante violencia intrafamiliar o tutela comprometida. La regla está implementada y probada como decisión funcional explícita del MVP, pero **no constituye una validación de seguridad para menores reales**. Revisar la política y los mecanismos de escalamiento antes de habilitar usos reales.

### 3.4. Privacidad de las alertas

- No incorporar texto plano, evidencias del mensaje ni secretos en el evento público del socket.
- No considerar la pertenencia actual a una familia suficiente para acceder a una alerta sin candidato histórico y grant válido.
- No registrar detalles de excepciones potencialmente sensibles en journal; los servicios registran categorías/tipos de error.
- La revocación de tutela afecta tanto la consulta como los avisos que todavía no superaron la comprobación de autorización.

---

## 4. API REST de consulta y lectura (M7.3)

**Base de rutas:** `/api/v1/alerts/`, registrada en `config/urls.py` e implementada bajo `modules.alerts.api`: `GET /api/v1/alerts/` (listado), `GET /api/v1/alerts/<uuid:alert_id>/` (detalle) y `POST /api/v1/alerts/<uuid:alert_id>/read/` (marcar lectura). Confirmadas en la VPS; la prueba HTTP autenticada quedó pospuesta.

Las vistas utilizan `IsAuthenticated`, `IsActiveAccount` e `IsAlertsAdult`, pero **ser adulto autenticado no concede acceso a ninguna alerta específica**. `read_services.py` revalida candidato, captura, pertenencia familiar, tutela vigente, grant no revocado y evidencia bajo la compuerta de autorización.

| Operación | Comportamiento demostrado |
|---|---|
| Listado | Devuelve únicamente alertas actualmente autorizadas; paginación y `next_offset` calculados sobre los resultados autorizados. |
| Detalle | Devuelve resumen autorizado o `404` opaco para una alerta inaccesible. |
| Marcar lectura | POST sin cuerpo adicional; registra la primera lectura de manera atómica e idempotente si continúa la autorización. |

Se aplican `Cache-Control: no-store, no-cache, max-age=0` y `Pragma: no-cache`. El resumen no expone texto plano ni evidencia original. La persistencia de `read_at` **no** implica que una publicación previa haya llegado al dispositivo.

**Fuera de este cierre:** interfaz Web/Mobile, acuse automático de lectura, reglas de presentación y cualquier mecanismo que revele contenido de riesgo sin controles de producto adicionales.

---

## 5. Outbox, transporte y recuperación de entregas (M7.4)

### 5.1. Outbox transaccional

`AlertDelivery` mantiene como fuente de verdad PostgreSQL, con una fila única por `AlertRecipient` y canal `WS_REFRESH`. La selección de destinatarios crea el trabajo en la misma transacción en que persiste la concesión. La base valida estados, canal, fechas de programación, contadores no negativos, lease y aceptación de transporte; el tope operativo de cinco intentos lo aplica el servicio de procesamiento. La relación con el grant utiliza protección referencial y conserva el historial.

**Estados de entrega:**

| Estado | Significado |
|---|---|
| `PENDING` | Trabajo creado, pendiente del primer intento. |
| `PROCESSING` | Adquirido por un worker con `lease_token` y vencimiento. |
| `RETRY` | Fallo de publicación; trabajo programado para reintento. |
| `TRANSPORT_ACCEPTED` | Channels aceptó la publicación, **no** hay prueba de recepción ni lectura. |
| `EXHAUSTED` | Se agotó el máximo de intentos definido. |
| `CANCELLED` | Trabajo cancelado, por ejemplo por pérdida de autorización. |

Los trabajos terminales no se reactivan automáticamente durante la sincronización. No se crea una segunda entrega para el mismo par concesión/canal.

### 5.2. Leasing, reintentos y concurrencia

- `get_due_alert_delivery_ids(limit=...)` identifica trabajos elegibles; el límite admitido es de **1 a 100**.
- `claim_alert_delivery(...)` revalida permisos y adquiere un lease dentro de la transacción de autorización; el lease previsto es de **120 segundos**.
- `complete_alert_delivery_attempt(...)` acepta solamente el token vigente; las confirmaciones de un worker que perdió o venció su lease no sobrescriben el estado nuevo.
- Hasta **5 intentos**; esperas exponenciales de **30, 60, 120 y 240 segundos** entre esos intentos. El servicio fija un tope general de **900 segundos**, que no se alcanza con el máximo actual de cinco intentos.
- La revocación puede cancelar trabajos pendientes, reintentos y leases activos; las confirmaciones tardías no restablecen autorización.
- Un fallo del proceso después de publicar y antes de confirmar puede provocar una nueva publicación cuando venza el lease. **El contrato es recuperable y admite duplicados; no es exactamente una vez.**

La batería M7.4-G acreditó competencia por el mismo trabajo, dos lotes concurrentes, rechazo de un token obsoleto y revocación confirmada antes de la adquisición, mediante conexiones PostgreSQL independientes (**4/4 OK**).

### 5.3. Redis/Channels y evento WebSocket

Se reutiliza `/ws/v1/messaging/`, autenticado con el ticket one-shot de Messaging. El worker publica un evento interno en el grupo individual `messaging.user.{id}`; el consumidor `internal_alerts_refresh` valida formato y autorización antes de emitir el siguiente evento externo:

```json
{"type":"alerts.refresh","version":1,"data":{}}
```

El aviso **no incluye** `alert_id`, `delivery_id`, `message_id`, texto plano ni metadatos de riesgo. El cliente debe realizar una consulta REST autorizada para recuperar el estado de alertas, inclusive cuando se reconecta.

Las pruebas M7.4-H utilizaron PostgreSQL temporal, Channel Layer Redis real y `ApplicationCommunicator` contra el ASGI del proyecto (**3/3 OK**): recepción autorizada, evento descartado tras revocación durante la verificación y persistencia de la alerta con cero sockets conectados.

**Límite de concurrencia auditado el 15/10:** la autorización se verifica en PostgreSQL y luego se libera su bloqueo antes de `send_json`. Una tutela podría revocarse entre esa verificación y el envío del aviso genérico. El evento no revela identificadores ni datos del menor; la API REST revalida permisos al consultar. Por tanto, se garantiza protección del acceso a los datos, **no supresión absoluta de todo aviso genérico** en esa carrera. Tampoco se garantiza entrega *exactly-once*.

### 5.4. Runner y comando operativo

`run_alert_delivery_batch(limit=50)` orquesta adquisición, publicación y cierre; no mantiene abierto el bloqueo de autorización mientras habla con Channels. Devuelve contadores `scanned`, `claimed`, `transport_accepted`, `transport_failed`, `skipped` y `completion_not_applied`.

```bash
# Inspección por defecto: NO adquiere ni publica.
python manage.py process_alert_deliveries --limit 50

# Ejecución real; habilitada en staging desde systemd (no duplicar manualmente).
# Uso manual solo bajo procedimiento operativo y coordinación con el timer.
python manage.py process_alert_deliveries --execute --limit 50
```

El flag `--execute` es obligatorio para publicar. Los fallos no confirmados se recuperan por vencimiento de lease y ejecuciones posteriores; el comando **no instala por sí mismo ninguna periodicidad**.

### 5.5. Límites del contrato de entrega

No existe garantía de que un socket esté conectado en el instante de la publicación. Redis puede aceptar un `group_send` sin receptores; la alerta sigue persistida y debe recuperarse por REST. Tampoco hay confirmación por parte del cliente, push móvil ni alarmas automáticas/guardia probadas para trabajos `EXHAUSTED` en este checkpoint. Existe inspección manual.

---

## 6. Reconciliación durable de decisiones (M7.4-3B2)

### 6.1. Propósito y diferencia frente al worker

**`reconcile_alerts` y `process_alert_deliveries` resuelven problemas diferentes:**

| Comando | Recupera | No hace |
|---|---|---|
| `reconcile_alerts` | Decisiones M5 persistidas con señales: Risk, materialización y selección de destinatarios/outbox cuando corresponda. | Publicar avisos WS directamente, reconstruir capturas históricas faltantes. |
| `process_alert_deliveries` | Publicación/reintentos de `AlertDelivery` ya creados. | Crear alertas o destinatarios ausentes. |

El reconciliador vuelve a invocar `process_alerts_and_risk_after_commit` para cada decisión elegible. Así puede recuperar una alerta materializada sin grants por un fallo transitorio de selección, **si** su decisión entra en el barrido, su captura histórica es íntegra y los tutores continúan autorizados. El **15/10/2026** se ejecutó una prueba adicional específica, `test_reconciliation_restores_missing_delivery_outbox`, que inyectó el fallo de selección después de materializar la alerta; luego invocó el comando real `reconcile_alerts` y comprobó concesiones y entregas recuperadas sin duplicados después de un segundo barrido. La suite del archivo finalizó **3/3 OK** sobre la base temporal de pruebas. Esta prueba se incorporó al commit publicado `4ddf4b5`. Por separado, se observó el timer de reconciliación de staging ejecutándose correctamente con `examinadas=0`; eso no constituye una prueba de recuperación con datos allí.

### 6.2. Semántica de la reconciliación

```bash
# Corte histórico documentado EXCLUSIVAMENTE para staging.
# Ejemplo de referencia; no ejecutarlo sin revisión del entorno.
python manage.py reconcile_alerts \
  --batch-size 100 \
  --since "2026-10-12T18:02:03.291316+00:00"
```

- `--since` es **obligatorio**, fecha ISO 8601 con zona horaria e inclusiva sobre `ModerationDecision.created_at`.
- Se consideran decisiones con **señales persistidas**, desde el corte hasta la hora inicial del barrido (`cutoff`).
- Paginación por `(created_at, pk)` para no repetir/omitir decisiones con la misma marca temporal dentro del recorrido.
- Cada decisión se procesa de forma idempotente; los fallos individuales no detienen las siguientes, pero el comando termina con error si hubo fallos.
- El corte es **fijo**, no una ventana móvil de quince minutos. Una nueva ejecución examina otra vez las decisiones posteriores al corte; esto favorece recuperación pero implica costo de barridos históricos creciente.
- Si falta una captura histórica íntegra, el reconciliador **no fabrica** tutelas pasadas: requiere intervención/diagnóstico separado.

### 6.3. Corte histórico de staging aprobado el 12/10/2026

Antes del despliegue original se observaron **7 decisiones M5 con señales** fechadas del 25 al 30/09/2026: 6 señales ordinarias y 1 prioritaria; 6 evaluaciones Risk (4 `ESCALATED`, 2 `NO_ESCALATION`). Se observaron **0** capturas, alertas, evidencias y destinatarios M7 para ese conjunto.

El **12/10/2026 a las 18:02:03.291316 UTC** se aplicó `alerts.0001` y se eligió ese instante como límite inferior conservador del reconciliador de staging. La decisión fue **no generar alertas retrospectivas para las siete decisiones**, porque no existe captura temporal fiable para reconstruir sus tutores. No se borraron esas decisiones ni sus evaluaciones M5/M6.

**El corte pertenece a ese entorno.** Para otra base o una futura reinstalación deberá aprobarse un corte propio; la lógica de `--since` no protege por sí misma otras rutas de creación ajenas al reconciliador.

---

## 7. Operación y automatización con systemd

### 7.1. Reconciliación de decisiones: activa en staging

Archivos: `deploy/systemd/heykids-alerts-reconcile.service` y `.timer`; unidades instaladas en `/etc/systemd/system/` en la VPS. Ejecución `Type=oneshot` bajo `/opt/heykids/staging/heykids-repo` mediante Docker Compose, con `flock` independiente, `TimeoutStartSec=12min`, salida en journald y corte histórico **fijo**:

```text
reconcile_alerts --batch-size 100 --since 2026-10-12T18:02:03.291316+00:00
```

Timer: `OnCalendar=*:0/15`, `Persistent=true`, `AccuracySec=1min`. Se deshabilitó durante el despliegue de M7.2–M7.4 y se reactivó después. En el checkpoint del **15/10/2026** se comprobó `active/enabled`, ejecución manual de recuperación por timer a las **20:53:56** y nueva ejecución automática a las **21:00:03** (UTC−3), ambas terminadas con `Result=success`, `ExecMainStatus=0` y `examinadas=0 correctas=0 fallidas=0`. La próxima ejecución observada era **21:15**.

El intervalo de 15 minutos y el corte fijo no implican que se recuperen capturas históricas faltantes. Las siete decisiones anteriores al corte permanecen excluidas por la decisión conservadora documentada en §6.3. Una ejecución con cero decisiones no verifica recuperación de casos reales.

### 7.2. Worker de entregas: instalado, habilitado y observado en staging

Archivos: `deploy/systemd/heykids-alerts-delivery.service` y `.timer`; instalados en `/etc/systemd/system/` con dueño `root:root` y modo `0644`, verificados con `systemd-analyze verify` y recarga `daemon-reload`.

- Servicio `Type=oneshot`, `User=root` como invocador de Docker Compose, directorio `/opt/heykids/staging/heykids-repo`, journald (`SyslogIdentifier=heykids-alerts-delivery`), `TimeoutStartSec=3min`.
- `RuntimeDirectory=heykids-alerts-delivery`, modo `0700`; bloqueo separado `flock -n -E 75` sobre `/run/heykids-alerts-delivery/delivery.lock`. Solo evita solapamientos de invocaciones que usen ese lock.
- `ExecStartPre`: `python manage.py migrate alerts 0003_m7_delivery_outbox --check --noinput` (verifica, no migra).
- `ExecStart`: `python manage.py process_alert_deliveries --execute --limit 50` mediante `docker compose exec -T backend`.
- Timer `OnCalendar=*-*-* *:*:00`, `Persistent=true`, `AccuracySec=10s`; activado con `systemctl enable --now` solo después de la prueba manual.

**Evidencia 15/10/2026 (UTC−3):** ejecución manual a las **21:02** con `success` y contadores en cero. Ejecuciones automáticas comprobadas a las **21:04**, **21:05** y, posteriormente, **21:08, 21:09, 21:10 y 21:11**, todas con `Result=success`/código 0 y sin fallos de transporte. El timer seguía `active/enabled` y la próxima ejecución observada era **21:12**. El outbox estaba vacío; **esto acredita programación y procesamiento de lotes vacíos, no entrega de avisos a dispositivos**.

Los dos timers están activos en staging y utilizan locks distintos. Las salidas de `flock` con código 75 deben investigarse como contención, no interpretarse como entrega fallida sin más evidencia. No hay alarmas automáticas configuradas para `EXHAUSTED` o reintentos vencidos.

### 7.3. Runbook: inspección y monitoreo manual

Ejecutar en la **VPS**, sin modificar estado:

```bash
cd /opt/heykids/staging/heykids-repo
sudo docker compose --env-file ../env/staging.env -f compose.staging.yml ps
sudo docker compose --env-file ../env/staging.env -f compose.staging.yml \
  exec -T backend python manage.py inspect_alert_deliveries --stale-minutes 5
sudo systemctl list-timers --all \
  heykids-alerts-reconcile.timer heykids-alerts-delivery.timer --no-pager
sudo systemctl show heykids-alerts-delivery.service \
  heykids-alerts-reconcile.service -p Id -p Result -p ExecMainStatus --no-pager
sudo journalctl -u heykids-alerts-delivery.service -n 80 --no-pager
sudo journalctl -u heykids-alerts-reconcile.service -n 40 --no-pager
```

`inspect_alert_deliveries` no reclama leases ni publica; registra conteos agregados sin identificadores de menores, adultos, mensajes o entregas. Valores verificados en el cierre: `total=0`, `pending_stale=0`, `retry_overdue=0`, `leases_expired=0`.

| Señal | Interpretación y seguimiento |
|---|---|
| `pending_stale > 0` | Trabajos pendientes mayores al umbral (5 min por defecto); revisar timer, ejecución, límite de lote y comunicación con Redis. |
| `retry_overdue > 0` | Reintentos cuya planificación ya venció; revisar frecuencia efectiva y logs. |
| `leases_expired > 0` | Procesos abandonados; comprobar recuperación posterior por lease, sin forzar estados a mano. |
| Aumento de `exhausted` | Registrar incidente y decidir intervención; **no** reactivar terminales indiscriminadamente. |
| `transport_failed > 0` en journal | Revisar cola `RETRY`/`EXHAUSTED` y revalidación de permisos. Un oneshot con salida 0 no garantiza ausencia de fallos de trabajos individuales. |
| Timer inactivo / error `ExecStartPre` | Inspeccionar systemd, imagen backend y migración; no saltar el preflight. |

**Contención:** si el worker presenta fallos repetidos, detener solamente nuevas programaciones con `sudo systemctl disable --now heykids-alerts-delivery.timer`, registrando incidente y estado. El comando **no garantiza** interrumpir una ejecución ya iniciada. No detener el reconciliador salvo que el incidente lo justifique.

### 7.4. Precaución con el servicio principal de staging

`heykids-staging.service` tiene `ExecStop=docker compose ... stop` **sin especificar servicio**: un `systemctl restart heykids-staging.service` podría detener backend, PostgreSQL y Redis. Para actualizar o revertir **solo** el backend, utilizar un procedimiento explícito de Compose con `up -d --no-build --no-deps --force-recreate backend`, después de verificar la referencia de la imagen y la compatibilidad de esquema. Evitar `docker compose down`, `down -v` y `docker image prune` durante la recuperación.


---

## 8. Migraciones, despliegue, respaldos y recuperación

### 8.1. Migraciones aplicadas y compatibilidad

| Migración | Staging, 15/10/2026 | Alcance |
|---|---|---|
| `alerts.0001_initial` | `[X]` | Esquema inicial de Alerts. |
| `alerts.0002_alter_alertaudiencecapture_completed_at` | `[X]` | Ajuste de captura histórica. |
| `alerts.0003_m7_delivery_outbox` | **`[X]`** | Crea `alerts_alertdelivery`, índices y restricciones; **no elimina/modifica tablas existentes**. |

Se verificó con la imagen nueva `manage.py check`, `migrate alerts 0003_m7_delivery_outbox --plan` (solo `Create model AlertDelivery`), `--check` y `showmigrations`. La migración se aplicó exitosamente a `heykids_staging` y se comprobaron la tabla y los índices `alerts_delivery_due_idx`, `alerts_delivery_lease_idx` y `alerts_delivery_grant_channel_uniq`.

La migración es **aditiva**, compatible *a nivel de esquema* con el código anterior según revisión; **no** se ensayó volver al backend `c7b272c` con `0003` aplicada. La base persistente del Compose local de desarrollo, donde no se aplicaron las migraciones de Alerts, es otro entorno y no contradice el estado de staging.

### 8.2. Secuencia de despliegue comprobada

1. Verificación de staging previo en `c7b272c` (repositorio limpio), PostgreSQL/Redis saludables y disponibilidad de rama `feat/m7-recipient-authorization` en GitHub.
2. Respaldo predespliegue, restauración aislada en PostgreSQL 18 y copia adicional a Ubuntu mediante SCP/Tailscale, con SHA-256 coincidente.
3. Etiquetado de imagen anterior `rollback-pre-m7-delivery-c7b272c`; fast-forward local de staging hasta **`4ddf4b5`** (sin integración a `main`).
4. Pausa temporal de `heykids-alerts-reconcile.timer`, confirmada inactiva. Construcción **aislada** de `heykids-staging-backend:m7-4ddf4b5`, sin sobrescribir inicialmente `latest` ni recrear contenedores.
5. Verificación de Django y plan de `0003` contra staging desde contenedor temporal. Nuevo backup inmediato, aplicación de `0003` y validación posterior.
6. Etiquetado de `latest` con la nueva imagen; recreación exclusiva de backend usando `docker compose ... up -d --no-build --no-deps --force-recreate backend`. PostgreSQL y Redis conservaron sus IDs de contenedor y su estado saludable.
7. Smoke tests, pruebas aisladas, reactivación y verificación del reconciliador; instalación, ejecución manual y activación posterior del timer de entregas.
8. Auditoría final de Git, tres contenedores, timers, logs, migraciones, outbox, imágenes y checksums: **`M7_OPERATIONAL_AUDIT=OK`**.

**Imagen en ejecución:** `sha256:842b4c758d762997ea4ec4c246d9b97d4f714c1c1b5f2746f303db0ac66f2db1` (tag de build `m7-4ddf4b5`). **Imagen recuperable:** `sha256:5d7caf40d2881eec39fab01e9980320140fac2c763de3801ca1a6193f03468ed` (tag `rollback-pre-m7-delivery-c7b272c`). El estado `latest` fue verificado apuntando a la nueva imagen.

### 8.3. Respaldos PostgreSQL verificables

Respaldo anterior al despliegue, retenido en la VPS y **copiado a Ubuntu local**:

```text
/opt/heykids/staging/backups/heykids-pre-m7-deploy-20261015T231749Z-Z2snVgvV.dump
SHA-256: 613846ae8cb475edde62e7cf43470aa3ba9f57297598f5a06cea0c90c785ff17
Ubuntu: ~/heykids-backups/heykids-pre-m7-deploy-20261015T231749Z-Z2snVgvV.dump
```

Este archivo fue restaurado exitosamente en un contenedor **PostgreSQL 18 aislado** (`--network none`): esquema de Alerts con migraciones `0001`, `0002`, tabla `alerts_alert` accesible y consulta de conteo satisfactoria. Se restauró con `--no-owner --no-privileges`, por lo que la prueba **no acredita roles/ACL ni una recuperación completa del stack Django**. El contenedor temporal se eliminó al terminar.

Respaldo inmediatamente anterior a aplicar `0003`, conservado en la VPS:

```text
/opt/heykids/staging/backups/heykids-pre-m7-migration-20261015T234144Z-mfJsZd6E.dump
SHA-256: 376b005149c8b179b1c98c7c03d7fa316eb271a1aa8dc1341c00a96dbac1774a
```

Este segundo respaldo tenía tamaño **243.061 bytes**, permisos `0600` y dueño `root:root`. Se validó con `pg_restore --list` y ambos SHA-256 se revalidaron durante la auditoría final. **No consta restauración aislada ni copia externa de este segundo archivo.** Ambos respaldos son anteriores al cambio de esquema y podrían no contener escrituras posteriores; cualquier restauración requiere análisis de pérdida potencial de datos recientes, interrupción controlada y nuevo backup del estado fallido antes de actuar.

### 8.4. Rollback de aplicación preparado, no ensayado en este esquema

**Primera opción:** ante falla del backend nuevo, pausar `heykids-alerts-delivery.timer`, preservar evidencia/journal y restituir la **imagen anterior** sin revertir automáticamente la migración `0003`. Requiere confirmar que el checkout/configuración Compose sean compatibles con `c7b272c`, que la imagen etiquetada existe y que el código anterior funciona contra el esquema aditivo. La simple etiqueta de rollback no impide un eventual cambio de `latest` por un build posterior.

**Secuencia ilustrativa de contingencia — NO ejecutar durante operación normal:**

```bash
cd /opt/heykids/staging/heykids-repo
sudo systemctl disable --now heykids-alerts-delivery.timer
# Tras verificar compatibilidad de configuración/versión y registrar evidencia:
sudo docker image tag \
  heykids-staging-backend:rollback-pre-m7-delivery-c7b272c \
  heykids-staging-backend:latest
sudo docker compose --env-file ../env/staging.env -f compose.staging.yml \
  up -d --no-build --no-deps --force-recreate backend
# Comprobar imagen, health, migraciones, logs, y revisar timers compatibles.
```

Una vuelta a una imagen anterior **no revierte PostgreSQL**; no ejecutar `migrate alerts 0002` ni un `pg_restore` por defecto, pues la reversión de la tabla destruiría datos que pudieran haberse generado después del despliegue. La recuperación de base de datos solo procede tras un procedimiento de desastre separado, mantenimiento, evaluación de escrituras posteriores, roles/ACL y validación posterior.

---

## 9. Evidencia de pruebas y auditoría

### 9.1. Checkpoint histórico anterior (12/10/2026)

| Validación previa | Resultado documentado |
|---|---|
| Comando `reconcile_alerts` con `--since` | 14/14 OK. |
| Regresión Alerts + Risk tras corte temporal | 168/168 OK. |
| Regresión global posterior al corte | 1.646/1.646 OK. |
| Smoke con commit real | 1/1 OK. |
| Regresión Alerts + Risk incorporando smoke | 169/169 OK. |
| Regresión global del checkpoint anterior | 1.647/1.647 OK. |

Estas cifras son **históricas** y no deben sumarse a las ejecuciones recientes ni presentarse como realizadas con el mismo conjunto de archivos.

### 9.2. Validación de M7.2–M7.4 y publicación en rama de desarrollo

| Checkpoint | Resultado observado |
|---|---|
| M7.4-F: integración de worker con PostgreSQL real y Channels simulado | 4/4 OK, 1,493 s. |
| Regresión Alerts después de M7.4-F | 156/156 OK, 47,431 s. |
| M7.4-G: concurrencia real entre conexiones PostgreSQL | 4/4 OK, 7,219 s. |
| Regresión Alerts después de M7.4-G | 160/160 OK, 54,245 s. |
| M7.4-H: Redis, ASGI y WebSocket conectado | 3/3 OK, 5,713 s. |
| **Regresión final de Alerts** | **163/163 OK, 58,909 s**, `M7_FINAL_ALERTS_EXIT=0`. |
| **Regresión global de todo el backend** | **1.748/1.748 OK, 826,218 s**, `M7_GLOBAL_BACKEND_EXIT=0`. |
| `manage.py check` | Sin problemas. |
| `makemigrations --check --dry-run` | `No changes detected`. |
| `git diff --check` | Sin errores reportados. |
| Rama y commit publicados del primer checkpoint M7.2–M7.4 | `feat/m7-recipient-authorization` / `c7bf3b5` (histórico; seguido por `4ddf4b5`). |
| Prueba añadida el 15/10 después de `c7bf3b5` | `test_recipient_pipeline`: **3/3 OK**, 1,496 s; recuperación de grants/outbox sin duplicados, luego publicada en `4ddf4b5`. |
| Pruebas del nuevo comando de inspección | **7/7 OK**, 1,551 s, `M7_INSPECTION_EXIT=0`; abarca umbrales, estados, privacidad y solo lectura. |
| **Regresión Alerts del checkpoint `4ddf4b5`** | **171/171 OK**, 64,044 s, `M7_ALERTS_REGRESSION_EXIT=0`. |
| Validación del código posterior | `manage.py check`: sin problemas; `makemigrations --check --dry-run`: `No changes detected`; `git diff --check`: sin errores. |
| **Regresión global previa al despliegue `4ddf4b5`** | **1.756/1.756 OK**, 847,782 s, `M7_GLOBAL_B4_EXIT=0` (15/10). Ejecutada sobre base temporal de Django; `System check identified no issues`. |

La suite global incluye escenarios de fallo simulado que generan registros `IntegrityError`, `RuntimeError` o indisponibilidad de Channel Layer. Las ejecuciones indicadas concluyeron en `OK`; estos registros no prueban un incidente real. Los ocho tests posteriores a `c7bf3b5` se publicaron en el commit `4ddf4b5`.

**Aislamiento:** en desarrollo, las pruebas Django utilizaron `test_heykids_dev` y destruyeron la base al finalizar; las pruebas E2E utilizaron el Redis local de pruebas con usuarios sintéticos. Posteriormente, la misma imagen desplegada ejecutó **176 pruebas en una red interna aislada de la VPS**. El worker real sí se ejecutó en staging, **pero sobre outbox vacío**; no se generaron alertas de prueba sobre cuentas de menores existentes.

### 9.3. Auditoría técnica realizada el 15/10 y límites de la evidencia

| Control | Estado observado |
|---|---|
| **A.1 — Worker y máquina de estados** | **Revisado, favorable.** Se inspeccionaron `delivery_processing_services.py`, `AlertDelivery` y migración `0003`: restricciones de estado/lease, exclusividad por `(recipient_grant, channel)`, revalidación de permiso, hasta cinco intentos y recuperación de leases. No se detectó defecto que requiera cambios de producción. |
| **A.2 — Reconciliación** | **Revisado y probado.** El fallo de selección es recuperable por `reconcile_alerts`; nueva prueba de recuperación integral **3/3 OK** para el archivo. |
| **A.3 — Redis/WebSocket** | **Revisado, favorable con salvedad.** Se inspeccionaron publicador, autorización, handler y pruebas; contrato mínimo `alerts.refresh`, validación de evento, rechazo de acceso revocado y cierre ante errores de autorización. Existe la ventana entre comprobar permisos y emitir un aviso genérico, detallada en §5.3. |
| **A.4 — Revisión documental** | Documento inicial revisado el 15/10; la presente edición incorpora el despliegue real y deberá ser revisada/publicada mediante nuevo commit. |
| **B.1–B.3 — Automatización** | Diseñada, validada, instalada y **activada en staging** con ejecuciones automáticas exitosas; conserva `ExecStartPre` y `flock`. |
| **B.4 — Visibilidad operativa** | `inspect_alert_deliveries`, 7/7 OK y consultas reales en staging sin anomalías; **alarmas automáticas** pendientes. |

**Alcance:** esta revisión es técnica y basada en los resultados informados; no equivale a auditoría independiente de seguridad, operación permanente ni prueba de recuperación de desastre completa. La instalación del runner y su programación están acreditadas, pero siguen pendientes las **alarmas automáticas**, la respuesta operativa ante terminales `EXHAUSTED`, la prueba HTTP con JWT real y el cierre de seguridad de producto. Las pruebas aprobadas no sustituyen esos controles.

---

### 9.4. Pruebas y smoke tests realizados en la VPS (15/10/2026)

| Comprobación | Evidencia observada |
|---|---|
| Imagen desplegada | Tag `m7-4ddf4b5`, imagen `842b4c75...`, backend `healthy`; PostgreSQL y Redis no recreados. |
| Migración y Django | `0003` aplicada; `manage.py check` sin errores; `migrate --check` OK; tabla e índices comprobados. |
| HTTP no autenticado | `GET /health/` → **200**; `GET /api/v1/alerts/` sin token → **401**. |
| Outbox | `Alert=0`, `AlertRecipient=0`, `AlertDelivery=0`, sin vencimientos detectados. |
| Dry-run | `process_alert_deliveries --limit 50`: `candidatos_observados=0`, sin adquisición ni publicación. |
| Suite M7 aislada en VPS | **176/176 OK, 41,516 s**, con PostgreSQL 18 y Redis 8 efímeros en red interna sin salida. |
| Reconciliación | Timer reactivado y registrado a las **20:53** y **21:00**, `success`, `examinadas=0`. |
| Worker manual | **21:02**, `success`, `EXECUTED: scanned=0 claimed=0 transport_accepted=0 transport_failed=0 skipped=0 completion_not_applied=0`. |
| Worker automático | Ejecuciones confirmadas **21:04, 21:05, 21:08–21:11**, todas `success` sin trabajos ni fallos. |
| Verificación operativa final | `M7_OPERATIONAL_AUDIT=OK`: tres contenedores saludables, dos timers activos, ambas imágenes verificadas y checksums de backups OK. |

El aislamiento de la suite VPS incluyó creación y eliminación de recursos temporales; la inspección posterior no encontró residuos. El backend desplegado **no** se usó para crear alertas sintéticas en la base persistente de staging, que contenía 3 cuentas adultas y 9 infantiles durante las comprobaciones.

### 9.5. Pruebas que no deben darse por superadas

- **HTTP con JWT real de adulto:** se inspeccionó el contrato de login Mobile (`/api/v1/accounts/adults/login/mobile/`, cuerpo `email` y autenticación delegada al serializador; respuesta `access`, `refresh`, `user`; `Bearer`, acceso 15 minutos). Se **pospuso** la solicitud autenticada; no registrar `GET /api/v1/alerts/` con JWT como `200` verificado.
- **Separación de familias con datos persistentes de staging:** no comprobada con alertas reales en la VPS; cubierta por pruebas automáticas aisladas.
- **Entrega efectiva WebSocket con cliente conectado en staging:** no comprobada allí con un trabajo real, pese a las pruebas Redis/ASGI aisladas aprobadas.
- **Rollback completo sobre esquema `0003`:** mecanismo preparado e imagen retenida, sin ejecución de contingencia de ensayo.
- **Recepción y lectura en dispositivos, Web/Mobile, protección infantil R-04 y alarmas automáticas:** pendientes de hitos adicionales.

## 10. Trazabilidad Git y estado del repositorio

### 10.1. Antecedentes

| Commit | Hito |
|---|---|
| `e7fc7f9`, `b664560`, `3db1ac0`, `659ba5a` | Esquema/captura/integración/materialización inicial de Alerts. |
| `3645774`, `cd9d029` | Integración post-commit y reconciliador. |
| `bd4c626`, `c7b272c` | Integración histórica y corte conservador de staging. |
| `c1c8cce` | Smoke histórico en rama previa, no equivalente a la imagen desplegada actual. |
| `c7bf3b5` | Implementación M7.2–M7.4 en la rama `feat/m7-recipient-authorization`. |
| **`4ddf4b5`** | **`feat(alerts): add delivery automation and observability`**; incorpora pruebas de recuperación, unidades systemd, comando de inspección y documento, además de los cambios previos. |

### 10.2. Estado observado el 15/10/2026

- **Ubuntu local:** rama `feat/m7-recipient-authorization`, `HEAD=4ddf4b5`, sin cambios locales antes de la edición documental. Commit publicado en `origin/feat/m7-recipient-authorization`.
- **VPS staging:** rama `staging/m7-alerts`, inicialmente `c7b272c`; actualizada mediante `git fetch` y `git merge --ff-only FETCH_HEAD` a **`4ddf4b5`**, árbol limpio tras despliegue.
- El seguimiento previo de `staging/m7-alerts` apuntaba a `origin/feat/m7-alerts-notifications`, por eso Git mostró `[ahead 5]`. No constituye un error y **no demuestra integración a `main`**.
- No consta pull request aprobado ni merge a `main`, y no se hizo push desde la VPS.
- La presente actualización documental es un cambio nuevo **posterior al commit `4ddf4b5`**. Debe revisarse, incorporarse mediante un commit distinto y publicarse. No atribuir su texto nuevo a `4ddf4b5` hasta que exista ese commit.

---

## 11. Estado de cierre, limitaciones y pendientes

### 11.1. Bucketlist técnica del módulo

- [x] **A.1–A.4 — Auditoría técnica:** máquina de estados, reconciliación, Channels/Redis y revisión de documentación.
- [x] **B — Automatización y observabilidad:** service/timer, `inspect_alert_deliveries`, pruebas y publicación.
- [x] **C — Preparación de staging:** inspección del entorno, backups, restauración aislada, copia externa y retención de imagen de rollback.
- [x] **D.1–D.5 — Despliegue:** Git `4ddf4b5`, build aislado, migración `0003`, backend actualizado y contenedores saludables.
- [x] **D.6 — Validación técnica:** smoke HTTP anónimo y **176/176 pruebas funcionales aisladas en VPS**.
- [x] **D.7 — Automatización:** reconciliador y timer de entregas habilitados; ejecuciones systemd manuales y automáticas verificadas.
- [x] **D.8 — Auditoría operativa de infraestructura:** `M7_OPERATIONAL_AUDIT=OK`, logs y respaldos verificados.
- [ ] **D.8 HTTP autenticado:** pospuesto deliberadamente; no bloquea la documentación del despliegue, pero sigue pendiente.
- [ ] **E — Cierre documental:** revisar esta edición, aprobar diff, hacer commit y push; determinar por separado la integración a `main`.

### 11.2. Pendientes funcionales y de seguridad para uso posterior

- Integrar interfaces Web/Mobile con API de alertas, lectura, `alerts.refresh` y resincronización tras reconexión; implementar y evaluar la experiencia de supervisión.
- Ejecutar smoke HTTP autenticado con cuentas adultas autorizadas en staging (sin divulgar credenciales) y, cuando corresponda, escenarios controlados de autorización/revocación con datos de prueba.
- Verificar entrega/recepción real cliente ↔ WebSocket en staging; `TRANSPORT_ACCEPTED` **no** significa lectura/recepción ni garantiza exactamente una vez.
- Definir responsables, alertas automáticas/umbrales y protocolo ante `EXHAUSTED`, leases vencidos, reintentos atrasados, caída de Redis y cambios de permisos.
- Revisar **R-04** frente a tutela comprometida, violencia intrafamiliar y posibles conflictos de interés. El adulto interlocutor puede ser candidato histórico elegible según política vigente; reevaluar antes de menores reales.
- Formalizar retención, confidencialidad, auditoría, respuesta a incidentes y procedimiento de recuperación completa de datos, con roles y privilegios.
- Integrar rama a `main` por pull request aprobado, según política del equipo; el despliegue a staging no lo efectúa automáticamente.

### 11.3. Criterio de cierre y denominación del estado

**Estado comprobado:** M7.1–M7.4 **implementados y desplegados técnicamente en staging**; migraciones, automatización, observabilidad y regresiones verificadas. Se considera completado el **despliegue técnico de staging**; el cierre documental requiere un último commit/push de esta edición.

**No comprobado:** notificación efectivamente recibida/leída por cliente final, uso con menores reales, experiencia Web/Mobile, PR/merge a `main`, rollback integral ensayado o seguridad de producto validada mediante auditoría independiente. Estos pendientes se registran sin representar incorrectamente la etapa técnica como no desplegada.

---

## 12. Procedimiento posterior y entrega al equipo

1. **Revisar esta versión canónica** frente al Manifiesto del Proyecto (fuente funcional) y al árbol `4ddf4b5`. Incorporarla en `docs/m7-alerts-notifications.md` de Ubuntu local, sin modificar `heykids-backend/modules/alerts/README.md` ni la VPS como parte del cambio documental.
2. **Validar diff y formato:** `git diff --check`, inspección de `git diff -- docs/m7-alerts-notifications.md`, verificar que solo ese archivo cambió y revisar que no queden frases actuales que afirmen que el worker está sin instalar o `0003` sin aplicar.
3. **Publicar la edición documental** mediante commit propio en `feat/m7-recipient-authorization` y push normal a `origin` tras aprobación. No `push --force`.
4. **Integración a `main`**: decidir por separado si corresponde pull request, revisión y merge. No confundir `staging/m7-alerts` con `main` ni mover ramas de producción automáticamente.
5. **Operación periódica:** consultar §7.3, `journalctl`, ambos timers y `inspect_alert_deliveries`. Conservar las imágenes etiquetadas y los dos respaldos; limitar el acceso al backup local, preferentemente con cifrado en reposo.
6. **Reevaluar recuperación:** realizar en una futura ventana controlada un ensayo de rollback del backend con el esquema aditivo y un plan completo de restauración de DB, incluyendo roles/ACL y datos posteriores al backup. Evitar revertir esquema automáticamente.
7. **Cerrar pendientes de producto antes de menores reales:** pruebas autenticadas, integración Web/Mobile, seguridad R-04, protocolo de incidentes/retención y monitoreo adecuado.

> **Estado consolidado al 15/10/2026 (UTC−3):** M7.1–M7.4 desplegados en staging en `4ddf4b5`, `alerts.0003` aplicada, **176/176 pruebas aisladas en la VPS**, regresiones de desarrollo **171/171 Alerts** y **1.756/1.756 global**, reconciliación y entrega periódicas activas con logs `success` y outbox sin anomalías observadas. La prueba HTTP autenticada fue pospuesta. No consta entrega a dispositivo, autorización para menores reales ni merge a `main`. La presente edición documental necesita revisión, commit y push independientes.
