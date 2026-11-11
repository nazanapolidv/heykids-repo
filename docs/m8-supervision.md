# HeyKids! — M8 Supervision
## Documento técnico y funcional del milestone — versión de trabajo actualizada (17/10/2026)

| Campo | Estado / referencia |
|---|---|
| Proyecto | HeyKids! — tesis / MVP académico. |
| Milestone | **M8 — Supervision**. |
| Documento canónico | `docs/m8-supervision.md` del repositorio `heykids-repo` (versión de trabajo incorporada al repositorio). |
| Estado al corte | **EN DESARROLLO.** Filtro de Alerts integrado, contratos publicados y validaciones HTTP locales (anónimas y autenticadas) aprobadas. Integración Web/Mobile, validación autenticada de staging, revisión R-04 y cierre pendientes. |
| Rama / último commit verificado | `feat/m8-supervision`, commit técnico de referencia `0d99d56`. Sin merge ni despliegue M8 en staging. |
| Base | `main` en `fb666b9`, con M1–M7 integrados según las verificaciones del proyecto. |
| Evidencia local | Regresión **1.776/1.776**, Messaging **54/54**, sin migraciones pendientes. Los resultados anteriores son evidencia histórica. |
| Staging | **M8 no desplegado ni habilitado.** La última evidencia aportada de staging corresponde a M7, no a este commit. |
| Responsables | Nicolás: backend, seguridad, integración e infraestructura. Nazareno: Web/Mobile. Integración y aceptación: ambos. |
| Fuente funcional | Manifiesto del Proyecto; continuidad R-03/R-04 del roadmap y de M4.5. |

> **Leyenda de evidencia:** «Implementado» indica código existente examinado; «probado» indica ejecución de pruebas observada; «desplegado» requiere evidencia adicional de VPS; «pendiente» no debe presentarse como completado. Este documento es una **primera versión de M8**, no un acta de cierre.

---

## 1. Objetivo, alcance y límites

M8 integra una experiencia de **supervisión parental de lectura** para los adultos con relación de tutela activa respecto de un menor, reutilizando las autorizaciones de M4.5 (Messaging/Families), los servicios de M3 (Contacts) y la consulta de M7 (Alerts). El objetivo de producto incluye un panel Web/Mobile, no solo endpoints de backend.

### 1.1. Contrato funcional aprobado: R-03

- Ambos tutores **PRIMARY** y **SECONDARY** con tutela vigente pueden supervisar las conversaciones del menor.
- El alcance funcional incluye CHILD_CHILD, CHILD_GUARDIAN y CHILD_AUTHORIZED_ADULT. El campo `conversation_type` devuelve `CHILD_CHILD` o `CHILD_ADULT`; las modalidades con adultos comparten `CHILD_ADULT`.
- Se contempla **todo el historial**, incluidos mensajes anteriores a la incorporación del tutor supervisor.
- La supervisión no permite enviar, editar, borrar ni hacerse pasar por un participante.
- La pertenencia a una familia sin tutela vigente sobre ese menor no confiere acceso.
- Una revocación o inactividad elimina el permiso de lectura correspondiente; no habilita accesos a menores de otra familia.
- La supervisión cruzada debe explicarse claramente a los adultos y al menor: las conversaciones familiares **no son confidenciales frente al otro tutor autorizado**.

**Decisión M8:** se utiliza el modo de supervisión completa para el MVP académico. Los niveles `FULL / MODERATE / EXCEPTIONS` editables se posponen **post-MVP**: su aparición en mocks Web no constituye funcionalidad aprobada ni endpoint real.

### 1.2. Fuera del alcance y criterios de honestidad

