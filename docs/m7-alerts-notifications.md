# HeyKids! — M7 Alerts & Notifications
## Estado técnico consolidado y auditoría: captura histórica, destinatarios, API, outbox, WebSocket y recuperación

| Campo | Detalle |
|---|---|
| Proyecto | HeyKids! — tesis / MVP académico. |
| Milestone | M7 — Alerts & Notifications. |
| Estado de desarrollo | **M7.1–M7.4 implementados y publicados en rama de desarrollo; auditoría A.1–A.4 y diseño de automatización B.1–B.3 completados.** Unidades de ejecución periódica y comando de inspección preparados y probados localmente, pero **no instalados/activados en staging**; regresión global posterior **1.756/1.756 OK**. |
| Actualización documental | **15/10/2026 (Argentina, UTC−3)**; incluye pruebas de recuperación y observabilidad, diseño systemd, regresión Alerts **171/171** y regresión global **1.756/1.756**. |
| Repositorio | `heykids-repo`. |
| Rama actual | `feat/m7-recipient-authorization`; último commit publicado **`c7bf3b5`**, disponible también en `origin/feat/m7-recipient-authorization`. Las modificaciones posteriores del 15/10 (pruebas, documentación, systemd y diagnóstico) siguen locales, sin nuevo commit ni push. |
| Checkpoint anterior | `feat/m7-alerts-notifications`, último commit informado `c1c8cce` (12/10/2026). |
| Staging, último despliegue documentado | `c7b272c` en `staging/m7-alerts`; **no se ha acreditado despliegue de M7.2–M7.4 ni aplicación de `alerts.0003` en staging**. |
| Documento canónico | `docs/m7-alerts-notifications.md`. |
| Última regresión de Alerts | **171/171 OK**, 64,044 s, `M7_ALERTS_REGRESSION_EXIT=0` (15/10), incluidos los ocho tests agregados localmente. |
| Última regresión global completa | **1.756/1.756 OK**, 847,782 s, `M7_GLOBAL_B4_EXIT=0` (15/10), con los ocho tests incorporados tras `c7bf3b5`. La regresión anterior al commit fue **1.748/1.748 OK**. |
| Validaciones posteriores (15/10) | `test_recipient_pipeline` **3/3 OK**; `test_inspect_alert_deliveries_command` **7/7 OK**; `manage.py check` sin problemas; `makemigrations --check --dry-run`: `No changes detected`; `git diff --check` sin errores. |

> **Regla de precedencia y alcance de la evidencia.** Este documento distingue expresamente (a) el despliegue histórico comprobado en staging el 12/10/2026, (b) el commit `c7bf3b5` publicado en la rama de desarrollo y (c) los cambios adicionales creados localmente el 15/10/2026 (reconciliación integral, servicio/timer de entregas e inspección operativa). No se deben atribuir a staging funciones que solo se probaron localmente. El Manifiesto del Proyecto continúa siendo la fuente de verdad funcional; este documento registra el estado técnico observado. Ninguna validación autoriza por sí misma el uso con menores reales.

---

## 1. Objetivo y alcance

M7 proporciona al monolito modular un circuito de alertas originadas en **Moderation (M5)** y **Risk (M6)**. Conserva evidencia estructurada, registra los tutores existentes **en el instante del evento**, selecciona destinatarios con permisos vigentes, habilita consulta y marcado de lectura por API y publica avisos livianos mediante **Redis/Channels/WebSocket**, con una **outbox durable en PostgreSQL**.

La integración comprende conversaciones `CHILD↔CHILD` y `CHILD↔ADULT`. No sustituye los mecanismos de autorización de Messaging, Families y Contacts; se apoya en su compuerta transaccional compartida.

