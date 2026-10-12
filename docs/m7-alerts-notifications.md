# HeyKids! — M7 Alerts & Notifications
## Cierre técnico del checkpoint backend: captura, materialización y recuperación

**Proyecto:** HeyKids! — tesis / MVP académico.  
**Milestone:** M7 — Alerts & Notifications.  
**Estado al corte:** **CHECKPOINT BACKEND VALIDADO Y DESPLEGADO EN STAGING**. La experiencia completa de notificaciones a tutores **NO está terminada**.  
**Fecha de corte:** 12/10/2026 (Argentina, UTC−3).  
**Repositorio:** `heykids-repo`.  
**Rama de desarrollo y validación:** `feat/m7-alerts-notifications`.  
**Último commit de la rama publicado al corte:** `c1c8cce` — `test(alerts): validate real commits and reconciliation idempotency`.  
**Código backend ejecutado en staging:** `c7b272c` — `fix(alerts): enforce reconciliation cutoff for historical decisions`. El commit posterior `c1c8cce` solo agrega una prueba automatizada.  
**Ruta documental canónica:** `docs/m7-alerts-notifications.md`.

> **Regla de precedencia:** este documento registra el *as-built* y las validaciones comprobadas del checkpoint backend M7. No reemplaza el manifiesto funcional del proyecto ni acredita funcionalidades futuras de autorización, consulta o entrega de notificaciones. Las decisiones funcionales objetivo de documentos anteriores se distinguen aquí del comportamiento realmente implementado. No habilitar escenarios con menores reales basándose únicamente en este checkpoint.

---

## 1. Objetivo y alcance del cierre

M7 incorpora al monolito modular un mecanismo durable para **registrar alertas** originadas por señales de **Moderation (M5)** y evaluaciones de **Risk (M6)**, conservar **evidencias**, capturar la **audiencia histórica de tutela al momento del evento** y recuperar procesamiento posterior al commit que pudiera quedar incompleto por una interrupción.

Se validó la integración con las operaciones reales de Messaging `CHILD↔CHILD` y `CHILD↔ADULT`, sin cambiar el contrato de autorización de mensajes de los módulos anteriores.

### 1.1. Capacidades acreditadas

| Capacidad | Estado comprobado |
|---|---|
| Modelos, restricciones y migraciones de Alerts | **Implementado y migrado en staging** |
| Captura transaccional de tutores para decisiones nuevas con señales | **Implementado y probado** |
| Materialización de alertas y evidencias de M5/M6 | **Implementado y probado** |
| Coordinación después del commit: M7 → M6 → M7 | **Implementado y probado** |
| Recuperación idempotente mediante `reconcile_alerts` | **Implementado y probado** |
| Corte temporal obligatorio para excluir historial previo a M7 | **Implementado y verificado en staging** |
| Servicio y timer systemd cada 15 minutos | **Instalados y con ejecución automática observada** |
| Prueba integral con commit de PostgreSQL real | **Aprobada en base temporal de desarrollo** |

### 1.2. Capacidades NO acreditadas

- Selección funcional y concesión automática de acceso a los adultos: **no implementadas en este flujo**.
- API para listar/consultar alertas, marcar lectura o revocar acceso conforme a permisos vigentes: **no acreditada en M7 backend**.
- Envío, entrega, reintento y acuse de notificaciones externas (push/WebSocket u otros canales): **no acreditados**.
- Interfaz de consulta y supervisión en Web/Mobile: **fuera de este checkpoint**, a coordinar con los responsables del frontend y M8.
- Prueba con un evento sintético nuevo contra la **base habitual de staging**: **no realizada**. No confundirla con el smoke local ni con la ejecución del timer sobre un conjunto vacío.

**Consecuencia:** una señal prioritaria, una alerta persistida y un aviso entregado/leído son hechos distintos. La aplicación **no debe afirmar que un tutor fue notificado** cuando solo se persistió una señal o alerta.

---

## 2. Arquitectura e integración

**Despliegue:** monolito modular Django/DRF con PostgreSQL, Redis y Uvicorn, ejecutado mediante Docker Compose en una VPS de staging. La automatización de recuperación se implementó mediante systemd en el host Linux.

**Recorrido funcional:**

```text
Mensaje / intento de envío (Messaging)
    │
    ├── Autorización y controles existentes del chat
    └── Moderation M5: decisión y, si corresponde, señales
           │
           ├── M7: captura histórica de audiencia
           │      (dentro de la transacción original)
           │
           └── COMMIT de PostgreSQL
                  │
                  └── callback post-commit robusto
                         │
                         ├── M7: materializar desde señales M5
                         ├── M6: procesar Risk
                         └── M7: materializar/enriquecer desde M6

Recuperación independiente (systemd timer)
    └── reconcile_alerts --since ...
           └── reexaminar decisiones durables elegibles
```