- No ampliar los permisos de mensajería ni habilitar a un tutor a enviar mensajes como otro usuario.
- No sustituir el sistema de concesiones de alertas por el simple hecho de ser tutor actual.
- No implementar selección automática de un «adulto seguro», escalamiento externo ni niveles graduables en este milestone.
- No afirmar que un aviso WebSocket es una alerta recibida o leída por el dispositivo.
- **No apto todavía para uso con menores reales:** persiste el riesgo R-04 cuando un tutor implicado en violencia/abuso podría supervisar un relato o recibir una alerta. Requiere revisión específica de protección infantil, privacidad, retención y procedimientos operativos.

---

## 2. Dependencias y distribución de responsabilidades

| Módulo | Responsabilidad reutilizada en M8 |
|---|---|
| M1 Accounts | JWT adulto, sesión, usuarios activos y control de identidad. |
| M2 Families / M4.5 | Familias, menores visibles y `GuardianRelationship` vigente. |
| M3 Contacts | Solicitudes, relaciones y bloqueos supervisables, con sus propios permisos. |
| M4 / M4.5 Messaging | Historial cifrado, descifrado autorizado, paginación, permisos de lectura y auditoría. |
| M5–M6 | Moderación y señales de riesgo: **no se alteran por M8**. |
| M7 Alerts | Consulta y marcado de lectura basados en `AlertRecipient` y autorización actual; nuevo filtro por menor. |
| Web / Mobile | Selección de menor, interfaces de consulta y navegación; implementación a cargo de Nazareno. |

**Arquitectura:** monolito modular Django/DRF con PostgreSQL y compuerta transaccional compartida; Web React/TypeScript/Vite y Mobile React Native/Expo. M8 reutiliza servicios de dominio, no introduce una segunda autoridad de permisos en frontend.

---

## 3. Backend existente: supervisión de Messaging (M4.5)

### 3.1. API HTTP de solo lectura

Base: `/api/v1/messaging/`.

| Método | Ruta relativa | Resultado |
|---|---|---|
| GET | `supervision/children/{child_id}/conversations/` | Página de conversaciones del menor. Acepta `cursor` opcional. |
| GET | `supervision/children/{child_id}/conversations/{conversation_id}/` | Metadatos de conversación. |
| GET | `supervision/children/{child_id}/conversations/{conversation_id}/messages/` | Página de mensajes descifrados. Acepta `before`, `after` y `limit` conforme al serializer. |

Serialización de conversación: `id`, `conversation_type`, `counterpart_alias`, `created_at`, `last_message_at` (puede ser `null`). Serialización de mensaje: `id`, `conversation_id`, `sequence`, `sender_id`, **`body`**, `created_at`, `cursor`. Las listas responden `{results, next_cursor, has_more}`.

`before` y `after` son mutuamente excluyentes. El detalle de conversación rechaza parámetros de consulta no previstos mediante `EmptyQuerySerializer`. `limit` admite de **1 a 100** mensajes por página (**50 por defecto**), según `MessageHistoryQuerySerializer` y las constantes de `modules/messaging/pagination.py`.

### 3.2. Autorización y protección de contenido

- `SupervisionAPIView` hereda `MessagingAPIView` e incorpora `IsAuthenticated`, `IsActiveAccount`, `IsAdult`; throttling de ámbito `read`.
- Los servicios de `modules/messaging/supervision_services.py` verifican la relación de tutela específica bajo la compuerta de autorización. Una membresía familiar por sí sola no alcanza.
- La lectura de mensajes entrega `body` descifrado **solo tras autorizar** la consulta; es dato altamente sensible.
- Las respuestas heredan `Cache-Control: no-store, no-cache, max-age=0` y `Pragma: no-cache` de `MessagingAPIView`.
- Se registran eventos de auditoría de lectura: `SUPERVISION_CONVERSATION_READ`, `SUPERVISION_CONVERSATIONS_LISTED` y `SUPERVISION_MESSAGES_READ` según los servicios examinados.
- La API no concede POST/PATCH/DELETE de mensajes por supervisión; enviar sigue sujeto a autorización de participante.

### 3.3. Feature flag