### 1.1. Capacidades implementadas y comprobadas en la rama de desarrollo publicada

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
| Prueba local de recuperación (sin publicar) | **3/3 OK** en `test_recipient_pipeline`: `reconcile_alerts` reconstruye grants y outbox sin duplicados. |
| Automatización preparada localmente | `heykids-alerts-delivery.service/.timer`: timer de un minuto, `flock`, máximo de 3 minutos, lote 50 y comprobación previa de migración `0003`; sintaxis systemd y calendario validados. **No instalada ni habilitada.** |
| Inspección de outbox (local, sin publicar) | Comando `inspect_alert_deliveries` de solo lectura, con **7/7 pruebas OK** y métricas agregadas sin identificadores personales. |
| Regresiones posteriores del 15/10 | **171/171 Alerts OK**, 64,044 s, y **1.756/1.756 global OK**, 847,782 s, sobre los cambios locales. |

### 1.2. Capacidades todavía no acreditadas

- **Despliegue del desarrollo nuevo:** no se ha acreditado que M7.2–M7.4 esté integrado, migrado y ejecutándose en staging o producción.
- **Ejecución periódica de la outbox en staging:** se prepararon archivos `.service` y `.timer` en el repositorio local, pero **no están desplegados ni activados**. El timer de `reconcile_alerts` **no publica entregas por sí mismo**.
- **Recepción efectiva en el dispositivo:** `TRANSPORT_ACCEPTED` no equivale a entrega al cliente, visualización ni lectura; no hay acuse extremo a extremo demostrado.
- **Push móvil externo, correo o SMS:** no forman parte de la entrega WS_REFRESH acreditada.
- **Pantallas Web/Mobile y experiencia final de supervisión:** pendientes de integración con frontend y/o hitos posteriores.
- **Seguridad de producto con menores reales:** permanece pendiente la evaluación de casos de tutela potencialmente riesgosa, privacidad, operación, retención y protocolos de protección infantil.

**Semántica obligatoria:** una decisión de moderación, una alerta persistida, una concesión de acceso, una publicación aceptada por Channels y una alerta leída son **eventos distintos**. No utilizar la expresión «tutor notificado» basándose únicamente en una publicación aceptada.

---

## 2. Arquitectura y flujo funcional

**Stack de referencia:** Django/DRF, PostgreSQL, Redis, Django Channels y Uvicorn; despliegue previsto en Docker Compose sobre VPS, con systemd para tareas periódicas. El módulo de Alerts forma parte del monolito modular.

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
| `heykids-backend/modules/alerts/management/commands/inspect_alert_deliveries.py` | Estadísticas agregadas de solo lectura, preparadas el 15/10; no despliegue acreditado. |
| `deploy/systemd/heykids-alerts-reconcile.{service,timer}` | Automatización documentada para la reconciliación anterior. |
| `deploy/systemd/heykids-alerts-delivery.{service,timer}` | Unidades nuevas de publicación, creadas y validadas localmente el 15/10; aún no instaladas. |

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

`alerts.0001_initial` y `alerts.0002_alter_alertaudiencecapture_completed_at` pertenecen al despliegue anterior. **`alerts.0003_m7_delivery_outbox` es nueva**: se aplicó en bases temporales de pruebas, **no hay constancia de su aplicación en la base habitual de desarrollo ni en staging**.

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

**Base de rutas:** `/api/v1/alerts/`, registrada en `config/urls.py` e implementada bajo `modules.alerts.api`. Existen operaciones de listado, detalle y marcado de lectura; los nombres y rutas secundarias concretos deben consultarse en `modules.alerts.api.urls` antes de documentar una URL absoluta o integrar frontend.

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