### 2.1. Servicios y puntos de integración

| Ruta del repositorio | Responsabilidad |
|---|---|
| `heykids-backend/modules/messaging/services.py` | Ruta de envío CHILD↔CHILD e integración con M7. |
| `heykids-backend/modules/messaging/adult_message_services.py` | Rutas CHILD↔ADULT e integración con M7. |
| `heykids-backend/modules/alerts/capture_services.py` | Captura transaccional del contexto histórico. |
| `heykids-backend/modules/alerts/capture_integration.py` | Adaptador tolerante a fallos de captura. |
| `heykids-backend/modules/alerts/materialization_services.py` | Construcción idempotente de alertas/evidencias según M5/M6. |
| `heykids-backend/modules/alerts/integration.py` | Programación y ejecución post-commit de M7/M6/M7. |
| `heykids-backend/modules/alerts/management/commands/reconcile_alerts.py` | Reconciliación durable por lotes. |
| `deploy/systemd/heykids-alerts-reconcile.service` | Ejecución supervisada de la tarea de recuperación. |
| `deploy/systemd/heykids-alerts-reconcile.timer` | Programación periódica. |

### 2.2. Comportamiento transaccional

- La captura de audiencia ocurre durante la transacción autorizada de Messaging y **antes del commit**, únicamente para decisiones nuevas con señales. Los reintentos idempotentes de envíos previamente decididos no deben recapturar tutelas actuales.
- La captura y sus candidatos se guardan de manera atómica. La ausencia de captura ante un fallo **no se reinterpreta como una captura vacía válida**.
- El procesamiento de Risk y Alerts se programa mediante `transaction.on_commit` con aislamiento del fallo posterior. Un error posterior no deshace retroactivamente una decisión de Messaging ya confirmada.
- El coordinador puede intentar materializar primero por señales M5, ejecutar Risk y después enriquecer o completar la materialización con resultados M6.
- No se reconstruyen capturas históricas faltantes al reintentar una decisión antigua.

---

## 3. Persistencia y reglas de integridad

El módulo utiliza **cinco modelos** principales.

| Modelo | Finalidad | Garantía relevante |
|---|---|---|
| `Alert` | Alerta de una decisión para un menor concreto. | Unicidad por `(trigger_decision, subject_child)`; índice por menor/fecha. |
| `AlertEvidence` | Evidencia vinculada a una alerta. | Exactamente una fuente: señal M5 **o** evaluación M6; unicidad por fuente y alerta. |
| `AlertAudienceCapture` | Captura de tutela en el instante del evento para un menor. | Unicidad por decisión/menor; `completed_at` indica captura íntegra. |
| `AlertAudienceAtEvent` | Candidato adulto y relación de tutela registrados históricamente. | Unicidad de adulto y de relación por captura. |
| `AlertRecipient` | Concesión explícita de acceso de un adulto a una alerta. | Requiere candidato histórico correspondiente; unicidad por alerta/adulto. |

La existencia de `AlertRecipient` como modelo **no significa** que M7 ya conceda esos accesos en el flujo actual. En las pruebas de materialización se verificó expresamente que es posible tener alertas y evidencias con **cero** destinatarios concedidos.

### 3.1. Captura completa y candidatos históricos

- `completed_at = NULL`: captura no certificada como completa.
- `completed_at` con fecha: captura completada, incluso si había **cero candidatos**.
- `AlertAudienceAtEvent` conserva el vínculo con el adulto y la `GuardianRelationship` correspondiente al evento.
- Un candidato histórico **no es una autorización actual**, ni una concesión de lectura por sí mismo.
- Para CHILD↔CHILD se capturan por separado los contextos de ambos menores; para CHILD↔ADULT, el del menor participante.

### 3.2. Criterios de materialización

- Las señales `PRIORITY_SIGNAL` de M5 pueden materializar alertas sin requerir una escalada previa de M6.
- Las evaluaciones de Risk con resultado `ESCALATED` pueden generar o enriquecer alertas conforme a la atribución normalizada del menor afectado.
- Una señal ordinaria sin criterio de escalada no debe crear una alerta injustificada.
- Una misma decisión puede revisarse varias veces sin duplicar su alerta lógica ni sus vínculos de evidencia.
- La atribución al menor se deriva de las perspectivas normalizadas de M5/M6: **no** se crean alertas automáticamente para todos los menores solo por haber sido capturados como audiencia de una conversación.