`M45_SUPERVISION_API_ENABLED` es independiente de `M45_ADULT_ADMIN_API_ENABLED` y vale `False` por defecto. Con supervisión OFF, los adultos autenticados activos reciben `403/feature_disabled`; anónimos, tokens inválidos, cuentas inactivas y CHILD reciben `404/resource_not_found`.

**Configuración local verificada:** `docker compose exec -T backend` (puerto `127.0.0.1:8000`) reportó `M45_SUPERVISION_API_ENABLED=False` y `M45_ADULT_ADMIN_API_ENABLED=False`. Se creó un contenedor temporal `heykids-m8-supervision-smoke` en `127.0.0.1:8001` con supervisión `True` y administración M4.5 `False`, sin modificar los archivos Compose; ambos procesos comparten PostgreSQL y Redis de desarrollo. **El contenedor temporal fue retirado; puerto 8001 cerrado.** No se dispone de una constatación actual del valor efectivo en staging. No habilitar allí la flag sin una ventana controlada y revisión R-04.

---

## 4. Extensión M8 del módulo Alerts — M8.2-A

### 4.1. Cambio funcional

Se amplía el listado existente con un filtro **opcional** y retrocompatible:

`GET /api/v1/alerts/?subject_child_id={uuid}&limit=20&offset=0`

- Sin `subject_child_id`, se mantiene la semántica original de M7.
- Un UUID no válido en HTTP produce `400`; un UUID válido sin alertas autorizadas produce `results: []` y `next_offset: null`.
- El filtro se aplica a candidatos `AlertRecipient` **antes** de iterar y paginar.
- **Cada candidato filtrado continúa pasando por `_authorized_grant()`**, que valida captura, concesión, familia y tutela vigente. Nunca se autoriza una alerta por el solo UUID del menor.
- `offset` y `next_offset` cuentan **resultados actualmente autorizados**, nunca grants revocados.
- No se agregó migración ni se cambiaron los estados de entrega/lectura de M7.

### 4.2. Archivos y trazabilidad

| Archivo | Cambio |
|---|---|
| `heykids-backend/modules/alerts/api/serializers.py` | Campo opcional `subject_child_id = UUIDField(required=False)`. |
| `heykids-backend/modules/alerts/read_services.py` | Parámetro opcional, validación de UUID y filtro del queryset antes de la paginación. |
| `heykids-backend/modules/alerts/tests/test_api.py` | Ocho pruebas nuevas de M8, incluidas dos tutelas, aislamiento y paginación intercalada. |

**Commit:** `3a74d86` — `feat(alerts): add authorized per-child listing filter for M8`, publicado en la rama remota M8. La vista ya transfería `query.validated_data` al servicio y no requirió cambios. No se realizó merge a `main` ni despliegue.

### 4.3. API de Alerts conservada

| Operación | Ruta | Notas |
|---|---|---|
| Listar | `GET /api/v1/alerts/` | `limit` 1–50 (20 por defecto), `offset` 0–10000 (0 por defecto), `subject_child_id` opcional. |
| Detalle | `GET /api/v1/alerts/{alert_id}/` | Solo si existe una concesión actualmente autorizada. |
| Marcar lectura | `POST /api/v1/alerts/{alert_id}/read/` | Cuerpo vacío, idempotente; no es `PATCH`. |

Resumen de alerta: `alert_id`, `subject_child_id`, `event_at`, `granted_at`, `read_at`. No devuelve contenido de mensajes ni evidencias de riesgo. Las tres vistas de M7 requieren adulto autenticado activo y **concesión propia de destinatario**, y aplican encabezados `no-store`.

---

## 5. Familias y contactos: reutilización, sin endpoints nuevos