# Ejecución real: SOLO tras aprobación operativa y migración aplicadas.
# EJEMPLO DOCUMENTAL: NO EJECUTAR EN EL ESTADO ACTUAL DE STAGING.
python manage.py process_alert_deliveries --execute --limit 50
```

El flag `--execute` es obligatorio para publicar. Los fallos no confirmados se recuperan por vencimiento de lease y ejecuciones posteriores; el comando **no instala por sí mismo ninguna periodicidad**.

### 5.5. Límites del contrato de entrega

No existe garantía de que un socket esté conectado en el instante de la publicación. Redis puede aceptar un `group_send` sin receptores; la alerta sigue persistida y debe recuperarse por REST. Tampoco hay confirmación por parte del cliente, push móvil ni supervisión operativa de trabajos `EXHAUSTED` acreditadas en este checkpoint.

---

## 6. Reconciliación durable de decisiones (M7.4-3B2)

### 6.1. Propósito y diferencia frente al worker

**`reconcile_alerts` y `process_alert_deliveries` resuelven problemas diferentes:**

| Comando | Recupera | No hace |
|---|---|---|
| `reconcile_alerts` | Decisiones M5 persistidas con señales: Risk, materialización y selección de destinatarios/outbox cuando corresponda. | Publicar avisos WS directamente, reconstruir capturas históricas faltantes. |
| `process_alert_deliveries` | Publicación/reintentos de `AlertDelivery` ya creados. | Crear alertas o destinatarios ausentes. |

El reconciliador vuelve a invocar `process_alerts_and_risk_after_commit` para cada decisión elegible. Así puede recuperar una alerta materializada sin grants por un fallo transitorio de selección, **si** su decisión entra en el barrido, su captura histórica es íntegra y los tutores continúan autorizados. El **15/10/2026** se ejecutó una prueba adicional específica, `test_reconciliation_restores_missing_delivery_outbox`, que inyectó el fallo de selección después de materializar la alerta; luego invocó el comando real `reconcile_alerts` y comprobó concesiones y entregas recuperadas sin duplicados después de un segundo barrido. La suite del archivo finalizó **3/3 OK** sobre la base temporal de pruebas. Esta ejecución ocurrió **después** del commit `c7bf3b5` y permanece sin publicación. La prueba no valida una ejecución periódica en staging.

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

### 7.1. Reconciliación histórica ya documentada en staging

Archivos bajo control de versiones:

- `deploy/systemd/heykids-alerts-reconcile.service`
- `deploy/systemd/heykids-alerts-reconcile.timer`

El servicio `Type=oneshot` usa `/opt/heykids/staging/heykids-repo` y ejecuta `docker compose --env-file ../env/staging.env -f compose.staging.yml exec -T backend ... reconcile_alerts --batch-size 100 --since ...`. `flock -n -E 75`, con archivo bajo `/run/heykids-alerts/`, impide solapamientos que compartan ese bloqueo. `TimeoutStartSec=12min` limita la ejecución; la salida va al journal.

El timer contiene:

```ini
[Timer]
OnCalendar=*:0/15
Persistent=true
AccuracySec=1min
Unit=heykids-alerts-reconcile.service
```

Se documentó una primera activación automática el **12/10/2026 a las 16:00:33 UTC−3**, con `examinadas=0 correctas=0 fallidas=0`, resultado `success` y código 0. Eso acredita el encadenamiento timer → systemd → Compose → Django **en aquella fecha**, pero no acredita una recuperación con datos incompletos en staging ni el estado actual del servicio sin una verificación nueva.

Comandos de **inspección**, no modificadores:

```bash
systemctl list-timers --all heykids-alerts-reconcile.timer
systemctl status heykids-alerts-reconcile.timer
systemctl status heykids-alerts-reconcile.service
sudo journalctl -u heykids-alerts-reconcile.service -n 50 --no-pager
cd /opt/heykids/staging/heykids-repo
sudo docker compose --env-file ../env/staging.env -f compose.staging.yml ps
```

Un servicio oneshot `inactive` tras una ejecución exitosa es normal. Una salida 75 de `flock` indica conflicto de lock; no debe interpretarse automáticamente como corrupción o pérdida de datos.

### 7.2. Worker de entregas: automatización preparada localmente (15/10)

Se crearon los archivos **todavía no publicados ni desplegados**:

- `deploy/systemd/heykids-alerts-delivery.service`
- `deploy/systemd/heykids-alerts-delivery.timer`

El servicio es `Type=oneshot`, reutiliza el entorno de staging bajo `/opt/heykids/staging/heykids-repo`, requiere Docker y registra su salida en journal (`SyslogIdentifier=heykids-alerts-delivery`). Usa `RuntimeDirectory=heykids-alerts-delivery`, `flock -n -E 75` con lock separado del reconciliador, `TimeoutStartSec=3min` y procesamiento de **hasta 50 trabajos por ejecución**.

Antes de publicar ejecuta mediante Docker Compose y dentro del contenedor backend `python manage.py migrate alerts 0003_m7_delivery_outbox --check --noinput`. El comando **solo verifica** las migraciones; si están pendientes, la unidad no llega a `ExecStart`, que realizaría `python manage.py process_alert_deliveries --execute --limit 50`. Esto no sustituye un procedimiento de migración y despliegue aprobado.

El timer utiliza `OnCalendar=*-*-* *:*:00`, `Persistent=true` y `AccuracySec=10s` (**un disparo programado cada minuto**). Se validó localmente su calendario con `systemd-analyze calendar` y la sintaxis de ambas unidades con `systemd-analyze verify`, sin errores. No se comprobó todavía su funcionamiento efectivo en la VPS. La ejecución puede demorarse, saltar activaciones mientras el mismo servicio continúa activo, o procesar menos de 50 registros; la periodicidad no constituye un SLA de recepción por el dispositivo.

El reconciliador conserva su timer de quince minutos y un lock distinto; ambos procesos comparten la compuerta transaccional de autorización de PostgreSQL. La validación realizada fue **de diseño**, no de concurrencia real entre ambas unidades instaladas en staging.

**No ejecutar ni habilitar `heykids-alerts-delivery.timer` antes de la migración `0003`, la verificación del entorno, la autorización de despliegue y el smoke controlado.**

### 7.3. Inspección de outbox y procedimiento operativo (manual)

El comando nuevo `inspect_alert_deliveries` **solo lee PostgreSQL**; no reclama leases, no publica eventos y no altera filas. Su salida presenta conteos `total`, `pending`, `retry`, `processing`, `transport_accepted`, `exhausted`, `cancelled` y los indicadores `pending_stale`, `retry_overdue`, `leases_expired`, sin IDs de usuarios, menores, mensajes o entregas. Se verificó con **7/7 pruebas**, incluida no mutación de la outbox.

**Referencias para staging, únicamente después de migrar y desplegar:**

```bash
# Revisión de ejecución y errores de systemd (en la VPS).
systemctl list-timers --all heykids-alerts-delivery.timer
systemctl status heykids-alerts-delivery.timer
systemctl status heykids-alerts-delivery.service
sudo journalctl -u heykids-alerts-delivery.service -n 100 --no-pager