### 3.3. Privacidad y autorización

- No duplicar texto plano del mensaje ni secretos en las tablas de Alerts, el journal o los logs de recuperación.
- No inferir acceso a partir de la pertenencia familiar ni de una tutela que esté activa **hoy**.
- Las futuras APIs deberán revalidar el permiso actual además de verificar la procedencia histórica del candidato y de cualquier concesión.
- **Riesgo funcional no resuelto:** un tutor implicado en una situación de violencia intrafamiliar podría resultar un destinatario inseguro si en el futuro se notifica indiscriminadamente a todos los adultos autorizados. La doble tutela no resuelve esa amenaza. Requiere revisión específica de protección infantil antes de utilizar datos de menores reales.

---

## 4. Recuperación durable e idempotencia

### 4.1. Comando de Django

```bash
python manage.py reconcile_alerts \
  --batch-size 100 \
  --since "2026-10-12T18:02:03.291316+00:00"
```

**Semántica:**

- `--since` es **obligatorio**, debe ser una fecha ISO 8601 válida **con zona horaria**, y filtra inclusivamente por `ModerationDecision.created_at`.
- El recuperador examina las decisiones **persistidas** que tienen señales de Moderation y cumplen el límite temporal.
- Utiliza paginación por lotes y vuelve a intentar la coordinación de Risk y Alerts.
- El procesamiento es idempotente: una repetición exitosa no debe duplicar evaluaciones, alertas o evidencias ya existentes.
- **No** reconstruye capturas de audiencia pasadas, no concede permisos a adultos ni envía notificaciones externas.
- El límite es **fijo**, no una ventana móvil de quince minutos. Permite volver a examinar todo el historial posterior al inicio elegido, incluso después de una caída prolongada.

### 4.2. Exclusión del historial anterior a M7

Durante el despliegue se auditó staging antes de la primera reconciliación:

| Dato | Resultado observado |
|---|---:|
| Decisiones M5 con señales existentes | 7 |
| Decisiones anteriores al corte | 7 |
| Decisiones desde el corte | 0 |
| Señales ordinarias | 6 |
| Señales prioritarias | 1 |
| Evaluaciones Risk existentes | 6: 4 `ESCALATED`, 2 `NO_ESCALATION` |
| Capturas, alertas, evidencias y destinatarios M7 | 0 |

Las decisiones databan del **25 al 30 de septiembre de 2026**. La migración `alerts.0001` se aplicó el **12/10/2026 a las 18:02:03.291316 UTC**. Se adoptó esa fecha como **límite inferior conservador de staging**, sin confundirla con el instante exacto de activación del nuevo contenedor.

**Decisión funcional aprobada:** conservar las siete decisiones y evaluaciones históricas en Moderation/Risk, pero **no producir alertas retrospectivas para ellas mediante el recuperador**. No hay evidencia temporal fiable para reconstruir sus destinatarios. El filtro `--since` implementa esta decisión **en la reconciliación**; no es una operación de borrado ni modifica los registros antiguos.

**Advertencia de entorno:** este `--since` es exclusivo de staging. En otros entornos se debe determinar y documentar un corte propio; no copiar la fecha sin evaluación.

---

## 5. Automatización con systemd en staging

### 5.1. Servicio

`heykids-alerts-reconcile.service` es una unidad `Type=oneshot` ejecutada en el host de la VPS. Invoca el comando Django **dentro del contenedor backend existente** mediante `docker compose exec -T`; no crea otro servidor Uvicorn ni reinicia PostgreSQL o Redis.

- `WorkingDirectory`: `/opt/heykids/staging/heykids-repo`.
- Compose: `--env-file ../env/staging.env -f compose.staging.yml`.
- `flock -n -E 75` usa `/run/heykids-alerts/reconcile.lock` para impedir el solapamiento de ejecuciones que comparten ese bloqueo.
- `TimeoutStartSec=12min` limita el tiempo máximo de arranque/ejecución del proceso oneshot.
- Salida y errores: journal de systemd (`journalctl`).
- Un `ActiveState=inactive` después de `Result=success` es **normal** para este servicio oneshot.

### 5.2. Timer

`heykids-alerts-reconcile.timer` utiliza:

```ini
[Timer]
OnCalendar=*:0/15
Persistent=true
AccuracySec=1min
Unit=heykids-alerts-reconcile.service
```

Programa ejecuciones aproximadamente en los minutos **00, 15, 30 y 45**. `Persistent=true` permite recuperar una activación omitida cuando el timer vuelve a estar activo; no equivale a ejecutar una vez por cada intervalo perdido.

### 5.3. Primera ejecución automática efectivamente observada