- Families: `GET /api/v1/families/` devuelve un **array** de familias (`FamilySerializer`) y `GET /api/v1/families/{family_id}/children/` devuelve un **array** de menores sobre los que el adulto conserva tutela `ACTIVE`. `ChildSerializer` expone `id`, `alias`, `user_type`, `birth_date`; minimizar la exposición de la fecha de nacimiento.
- Families: `GET /api/v1/families/{family_id}/children/{child_id}/guardians/` devuelve un **array** de tutelas activas, solo para tutores activos del menor. Los campos precisos de `GuardianRelationshipSerializer` aún requieren verificación.
- Contacts: los tres GET `/api/v1/contacts/children/{child_id}/requests/`, `/relationships/` y `/blocks/` usan `GuardianChildSupervisionBaseView`, autorización propia y **PageNumberPagination** con `page` y tamaño fijo **20** (sin `page_size` ajustable). Su envoltorio DRF es `count`, `next`, `previous`, `results`; las solicitudes incluyen `other_alias`, `direction`, `status` y fechas; las relaciones `other_alias`, `status` y fechas; los bloqueos `relationship_id`, `blocked_alias`, `reason`, `status` y fechas.
- La pantalla no debe inferir acceso a mensajes/alertas a partir de resultados de Families o Contacts; la autorización se comprueba nuevamente en cada servicio. Las respuestas HTTP específicas de error siguen pendientes de validación autenticada.

---

## 6. Frontend: responsabilidades y diagnóstico (no implementado por M8 aún)

**Responsable de implementación: Nazareno.** Nicolás mantiene backend, seguridad, documentación e infraestructura.

### 6.1. Auditoría Web del 17/10/2026

- React 19/TS 6/Vite 8, rutas `/dashboard/supervision`, `/dashboard/alerts`, `/dashboard/contacts`, `/dashboard/chat` ya registradas.
- `SupervisionPage.tsx` y `AlertsPage.tsx` usan **mocks**. La primera permite cambiar `FULL/MODERATE/EXCEPTIONS` solo en memoria: **no representa el alcance aprobado**.
- `supervisionService.ts` apunta a `/supervision/{childId}` y un PATCH de niveles que **no constituyen el contrato real de M8**.
- `alertsService.ts` apunta a `?childId=`, `PATCH /alerts/{id}` y `resolve`, incompatibles con las rutas/verbos reales de M7/M8.
- `useSupervisedChildren()` ya recorre Families y tutelas, y puede servir como base de selección de menor.
- `apiClient` mantiene access token en memoria y limpia `readCache` ante cambio de token; `readCache` tiene TTL de 30 segundos. Debe revisarse qué sucede con respuestas asíncronas y datos visibles ante logout/revocación/cambio de menor.

### 6.2. Auditoría Mobile del 17/10/2026

Expo 54/React Native, `expo-router`, cliente HTTP y refresh/almacenamiento seguro disponibles. La navegación identificada era infantil (`(child)`); la experiencia parental Mobile debe diseñarse e integrarse. No atribuirle funcionalidad M8 existente sin pruebas.

### 6.3. Requisitos de interfaz

- Selección de menor mediante Families; acceso read-only al historial por Messaging y consulta de Contacts y Alerts mediante sus APIs reales.
- Diferenciar `loading`, lista vacía, error de sesión, falta de autorización y feature deshabilitada sin mostrar datos previamente cargados de otra sesión.
- Al recibir `401`, `403` o `404` que impliquen pérdida de acceso, invalidar/retirar datos sensibles visibles y volver a verificar. No asumir automáticamente el significado específico de cada estado: revisar traducción real de errores.
- Evitar persistencia de plaintext en `localStorage`, archivos, logs de consola, analítica o caches durables; prevenir fugas en capturas, notificaciones y vistas previas cuando corresponda.
- Verificar `VITE_API_BASE_URL` y el prefijo real `/api/v1/` antes de conectar servicios. El default actual de `apiClient` observado era `http://localhost:8000/api`, que por sí solo no confirma la URL efectiva del entorno.

---

## 7. Evidencias de pruebas y checkpoint

