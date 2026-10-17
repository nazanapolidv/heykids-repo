# HeyKids! — M8 Supervision
## Documento técnico y funcional del milestone — versión inicial de trabajo (17/10/2026)

| Campo | Estado / referencia |
|---|---|
| Proyecto | HeyKids! — tesis / MVP académico. |
| Milestone | **M8 — Supervision**. |
| Documento canónico previsto | `docs/m8-supervision.md` del repositorio `heykids-repo`. |
| Estado al corte | **EN DESARROLLO.** M8.2-A implementado y validado en Ubuntu local; integración Web/Mobile, validación autenticada de staging y cierre pendientes. |
| Rama / último commit verificado | `feat/m8-supervision` / **`3a74d86`**, árbol limpio después de las pruebas dirigidas. No consta push/merge de M8. |
| Base | `main` en `fb666b9`, con M1–M7 integrados según las verificaciones del proyecto. |
| Evidencia local | **179/179 Alerts**, **1.764/1.764 backend**, `makemigrations --check --dry-run`: `No changes detected`; **19/19** pruebas dirigidas de supervisión M4.5. |
| Staging | **M8 no desplegado ni habilitado.** La última evidencia aportada de staging corresponde a M7, no a este commit. |
| Responsables | Nicolás: backend, seguridad, integración e infraestructura. Nazareno: Web/Mobile. Integración y aceptación: ambos. |
| Fuente funcional | Manifiesto del Proyecto; continuidad R-03/R-04 del roadmap y de M4.5. |

> **Leyenda de evidencia:** «Implementado» indica código existente examinado; «probado» indica ejecución de pruebas observada; «desplegado» requiere evidencia adicional de VPS; «pendiente» no debe presentarse como completado. Este documento es una **primera versión de M8**, no un acta de cierre.

---

## 1. Objetivo, alcance y límites

M8 integra una experiencia de **supervisión parental de lectura** para los adultos con relación de tutela activa respecto de un menor, reutilizando las autorizaciones de M4.5 (Messaging/Families), los servicios de M3 (Contacts) y la consulta de M7 (Alerts). El objetivo de producto incluye un panel Web/Mobile, no solo endpoints de backend.

### 1.1. Contrato funcional aprobado: R-03

- Ambos tutores **PRIMARY** y **SECONDARY** con tutela vigente pueden supervisar las conversaciones del menor.
- El alcance incluye `CHILD_CHILD`, `CHILD_GUARDIAN` y `CHILD_AUTHORIZED_ADULT` (adultos no tutores previamente autorizados).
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

`M45_SUPERVISION_API_ENABLED` es independiente de `M45_ADULT_ADMIN_API_ENABLED` y su **valor predeterminado es `False`**. Con la flag deshabilitada, `SupervisionAPIView.initial()` devuelve un `404` antes de la autorización regular. Los tests específicos utilizan una configuración habilitada controlada.

**No se dispone de una constatación actual del valor efectivo en staging.** No habilitar la flag en staging ni modificar sus variables hasta definir una ventana de validación y revisar R-04; hacer smoke HTTP con adulto de prueba y comprobar aislamiento, revocaciones y encabezados.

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

**Commit local:** `3a74d86` — `feat(alerts): add authorized per-child listing filter for M8`. La vista ya transfería `query.validated_data` al servicio y no requirió cambios. No consta push/merge ni despliegue de este commit.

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
| **Regresión backend** | **1.764/1.764 OK**, 844,804 s, `M8_BACKEND_REGRESSION=OK`. |
| Migraciones | `makemigrations --check --dry-run`: `No changes detected`. |
| Supervisión M4.5 aislada | **19/19 OK**, 14,112 s, `M8_SUPERVISION_TARGETED_TESTS=OK`. |
| Git | `3a74d86` en `feat/m8-supervision`, sin cambios pendientes en el último checkpoint observado. |

**Interpretación:** las 19 pruebas de supervisión están incluidas en las 1.764 pruebas globales; no deben sumarse como pruebas diferentes. En la ejecución aparecieron registros de `IntegrityError`, `RuntimeError` y ausencia de Channel Layer que **no impidieron el resultado final `OK`**; su correspondencia exacta con pruebas de fallo simulado no se auditó individualmente. No se han probado aún Web/Mobile M8 ni HTTP autenticado de M8 sobre staging.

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
- No se ha desplegado el commit `3a74d86` a VPS ni realizado smoke HTTP con JWT adulto para M8.
- No hay migraciones M8; cualquier despliegue requiere comprobar versión desplegada, rutas, configuración efectiva, encabezados HTTP, revocaciones, logs y rollback de imagen.
- Antes de staging: contrato de Naza revisado; caso de prueba con identidades sintéticas, feature flag habilitada **solo de manera controlada**, y separación de datos de prueba sin usar menores reales.
- Mantener la operación y automatización M7 sin reiniciar servicios de infraestructura inadvertidamente; coordinar ventanas de despliegue y respaldos con el runbook vigente de M7.

---

## 10. Bucketlist del milestone

- [x] M8.0 — Auditoría de servicios y dependencias.
- [x] M8.1 — Alcance de supervisión completa (R-03) aprobado para MVP; niveles graduables post-MVP.
- [x] M8.1-A — Auditoría de Families, Contacts, Messaging y Alerts.
- [x] M8.2-A — Filtro opcional de alertas por menor, ocho pruebas nuevas y commit local `3a74d86`.
- [x] M8.2-A — Regresión de Alerts y backend, sin migraciones nuevas.
- [x] M8.2-B — Auditoría estática y **19/19 pruebas dirigidas** de supervisión M4.5.
- [ ] M8.2-C — Consolidar contrato para Nazareno: **paginaciones y serializers principales ya verificados**; pendientes campos de `GuardianRelationshipSerializer`, errores HTTP efectivos y configuración de API base.
- [ ] M8.2-D — Aprobar y versionar el documento canónico de M8 en `docs/`.
- [ ] M8.3 — Integración Web y Mobile, responsable Nazareno; coordinar QA conjunto.
- [ ] M8.4 — Pruebas de integración, revocación con pantallas abiertas, protección de datos, sesiones y smoke autenticado.
- [ ] M8.5 — Despliegue controlado en staging, validación de feature flag y operación.
- [ ] M8.6 — Revisión de seguridad R-04, aceptación conjunta, documentación final, PR/merge y cierre del milestone.

---

## 11. Criterios de cierre y próximos pasos

M8 **no se considera cerrado** hasta contar, como mínimo, con: backend y contratos aprobados; integración funcional Web y Mobile o justificación explícita de alcance aceptado; pruebas de revocación y separación de familias; validación autenticada de staging; revisión de privacidad y riesgo R-04 acorde al uso previsto; documentación canónica actualizada; y trazabilidad de commits/PR/merge.

**Siguiente checkpoint:** revisar este borrador frente al árbol del repositorio, completar la matriz HTTP con Nazareno, crear `docs/m8-supervision.md` en la rama M8, ejecutar `git diff --check`, revisar el diff y registrar un commit documental diferenciado. Mantener separado el contrato de integración. No atribuir a `3a74d86` cambios documentales que todavía no están committeados.