- **12/10/2026, 16:00:33 (UTC−3):** el timer activó el servicio.
- **16:00:34:** `examinadas=0 correctas=0 fallidas=0`.
- Resultado: `success`, código de salida `0`.
- Siguiente ejecución indicada por systemd: **16:15 (UTC−3)**.

**Interpretación exacta:** quedó acreditado que timer → servicio → Docker Compose → Django funciona automáticamente sobre un conjunto elegible vacío. **No** constituye, por sí solo, una prueba de recuperación de una decisión incompleta en la base habitual de staging.

### 5.4. Comandos operativos de referencia

```bash
# Consultar la programación.
systemctl list-timers --all heykids-alerts-reconcile.timer

# Consultar el estado de las unidades.
systemctl status heykids-alerts-reconcile.timer
systemctl status heykids-alerts-reconcile.service

# Leer los registros de reconciliación.
sudo journalctl -u heykids-alerts-reconcile.service -n 50 --no-pager

# Ejecutar manualmente mediante el servicio configurado.
sudo systemctl start heykids-alerts-reconcile.service

# Verificar los contenedores sin reiniciarlos.
cd /opt/heykids/staging/heykids-repo
sudo docker compose --env-file ../env/staging.env -f compose.staging.yml ps
```

**Operación ante fallos:** revisar primero `Result`, `ExecMainStatus` y journal; comprobar salud de backend/PostgreSQL/Redis y disponibilidad del contenedor. No repetir despliegues ni restaurar la base automáticamente. La salida `75` de `flock` indica conflicto por lock, no necesariamente corrupción de datos. La periodicidad sola no garantiza una alerta entregada.

---

## 6. Migraciones, despliegue y recuperación

### 6.1. Esquema aplicado

- `alerts.0001_initial`: creación de los cinco modelos, índices y restricciones.
- `alerts.0002_alter_alertaudiencecapture_completed_at`: `completed_at` admite `NULL`.
- Verificación en staging: **2/2 aplicadas**, `migrate --plan` sin operaciones pendientes, `manage.py check` sin problemas.
- El ajuste posterior de `--since` **no requiere nuevas migraciones**.

### 6.2. Staging confirmado

| Componente | Situación observada |
|---|---|
| Rama en VPS | `staging/m7-alerts` |
| Backend ejecutado | `c7b272c` (funcionalmente igual a la rama posterior `c1c8cce`, que solo añadió un test) |
| Imagen de backend ejecutada | `sha256:5d7caf40d2881eec39fab01e9980320140fac2c763de3801ca1a6193f03468ed` |
| Backend | `healthy` |
| PostgreSQL 18 Alpine | `healthy`, contenedor conservado |
| Redis 8 Alpine | `healthy`, contenedor conservado |
| `/health/` | `django=ok`, `postgres=ok`, `redis=ok` |
| `heykids-staging.service` | `active` |
| Timer de recuperación | `enabled` y `active`; ejecución automática observada |

Se creó y verificó un respaldo pre-M7 de PostgreSQL antes de aplicar las migraciones; también se conservaron etiquetas de las imágenes anteriores para facilitar una recuperación **del código**. La recuperación de datos después de una migración debe planificarse por separado: **volver a una imagen anterior no revierte el esquema ni restaura datos**.

El despliegue se realizó recreando **solo el backend** con `docker compose up -d --no-deps --no-build --force-recreate backend`, manteniendo PostgreSQL y Redis en sus contenedores originales.

---

## 7. Evidencias de validación

### 7.1. Pruebas automatizadas locales

| Validación | Resultado |
|---|---|
| Pruebas específicas del comando después de añadir `--since` | **14/14 OK** |
| Regresión Alerts + Risk, después del ajuste temporal | **168/168 OK** |
| Regresión global backend, después del ajuste temporal | **1646/1646 OK** |
| Smoke con commit real, aislado | **1/1 OK** |
| Regresión Alerts + Risk incorporando el smoke | **169/169 OK** |
| Regresión global final backend | **1647/1647 OK** |
| `makemigrations --check --dry-run` | **Sin cambios detectados** |

**Smoke incorporado:** `heykids-backend/modules/alerts/tests/test_real_commit_smoke.py`.

Se empleó `TransactionTestCase` para realizar commits reales, a diferencia de las pruebas `TestCase` que capturan callbacks `on_commit`. El smoke verifica envío por `send_message`, señal prioritaria M5, capturas completas separadas por menor, evaluación Risk, alertas y evidencias, ausencia deliberada de concesiones automáticas de `AlertRecipient` y dos reconciliaciones sin duplicaciones.