| Comprobación | Evidencia observada el 17/10/2026 |
|---|---|
| TDD RED | Tres pruebas: una pasa y dos fallan correctamente antes de implementar el filtro. |
| TDD GREEN | Tres pruebas pasan después de la modificación. |
| Endurecimiento | Cuatro pruebas de autorización, revocaciones, UUID y compatibilidad pasan. |
| Dos menores supervisados | Una prueba pasa tras completar el fixture con PRIMARY y SECONDARY vigentes. |
| **Pruebas nuevas M8** | **8/8 OK** (incluidas dentro de la suite total). |
| **Regresión Alerts** | **179/179 OK**, 65,012 s, `M8_ALERTS_REGRESSION=OK`. |
| **Regresión backend inicial** | **1.764/1.764 OK**, 844,804 s, `M8_BACKEND_REGRESSION=OK` (evidencia histórica, anterior a las pruebas HTTP nuevas). |
| Supervisión M4.5 aislada | **19/19 OK**, 14,112 s, `M8_SUPERVISION_TARGETED_TESTS=OK`. |
| HTTP anónimo en proceso local | **5/5 OK**, `M8_HTTP_ANONYMOUS_SMOKE=OK`: `/health/` en `8001` → `200`; flag OFF en `8000` → `404`; tres rutas protegidas sin JWT en `8001` → `401`. En todas las respuestas supervisadas consultadas se confirmó `Cache-Control: no-store`. |
| HTTP autenticado real con base temporal | **3/3 OK**, `M8_AUTHENTICATED_LIVE_HTTP=OK`, 4,529 s. `LiveServerTestCase` + `urllib.request` y JWT reales: PRIMARY/SECONDARY autorizados; ajeno `404`; menor `403`; revocación `404`; listado, detalle, mensajes descifrados, paginación, incremento de auditoría, flag OFF `404` y `no-store`. Test `heykids-backend/modules/messaging/tests/test_m8_supervision_live_http.py`. |
| **Regresión backend final** | **1.767/1.767 OK**, 849,237 s, `M8_FULL_REGRESSION_WITH_LIVE_HTTP=OK`. Base de pruebas creada y destruida por Django. |
| Migraciones | `makemigrations --check --dry-run`: `No changes detected` tras la regresión final. |
| Git y publicación | `3a74d86` funcional y `cb487a3` documental publicados en `origin/feat/m8-supervision`. **`1cec03f`** agrega los 3 tests HTTP: commit local registrado, push pendiente. Sin merge ni despliegue. |

**Interpretación:** los 3 nuevos tests de `LiveServerTestCase` se incluyen en las 1.767 pruebas globales; no se suman nuevamente. Tampoco deben sumarse aparte las 19 pruebas dirigidas. En la regresión aparecieron registros de `IntegrityError`, `RuntimeError` y ausencia de Channel Layer sin impedir `OK`; su correspondencia con escenarios de fallo simulado no fue auditada individualmente. El smoke anónimo ejercitó los procesos Docker existentes, mientras que los tests autenticados levantaron un servidor HTTP real **dentro del runner Django con una base de datos de pruebas aislada**: no prueban el contenedor temporal `8001` mediante JWT contra la base persistente. No se ha validado M8 autenticado en staging ni se ha integrado Web/Mobile.

---

## 8. Seguridad, privacidad y riesgo R-04

1. **Fail closed:** tutelas, cuentas activas, pertenencia familiar y grants se revalidan en backend; evitar cualquier atajo basado en datos previamente consultados en cliente.
2. **Revocación concurrente:** existen pruebas de coordinación de revocación/lectura supervisada; conservar las garantías al integrar nuevas operaciones.
3. **Datos descifrados:** el `body` de mensajes supervisados es información privada de menores; minimizar exposición, no registrar en logs y evitar almacenamientos durables en cliente.
4. **HTTP no-cache:** ya presente en las vistas de Messaging/Alerts, pero no sustituye controles de caché y estado en frontend.
5. **R-04 pendiente:** la política de mostrar a ambos tutores, incluso si uno participa en la conversación, puede perjudicar a un menor en situaciones de violencia intrafamiliar. **No autorizar uso con menores reales sin evaluación específica**.
6. **Auditoría:** continuar registrando accesos sensibles sin incluir plaintext. La política global de retención y protocolo de incidentes permanece pendiente.