# Consulta de solo lectura a la BD de staging, una vez habilitado el esquema.
cd /opt/heykids/staging/heykids-repo
sudo docker compose --env-file ../env/staging.env -f compose.staging.yml \
  exec -T backend python manage.py inspect_alert_deliveries --stale-minutes 5
```

**Criterios iniciales para revisión manual**, sujetos a ajuste cuando exista evidencia operativa:

| Indicador | Criterio y acción |
|---|---|
| `pending_stale > 0` | Trabajo `PENDING` creado hace más de cinco minutos; investigar timer, backend, saturación del lote y conectividad de la publicación. |
| `retry_overdue > 0` | Reintento cuyo `next_attempt_at` quedó más de cinco minutos atrás; investigar ausencia de ejecución o atasco operativo. |
| `leases_expired > 0` | Trabajo `PROCESSING` con `lease_until` vencido; comprobar que próximas ejecuciones lo recuperen. No modificar el lease manualmente. |
| `exhausted > 0` | Trabajo terminal sin más reintentos automáticos; revisar **incrementos respecto del conteo anterior**, distinguir historial de incidencias nuevas y documentar intervención. |
| `transport_failed > 0` en journal | El lote tuvo publicaciones fallidas; revisar su evolución en `RETRY` y eventual `EXHAUSTED`, aunque systemd haya terminado exitosamente. |
| Timer ausente/inactivo o errores de `ExecStartPre` | Inspeccionar unidades, migraciones, Docker Compose y `journalctl`; no activar a ciegas ni saltarse la comprobación previa. |

`EXHAUSTED` es acumulativo: un total no nulo **no acredita** una incidencia nueva en cada revisión y no debe generar avisos repetitivos sin reconocimiento/baseline. `TRANSPORT_ACCEPTED` solo confirma aceptación de Channels; no significa recepción ni lectura por el tutor. Las salidas `EXECUTED` del worker incluyen contadores de fallos, trabajos omitidos y confirmaciones no aplicadas, aunque la ejecución general concluya con código cero.

Ante incidentes: **registrar momento, conteos, versión desplegada y salida del servicio**, verificar autorización vigente, diagnosticar Redis/PostgreSQL/worker, y acordar la recuperación según la política de seguridad; **no** reactivar grants revocados, sobrescribir registros terminales ni ejecutar SQL correctivo sin procedimiento aprobado. Los identificadores sensibles no deben terminar en el journal. No existe todavía un sistema de alarmas automáticas ni reconocimiento de incidentes; la inspección y reacción son manuales.

**Este documento no instala ni habilita servicios**, y no ordena ejecutar cambios en staging.

---

## 8. Migraciones, despliegue y recuperación

### 8.1. Esquema y estado por entorno

| Migración | Staging, último estado documentado | Pruebas locales recientes |
|---|---|---|
| `alerts.0001_initial` | Aplicada el 12/10/2026. | Aplicada en base temporal. |
| `alerts.0002_alter_alertaudiencecapture_completed_at` | Aplicada y verificada. | Aplicada en base temporal. |
| `alerts.0003_m7_delivery_outbox` | **No consta aplicada; desarrollo posterior en rama local.** | **Aplicada en base temporal de Django; pruebas OK.** |

El resultado `makemigrations --check --dry-run: No changes detected` significa que modelos y archivos de migración son consistentes; **no prueba** que `0003` esté aplicada en ninguna base persistente.

El 15/10 se comprobó que la **base persistente del Docker Compose de desarrollo** no tenía registradas como aplicadas `alerts.0001`, `0002` ni `0003` (`showmigrations alerts`: las tres `[ ]`). `migrate alerts 0003_m7_delivery_outbox --check --noinput` finalizó con **código 1** y `migrate --plan` enumeró las tres pendientes. Esto es **esperado para ese entorno** y acredita la protección de pre-ejecución; **no** autoriza aplicar migraciones allí ni demuestra el estado actual de staging. Las pruebas Django sí aplicaron las tres migraciones en su base temporal.

### 8.2. Staging: último despliegue comprobado (12/10/2026)

| Componente | Estado registrado en el cierre anterior |
|---|---|
| Rama de la VPS | `staging/m7-alerts`. |
| Backend desplegado | Commit `c7b272c`; posterior `c1c8cce` agregaba solamente el smoke. |
| Imagen registrada | `sha256:5d7caf40d2881eec39fab01e9980320140fac2c763de3801ca1a6193f03468ed`. |
| Backend / PostgreSQL 18 Alpine / Redis 8 Alpine | `healthy` en la verificación de entonces. |
| `/health/` | `django=ok`, `postgres=ok`, `redis=ok` en aquella revisión. |
| `heykids-staging.service` | `active` en el checkpoint anterior. |
| Timer de reconciliación | Documentado `enabled/active`, con ejecución automática observada. |
| Nuevas capacidades M7.2–M7.4 | **No desplegadas según la evidencia disponible.** |

En el despliegue anterior se realizó un respaldo pre-M7, se retuvieron imágenes anteriores y se recreó solo el contenedor backend, manteniendo PostgreSQL y Redis. Un rollback de imagen **no revierte migraciones ni restaura datos**.

### 8.3. Puerta de despliegue del nuevo trabajo

Requiere una revisión separada y explícita, al menos de: snapshot/backup verificable, migración `alerts.0003` y compatibilidad de rollback, actualización del contenedor backend, estado y credenciales de Redis/Channels, disponibilidad de rutas API, pruebas con datos sintéticos y plan de habilitación del worker. La reconciliación antigua podrá seguir existiendo, pero deberá evaluarse el nuevo costo de selección/outbox por cada barrido.

No se ha ejecutado ninguna de esas acciones en staging durante la validación local de esta rama.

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
| Rama y commit publicados | `feat/m7-recipient-authorization` / `c7bf3b5` (push confirmado a `origin`). |
| Prueba añadida el 15/10 (posterior al commit) | `test_recipient_pipeline`: **3/3 OK**, 1,496 s; recuperación de grants/outbox sin duplicados. |
| Pruebas del nuevo comando de inspección | **7/7 OK**, 1,551 s, `M7_INSPECTION_EXIT=0`; abarca umbrales, estados, privacidad y solo lectura. |
| **Regresión Alerts con todos los cambios locales del 15/10** | **171/171 OK**, 64,044 s, `M7_ALERTS_REGRESSION_EXIT=0`. |
| Validación del código posterior | `manage.py check`: sin problemas; `makemigrations --check --dry-run`: `No changes detected`; `git diff --check`: sin errores. |
| **Regresión global con cambios posteriores al commit** | **1.756/1.756 OK**, 847,782 s, `M7_GLOBAL_B4_EXIT=0` (15/10). Ejecutada sobre base temporal de Django; `System check identified no issues`. |

La suite global incluye escenarios de fallo simulado que generan registros `IntegrityError`, `RuntimeError` o indisponibilidad de Channel Layer. Las ejecuciones indicadas concluyeron en `OK`; estos registros no prueban un incidente real.

**Aislamiento:** las pruebas Django utilizaron `test_heykids_dev` y destruyeron la base al finalizar. Las pruebas E2E utilizaron el Redis local de pruebas y conexiones ASGI con usuarios sintéticos. Las ocho pruebas incorporadas el 15/10 también utilizaron bases temporales de Django. No se ejecutó el worker real en staging ni se generaron alertas de prueba sobre menores reales.

### 9.3. Auditoría técnica realizada el 15/10 y límites de la evidencia

| Control | Estado observado |
|---|---|
| **A.1 — Worker y máquina de estados** | **Revisado, favorable.** Se inspeccionaron `delivery_processing_services.py`, `AlertDelivery` y migración `0003`: restricciones de estado/lease, exclusividad por `(recipient_grant, channel)`, revalidación de permiso, hasta cinco intentos y recuperación de leases. No se detectó defecto que requiera cambios de producción. |
| **A.2 — Reconciliación** | **Revisado y probado.** El fallo de selección es recuperable por `reconcile_alerts`; nueva prueba de recuperación integral **3/3 OK** para el archivo. |
| **A.3 — Redis/WebSocket** | **Revisado, favorable con salvedad.** Se inspeccionaron publicador, autorización, handler y pruebas; contrato mínimo `alerts.refresh`, validación de evento, rechazo de acceso revocado y cierre ante errores de autorización. Existe la ventana entre comprobar permisos y emitir un aviso genérico, detallada en §5.3. |
| **A.4 — Revisión documental** | **Actualizada y sustituida en el repositorio local por el equipo** antes del diseño de systemd; esta edición agrega la evidencia del bloque B y requiere nueva sustitución/revisión. |
| **B.1–B.3 — Automatización** | **Diseñada y validada localmente:** timer de un minuto, unidades `.service/.timer`, `systemd-analyze verify/calendar` correctos, migración `0003` protegida por `ExecStartPre`. No se instalaron unidades. |
| **B.4 — Visibilidad operativa** | **Comando agregado y probado:** `inspect_alert_deliveries`, 7/7 OK; este documento incluye procedimiento manual. Alarmas automáticas y despliegue permanecen pendientes. |

**Alcance:** esta revisión es técnica y basada en los archivos y resultados disponibles; no representa una auditoría independiente de seguridad ni una prueba de operación permanente. Continúan pendientes la revisión detallada de serializers/contratos REST si se exige auditoría exhaustiva, las **alarmas automáticas** y el procedimiento de reconocimiento de trabajos terminales, backup/rollback y la instalación controlada del runner. Las pruebas aprobadas no sustituyen esos controles.

---

## 10. Trazabilidad Git y estado del repositorio

### 10.1. Historial documentado del checkpoint anterior

| Commit | Hito |
|---|---|
| `e7fc7f9` | Modelos y migración inicial de Alerts. |
| `b664560` | Captura histórica de audiencia. |
| `3db1ac0` | Integración de captura con Messaging. |
| `659ba5a` | Materialización de alertas y evidencias. |
| `3645774` | Orquestación post-commit Alerts/Risk. |
| `cd9d029` | Reconciliador, pruebas y unidades systemd. |
| `bd4c626` | Incorporación de cambios de `origin/main` a la rama anterior. |
| `c7b272c` | Corte temporal obligatorio en reconciliación de staging. |
| `c1c8cce` | Smoke de commit real e idempotencia (rama anterior). |

Los hashes anteriores corresponden al historial **informado en el documento original**, no a commits nuevos de la rama `feat/m7-recipient-authorization`.

### 10.2. Publicación del nuevo checkpoint y cambios locales posteriores

El desarrollo M7.2–M7.4 se incorporó al commit **`c7bf3b5`**, mensaje `feat(alerts): implement M7 recipient authorization and delivery`, con **30 archivos modificados o incorporados**. El push a `origin/feat/m7-recipient-authorization` finalizó correctamente y la rama quedó configurada para rastrear su remoto. El `git status -sb` posterior mostró ambas puntas en `c7bf3b5`, sin cambios locales pendientes en ese momento. Se incluyó `docs/m7-alerts-notifications.md` en ese commit.

**Cambios posteriores, no publicados:** el 15/10 se agregó `test_reconciliation_restores_missing_delivery_outbox` a `heykids-backend/modules/alerts/tests/test_recipient_pipeline.py`; se prepararon `deploy/systemd/heykids-alerts-delivery.service` y `.timer`; se crearon `modules/alerts/management/commands/inspect_alert_deliveries.py` y `modules/alerts/tests/test_inspect_alert_deliveries_command.py`; y se actualizó el documento canónico. La última inspección mostró exactamente **dos archivos modificados y cuatro nuevos (untracked)**. Se ejecutaron la regresión Alerts **171/171 OK** y la regresión global **1.756/1.756 OK**. Nada de este conjunto tiene commit ni push nuevo.

**No hay constancia de merge a `main`, pull request completada ni nuevo despliegue a staging.** El commit/push y el despliegue son operaciones diferentes.

---

## 11. Pendientes, decisiones y puerta de cierre

### 11.1. Funcionalidades backend concluidas localmente

- M7.1: evidencia, materialización y captura histórica.
- M7.2: concesiones de tutores históricos, R-04, revocaciones y selección idempotente.
- M7.3: consulta API, paginación sobre autorizados y primera lectura idempotente.
- M7.4-A–H: outbox, leasing, reintentos, worker, integración Channels/Redis/WebSocket, concurrencia y pruebas E2E.
- Reconciliación post-commit persistente con exclusión histórica específica de staging.

**Resultado:** desarrollo y regresión del checkpoint **publicados en la rama de GitHub**; recuperación adicional, automatización y diagnóstico del 15/10 permanecen locales hasta futuro commit. No equivale a cierre operacional o despliegue.

### 11.2. Bucketlist restante antes de integración/despliegue

- [x] **A.1 — Máquina de estados y worker:** auditados sin hallazgos bloqueantes en el código revisado.
- [x] **A.2 — Recuperación de grants y outbox:** prueba específica añadida y **3/3 OK** en `test_recipient_pipeline`.
- [x] **A.3 — Redis/WebSocket:** contrato, autorización y tests revisados; documentada la ventana de concurrencia del aviso genérico.
- [x] **A.4 — Documento canónico:** revisión realizada y versión anterior sustituida en el repositorio local; actualizar otra vez con los resultados B.1–B.4 antes de publicar.
- [x] **Regresión Alerts del 15/10:** **171/171 OK**; `check`, verificación de migraciones de código y diff correctos.
- [x] **Regresión global posterior:** **1.756/1.756 OK**, 847,782 s, `M7_GLOBAL_B4_EXIT=0`, incluyendo los ocho tests incorporados; sin aplicar migraciones a la base persistente.
- [x] **B.1–B.3 — Automatización de la outbox:** diseño, archivos systemd y validación local (sin instalación, sin activación).
- [x] **B.4 — Inspección manual y runbook:** comando de solo lectura con **7/7 OK** y criterios iniciales para `RETRY`, `EXHAUSTED`, pendientes y leases vencidos.
- [ ] **Alarmas automáticas y reconocimiento operativo:** no implementadas; evaluar su necesidad antes de uso real y observar la ejecución con datos sintéticos en staging.
- [ ] **C — Preparación de staging:** verificar estado real del entorno, backups, aplicación de `0003`, compatibilidad de rollback y secuencia de actualización.
- [ ] **D — Despliegue y smoke controlados:** tras autorización expresa, migrar, desplegar, verificar API/Redis/WebSocket/reconciliación y realizar pruebas con usuarios sintéticos; registrar evidencia.
- [ ] **E — Cierre de M7:** documentar resultados, integrar a `main` por procedimiento acordado y registrar versión realmente desplegada.
- [ ] **Frontend:** coordinar Web/Mobile para REST, recepción de `alerts.refresh` y catch-up tras reconexión; no confundir aviso con recepción/lectura.
- [ ] **Protección infantil y gobierno de datos:** revisar tutela insegura bajo R-04, protocolos de escalamiento, confidencialidad, retención, auditoría y recuperación de desastres antes de usos reales.

### 11.3. Criterio de cierre

**Se acredita la validación funcional del backend M7 en rama de desarrollo:** M7.1–M7.4 superaron las pruebas especializadas y la regresión global **1.748/1.748** del checkpoint publicado `c7bf3b5`; los cambios adicionales del 15/10 superaron **171/171** pruebas de Alerts y **1.756/1.756** pruebas globales. **Esos cambios posteriores aún no tienen nuevo commit ni push.** Tampoco se acredita cierre operativo en staging de las funcionalidades nuevas, experiencia Web/Mobile ni aptitud para menores reales.

Cualquier paso a staging o integración en `main` requiere autorización del equipo, revisión de cambios e instrucciones de despliegue específicas. No se debe activar el worker por mera existencia del comando.

---

## 12. Procedimiento de actualización, integración y despliegue futuros

1. Revisar esta edición del documento frente al Manifiesto del Proyecto y al commit publicado `c7bf3b5`. Guardar la versión aprobada en `docs/m7-alerts-notifications.md` y verificar los cambios con Git. **No editar `heykids-backend/modules/alerts/README.md`.**
2. Mantener identificados los seis archivos modificados/nuevos del 15/10 (todavía sin commit). Se acreditan **171/171** pruebas Alerts, **1.756/1.756** pruebas globales y comprobaciones de código correctas; revisar el diff preparado y publicar únicamente después de verificar la documentación.
3. Revisar las nuevas unidades systemd y el comando de inspección de solo lectura; definir alertas operativas, umbrales y responsables según el entorno. Revisar por separado el timer preexistente de `reconcile_alerts`, preservando el corte histórico específico de staging.
4. Definir plan de migración `0003`, backup, restauración y compatibilidad de versiones antes de cualquier despliegue. El rollback de imagen **no deshace** una migración aplicada.
5. Tras aprobación, realizar el commit/push **de los cambios posteriores a `c7bf3b5`** y, en un paso independiente, decidir integración a `main` (preferiblemente mediante pull request). No utilizar `push --force` ni suponer que `main` ya incluye este desarrollo.
6. Solo después de autorización expresa: desplegar en staging, comprobar migraciones reales, salud de PostgreSQL/Redis/backend, rutas API, timer, worker y smoke con datos sintéticos; anotar hashes, estado de unidades y resultados observados en una nueva fecha de corte.
7. Mantener como pendientes separados la integración frontend, la evaluación de R-04 y los protocolos de protección infantil antes de cualquier utilización con menores reales.

> **Estado final de este documento:** M7.1–M7.4 **publicados en rama de desarrollo**; pruebas de recuperación, automatización systemd, diagnóstico y documentación **validados localmente, aún sin nuevo commit/push**; **171/171 Alerts OK y 1.756/1.756 pruebas globales OK**. El staging acreditado corresponde al **checkpoint histórico anterior**. No acredita despliegue reciente, recepción efectiva en dispositivos, worker periódico activo ni aptitud para menores reales.