Los mensajes de log `IntegrityError`, `RuntimeError` o ausencia simulada de Channel Layer, observados en la regresión, proceden de escenarios de fallo controlado; la suite terminó en `OK`.

**Aislamiento:** el smoke corrió sobre la base **temporal de pruebas en desarrollo**, destruida al finalizar. No se generaron estos mensajes sintéticos en la base habitual de staging ni se realizaron pruebas con menores reales.

### 7.2. Verificaciones de staging

- Build de la imagen, chequeos de Django, migraciones y `/health/` satisfactorios.
- `reconcile_alerts --help` confirma `--since` obligatorio.
- Auditoría antes y después del primer barrido: **7 decisiones históricas excluidas**, **0 elegibles**, **0 capturas/alertas/evidencias/destinatarios**.
- Primer barrido manual: `examinadas=0 correctas=0 fallidas=0`, código `0`.
- Prueba manual del servicio systemd: `Result=success`, `ExecMainStatus=0`.
- Primera ejecución **automática** observada el 12/10/2026 a las 16:00:33 (UTC−3), también exitosa.

**Limitación de la evidencia:** las pruebas locales acreditan materialización y recuperación sobre datos sintéticos; las verificaciones de staging acreditan despliegue, exclusión histórica y planificación/ejecución automática, pero no una materialización nueva contra su base persistente habitual.

---

## 8. Trazabilidad de commits principales

| Commit | Hito |
|---|---|
| `e7fc7f9` | Modelos y migración inicial de Alerts. |
| `b664560` | Captura histórica de audiencia. |
| `3db1ac0` | Integración de captura con Messaging. |
| `659ba5a` | Materialización de alertas y evidencias. |
| `3645774` | Orquestación post-commit de Alerts y Risk. |
| `cd9d029` | Reconciliación durable, tests y unidades systemd. |
| `bd4c626` | Integración de cambios recientes de `origin/main` en la rama M7. |
| `c7b272c` | Corte temporal obligatorio para excluir decisiones previas a M7. |
| `c1c8cce` | Smoke con commit real e idempotencia. |

**Estado de integración:** al redactar este documento, los commits de M7 estaban publicados en `origin/feat/m7-alerts-notifications`. **La integración posterior a `main` queda pendiente de realizar y verificar**. Actualizar esta sección tras completar el merge y publicar `main`; no asumir que ya ocurrió.

---

## 9. Pendientes y puerta de cierre funcional

### 9.1. Backlog posterior al checkpoint backend

1. **Destinatarios y concesiones:** definir condiciones de elegibilidad, consentimiento, otorgamiento/revocación de `AlertRecipient`, concurrencia y permisos vigentes.
2. **Lectura y supervisión:** APIs de consulta, marcado de lectura, aislamiento por menor/familia, revalidación de tutela y prohibición de divulgación cruzada; coordinar con M8.
3. **Notificaciones:** canal(es) de entrega, preferencias, colas, reintentos, estados distinguibles y observabilidad de entrega fallida.
4. **Protección infantil:** revisión específica de escenarios de tutor potencialmente implicado, confidencialidad, rutas de ayuda y mensajes veraces a los menores.
5. **Pruebas de entrega:** E2E con datos sintéticos, fallos de infraestructura, recuperación después de caídas, permisos revocados y validación de estados enviado/entregado/leído.
6. **Operación futura:** métricas y alertas del recuperador, política de retención, documentación de recuperación ante desastres y adaptación del límite `--since` a cada entorno.

### 9.2. Criterio de cierre

**Se declara validado el checkpoint de infraestructura backend de M7**: captura histórica, persistencia, materialización de alertas/evidencias, coordinación post-commit, reconciliación idempotente, protección del historial previo y automatización con systemd en staging.

**No se declara cerrada la funcionalidad completa “Alerts & Notifications” de cara a tutores ni listo el proyecto para menores reales.** Faltan el modelo operativo de concesiones, controles de lectura, entrega y estados de notificaciones, y su validación de seguridad.

---

## 10. Próximo paso de integración documental

Guardar esta versión en `docs/m7-alerts-notifications.md`, revisar el árbol del repositorio, incorporar **solo la documentación final** y retirar el borrador de inicio de M7 si el equipo decide reemplazarlo. **No borrar automáticamente otros documentos históricos (por ejemplo, los de cierre de M6) solo por quedar sin seguimiento en Git.**

Una vez verificado el documento, integrar mediante Git la rama `feat/m7-alerts-notifications` en `main` y publicar `origin/main`, resolviendo previamente cualquier divergencia del remoto **sin `push --force`**. Confirmar el commit final y el estado de staging antes de considerar terminado el ciclo de integración.