---

## 9. Despliegue y operación: aún no ejecutados para M8

- No se han modificado variables de staging ni habilitado `M45_SUPERVISION_API_ENABLED`.
- No se han desplegado los commits M8 en VPS ni realizado smoke HTTP autenticado en staging. Los tests HTTP con JWT aprobados utilizaron `LiveServerTestCase` y base temporal de Django en desarrollo local.
- No hay migraciones M8; cualquier despliegue requiere comprobar versión desplegada, rutas, configuración efectiva, encabezados HTTP, revocaciones, logs y rollback de imagen.
- Antes de staging: contrato de Naza revisado; caso de prueba con identidades sintéticas, feature flag habilitada **solo de manera controlada**, y separación de datos de prueba sin usar menores reales.
- Mantener la operación y automatización M7 sin reiniciar servicios de infraestructura inadvertidamente; coordinar ventanas de despliegue y respaldos con el runbook vigente de M7.

---

## 10. Bucketlist del milestone

- [x] M8.0 — Auditoría de servicios y dependencias.
- [x] M8.1 — Alcance de supervisión completa (R-03) aprobado para MVP; niveles graduables post-MVP.
- [x] M8.1-A — Auditoría de Families, Contacts, Messaging y Alerts.
- [x] M8.2-A — Filtro opcional de alertas por menor, ocho pruebas nuevas y commit `3a74d86` (publicado en rama M8).
- [x] M8.2-A — Regresión de Alerts y backend, sin migraciones nuevas.
- [x] M8.2-B — Auditoría estática y **19/19 pruebas dirigidas** de supervisión M4.5.
- [x] M8.2-C — Contrato inicial para Nazareno versionado en `cb487a3` y publicado; paginaciones Families/Contacts/Messaging/Alerts auditadas. **Sigue abierto** completar campos de `GuardianRelationshipSerializer`, matriz detallada de errores y API base efectiva para Web.
- [x] M8.2-D — Documento canónico inicial `docs/m8-supervision.md` versionado en `cb487a3` (no equivale a aprobación final del milestone).
- [x] M8.3-A — Rama M8 publicada hasta `0840187`; integrada posteriormente en `main` mediante `e9fbf20`.
- [x] M8.3-B — Backend M8 temporal en loopback `127.0.0.1:8001`, flags verificadas; backend habitual `127.0.0.1:8000` sin supervisión.
- [x] M8.3-C — Cinco comprobaciones HTTP anónimas, respuestas y encabezados `no-store`.
- [x] M8.3-D/E — Tres pruebas HTTP autenticadas con base de Django aislada y regresión completa **1.767/1.767**, sin migraciones.
- [x] M8.3-F — Pruebas HTTP autenticadas permanentes versionadas y publicadas en Git.
- [x] M8.3-G — Evidencias registradas en Git, commits publicados, backend temporal retirado y flags habituales verificadas como deshabilitadas.
- [ ] M8.3-H — Contrato principal actualizado; quedan detalles de GuardianRelationshipSerializer, traducción de errores y API base efectiva de clientes.
- [ ] M8.4 — Integración técnica Backend/Web/Mobile validada con 2.340 pruebas automatizadas; pendiente QA conjunto de revocación, sesiones, paginación, segundo plano y privacidad.
- [ ] M8.5 — Backend M8 desplegado y saludable en staging; pendiente QA autenticado con datos sintéticos aislados y activación temporal controlada de supervisión.
- [ ] M8.6 — Merge a `main` completado; pendientes revisión R-04, aceptación conjunta y cierre definitivo del milestone.

---

## 11. Criterios de cierre y próximos pasos

M8 **no se considera cerrado** hasta contar, como mínimo, con: backend y contratos aprobados; integración funcional Web y Mobile o justificación explícita de alcance aceptado; pruebas de revocación y separación de familias; validación autenticada de staging; revisión de privacidad y riesgo R-04 acorde al uso previsto; documentación canónica actualizada; y trazabilidad de commits/PR/merge.

**Siguiente checkpoint:** coordinar QA funcional con Nazareno en un entorno aislado con datos sintéticos. La aceptación definitiva permanece pendiente de R-04. No exponer revocación extraordinaria ni activar supervisión sobre datos de menores reales.


---

## Adenda de integración M8.4 — 09/11/2026

### Ajustes solicitados por Nazareno

- `e130736`: nuevo `GET /api/v1/accounts/me/`. Devuelve `id`, `alias` y `user_type` del usuario JWT autenticado y activo, tanto ADULT como CHILD.
- El refresh Web conserva su contrato original: devuelve únicamente `access`.
- `0d99d56`: HTTP 405 ahora devuelve el código `method_not_allowed`.
- Con supervisión OFF, los adultos activos autenticados reciben HTTP 403 con `feature_disabled`.
- Las solicitudes no elegibles mantienen HTTP 404 con `resource_not_found`.
- `conversation_type` devuelve `CHILD_CHILD` o `CHILD_ADULT`. Las modalidades funcionales CHILD_GUARDIAN y CHILD_AUTHORIZED_ADULT utilizan el tipo físico CHILD_ADULT.
- Pruebas Accounts: 7/7 nuevas y 198/198 del módulo.
- Pruebas dirigidas Messaging: 54/54 aprobadas.
- Regresión backend completa: **1.776/1.776 aprobadas**.
- Migraciones: `No changes detected`.

### Pendientes

Los commits están registrados localmente. Falta sincronizarlos con GitHub, completar la integración con Nazareno y realizar merge y despliegue conjunto en staging.

La revisión de seguridad R-04 continúa pendiente. Las pruebas técnicas no autorizan el uso con menores reales.


---

## Actualización de cierre técnico — 11/11/2026

### Integración y validaciones

- `main`: `e9fbf20`, integración de Backend M8 y Web/Mobile.
- Backend: 1.780/1.780 pruebas aprobadas.
- Web: 366/366 pruebas aprobadas; build y lint sin errores.
- Mobile: 194/194 pruebas aprobadas; lint aprobado.
- Total: 2.340 pruebas automatizadas, en ejecuciones separadas.
- Migraciones pendientes: ninguna.

### Staging

- Rama local VPS: `staging/m8-supervision`.
- Código integrado: `e9fbf20`.
- Imagen backend: `heykids-staging-backend:m8-e9fbf20`.
- Backend, PostgreSQL y Redis saludables.
- `/health/` correcto y `/accounts/me/` accesible.
- Las flags M4.5 permanecen deshabilitadas.
- Timers de Alerts M7 preservados y activos.
- Imagen antigua M7 conservada como rollback temporal.

Se preparó `/opt/heykids/qa-m8/compose.qa.yml` para un
posible entorno de QA aislado, pero no se levantaron
contenedores de QA ni se crearon credenciales o datos nuevos.

### Revocación de tutores

Se confirmó que la API ordinaria permite revocar un SECONDARY
si el menor conserva al menos dos tutores activos.

Para QA se utilizará un PRIMARY y dos SECONDARY, revocando
uno de los secundarios con la pantalla abierta.

La revocación extraordinaria de Families permanece
exclusivamente como servicio interno; no se expone como API.

### Pendientes para aceptación final

- QA funcional Web/Mobile con identidades sintéticas.
- Verificación en Android real, incluyendo FLAG_SECURE.
- Validación de revocación, sesiones, paginación,
  segundo plano y separación entre familias.
- Revisión de seguridad y privacidad R-04.
- Aprobación conjunta con Nazareno.

**Estado:** entrega técnica del backend M8.4 completada.
El milestone M8 y su aceptación funcional definitiva
continúan abiertos.
