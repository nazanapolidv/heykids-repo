# HeyKids! — M8 Contrato de integración Backend ↔ Web/Mobile
## Entrega técnica para Nazareno — borrador verificable (17/10/2026)

| Campo | Valor |
|---|---|
| Responsable backend / seguridad | Nicolás |
| Responsable de interfaces Web / Mobile | Nazareno |
| Estado | Contrato actualizado para integración; pendientes QA conjunto, staging y revisión R-04. |
| Rama de backend | `feat/m8-supervision`, commit técnico de referencia `0d99d56`. Sin merge ni staging M8. |
| Validación local | Backend 1.776/1.776; Messaging 54/54; sin migraciones. |
| API base Django | Prefijo de rutas `/api/v1/` (no confundir con el `VITE_API_BASE_URL` efectivo del cliente). |

> **Importante:** Web ya contiene mocks de niveles de supervisión y alertas, junto con servicios apuntando a rutas antiguas o hipotéticas. **No utilizar esos endpoints** como contrato de backend. El objetivo MVP aprobado es la **lectura completa**, no niveles configurables `FULL/MODERATE/EXCEPTIONS`.

---

## 1. Autenticación y permisos

- Las consultas de supervisión, Families, Contacts y Alerts para tutores requieren sesión adulta autenticada y cuenta activa. El endpoint `/accounts/me/` también admite CHILD con JWT válido y cuenta activa. Web mantiene access token en memoria y refresh mediante cookie HttpOnly; Mobile utiliza mecanismos de token/almacenamiento seguro existentes.
- Las rutas de supervisión de Messaging exigen tutela `PRIMARY` o `SECONDARY` vigente **sobre el menor consultado**. Ser adulto o pertenecer a la familia no basta.
- Las rutas de alertas exigen, además, **`AlertRecipient` vigente y autorización específica de M7**; estar tutelando un menor no da acceso automático a todas sus alertas históricas.
- Los endpoints de Contacts mantienen autorizaciones propias del módulo. No inferir permisos cruzados desde Families.
- No almacenar contenido descifrado de mensajes en `localStorage`, SQLite, SecureStore, cachés persistentes, analytics ni logs.
- Cuando se pierda la sesión o la autorización, descartar inmediatamente las respuestas sensibles guardadas en estado de interfaz. Evitar que requests antiguos repueblen la pantalla de otro usuario/menor.

---

## 2. Selección de familias y menores

### Endpoints existentes

```http
GET /api/v1/families/
GET /api/v1/families/{family_id}/children/
GET /api/v1/families/{family_id}/children/{child_id}/guardians/
```

El listado de menores se restringe en backend a relaciones de tutela `ACTIVE` del adulto autenticado. Campos verificados de menor:

```ts
export type FamilyChild = {
  id: string;          // UUID
  alias: string;
  user_type: 'CHILD';
  birth_date: string;  // YYYY-MM-DD; dato sensible, no mostrar por defecto
};
```

Campos verificados de familia: `id`, `name`, `status`, `created_at`, `updated_at`, `archived_at`.

- `GET /api/v1/families/` → **`Family[]`** (array directo, sin `results`).
- `GET /api/v1/families/{family_id}/children/` → **`FamilyChild[]`** (array directo, sin `results`).
- `GET /api/v1/families/{family_id}/children/{child_id}/guardians/` → **array** de `GuardianRelationshipSerializer` (solo tutor vigente del mismo menor; membresía familiar sola no alcanza). **Los campos exactos de cada tutela siguen pendientes de inspección.**

El hook Web `useSupervisedChildren()` ya consulta Families y tutelas; reutilizarlo tras comprobar sus tipos y tratamiento de revocaciones.

---

## 3. Mensajería supervisada — R-03

**Feature flag:** `M45_SUPERVISION_API_ENABLED=False` por defecto. Adulto activo autenticado con flag OFF: `403/feature_disabled`. Solicitantes no elegibles: `404/resource_not_found`.

### 3.1. Listar conversaciones

```http
GET /api/v1/messaging/supervision/children/{child_id}/conversations/
GET /api/v1/messaging/supervision/children/{child_id}/conversations/?cursor={cursor}
```

Respuesta HTTP 200 (estructura verificada):

```ts
export type SupervisedConversation = {
  id: string;
  conversation_type: 'CHILD_CHILD' | 'CHILD_ADULT';
  counterpart_alias: string;
  created_at: string;         // ISO 8601
  last_message_at: string | null;
};
export type CursorPage<T> = {
  results: T[];
  next_cursor: string | null;
  has_more: boolean;
};
```

Usar `next_cursor` sin interpretarlo ni alterarlo. Para cambios de menor, reiniciar lista y cursor. No asociar un cursor de un menor a otro: hay pruebas de rechazo.

### 3.2. Detalle de conversación

```http
GET /api/v1/messaging/supervision/children/{child_id}/conversations/{conversation_id}/
```

Respuesta: objeto `SupervisedConversation` con los campos anteriores. No se admiten filtros/query arbitrarios.

### 3.3. Mensajes supervisados

```http
GET /api/v1/messaging/supervision/children/{child_id}/conversations/{conversation_id}/messages/
GET /api/v1/messaging/supervision/children/{child_id}/conversations/{conversation_id}/messages/?before={cursor}&limit={n}
GET /api/v1/messaging/supervision/children/{child_id}/conversations/{conversation_id}/messages/?after={cursor}&limit={n}
```

`before` y `after` son **mutuamente excluyentes**. `limit`: entero de **1 a 100**, **50 por defecto**, según `MessageHistoryQuerySerializer` y `modules/messaging/pagination.py`.

```ts
export type SupervisedMessage = {
  id: string;
  conversation_id: string;
  sequence: number;
  sender_id: string;
  body: string;             // TEXTO DESCIFRADO: información sensible
  created_at: string;       // ISO 8601
  cursor: string;
};
// Respuesta: CursorPage<SupervisedMessage>
```

**Solo lectura.** Estas rutas no habilitan enviar, editar ni eliminar mensajes. Mostrar de forma comprensible al usuario que los tutores vigentes pueden ver el historial completo, incluidos chats con el otro tutor.

**Seguridad HTTP verificada:** `Cache-Control: no-store, no-cache, max-age=0`, `Pragma: no-cache`, `MessagingRateThrottle` con ámbito `read`.

---

## 4. Contactos supervisados — reutilización M3

```http
GET /api/v1/contacts/children/{child_id}/requests/
GET /api/v1/contacts/children/{child_id}/relationships/
GET /api/v1/contacts/children/{child_id}/blocks/
```

Cada ruta usa `GuardianChildSupervisionBaseView` (`IsAuthenticated`, `IsActiveAccount`, `IsAdult`), que comprueba tutela sobre el menor solicitado. Se ordenan por `-created_at`, `-pk` y se paginan con `ContactRequestPagination` (`PageNumberPagination` de DRF).

- Query opcional: `?page=1`, `?page=2`, etc. **20 resultados por página**, sin `page_size` configurable.
- Respuesta DRF estándar: `count`, `next`, `previous`, `results`.

```ts
export type ContactPage<T> = {
  count: number;
  next: string | null;     // URL de página siguiente, no cursor de Messaging
  previous: string | null;
  results: T[];
};
export type SupervisedContactRequest = {
  id: string;
  other_alias: string;
  direction: 'SENT' | 'RECEIVED';
  status: string;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
};
export type SupervisedContactRelationship = {
  id: string;
  other_alias: string;
  status: string;
  created_at: string;
  updated_at: string;
  revoked_at: string | null;
};
export type SupervisedContactBlock = {
  id: string;
  relationship_id: string | null; // Confirmar nulabilidad del campo origen
  blocked_alias: string;
  reason: string;
  status: string;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
};
```

Los campos se tomaron de los tres `GuardianContact*OutputSerializer`; los valores permitidos de cada `status` quedan pendientes de tipado exhaustivo. Contactos no expone por esta vía motivos de bloqueos iniciados por otra familia. Los códigos HTTP exactos tras revocaciones aún requieren smoke autenticado.

---

## 5. Alertas del menor — M7 + M8.2-A

### 5.1. Listado (filtrado opcional)

```http
GET /api/v1/alerts/?subject_child_id={child_id}&limit=20&offset=0
```

- `subject_child_id`: UUID opcional. Sin filtro devuelve todas las alertas que este tutor **puede consultar actualmente**.
- `limit`: entero 1–50, por defecto 20.
- `offset`: entero 0–10000, por defecto 0.
- UUID malformado: HTTP **400** probado.
- UUID válido pero sin alertas autorizadas: HTTP **200**, `{ "results": [], "next_offset": null }` probado.
- Revocaciones se reflejan en el listado; paginación sobre alertas autorizadas.

```ts
export type AlertSummary = {
  alert_id: string;
  subject_child_id: string;
  event_at: string;
  granted_at: string;
  read_at: string | null;
};
export type AlertPage = {
  results: AlertSummary[];
  next_offset: number | null;
};
```

El resumen **no incluye body del mensaje, evidencias ni etiqueta de riesgo**. No presentar en pantalla detalles que el backend no proporciona.

### 5.2. Detalle y lectura

```http
GET  /api/v1/alerts/{alert_id}/
POST /api/v1/alerts/{alert_id}/read/
Content-Type: application/json

{}
```

Ambas devuelven `AlertSummary` autorizado; marcar lectura es idempotente. Una alerta inaccesible devuelve `404` en detalle/lectura. `read_at` indica lectura registrada, no prueba de entrega push/WebSocket.

**No existen en este contrato** `PATCH /alerts/{id}` con `status=SEEN` o `RESOLVED`, ni `GET /alerts?childId=...`. El servicio Web observado el 17/10/2026 contiene esas rutas hipotéticas y debe reemplazarse.

**Seguridad HTTP:** respuestas `no-store` y `Pragma: no-cache`, permisos de adulto autenticado activo y grant específico.

---

## 6. Cambios esperados en Web

| Componente observado | Trabajo de integración |
|---|---|
| `features/supervision/SupervisionPage.tsx` | Reemplazar mocks de `FULL/MODERATE/EXCEPTIONS` por la experiencia de lectura R-03; conservar navegación del dashboard. |
| `features/supervision/api/supervisionService.ts` | Sustituir `/supervision/{childId}` y PATCH de niveles por GET reales de Messaging (lista/detalle/mensajes). |
| `features/alerts/AlertsPage.tsx` | Sustituir mocks por lista REST autorizada; mostrar lectura real. |
| `features/alerts/api/alertsService.ts` | Implementar `subject_child_id` (snake_case) y `POST /read/`, sin `resolve` inexistente. |
| `features/contacts/hooks/useSupervisedChildren.ts` | Reutilizar selección de menores y depurar datos al cambiar de sesión/tutela. |
| `shared/api/apiClient.ts` | Conservar cliente y JWT; revisar `VITE_API_BASE_URL` **real** y `fetch` con credenciales. |
| `shared/api/readCache.ts` | No cachear texto supervisado descifrado; analizar invalidación de solicitudes en vuelo y sesión cambiada. |

La navegación Web existente ya incluye `/dashboard/supervision`, `/dashboard/alerts`, `/dashboard/contacts`, `/dashboard/chat`. Reutilizarla sin crear un dashboard paralelo.

**Advertencia de configuración:** `VITE_API_BASE_URL` en `heykids-web/.env.example` y el valor de respaldo de `apiClient.ts` son `http://localhost:8000/api`, mientras que los endpoints documentados aquí comienzan en `/api/v1/`. Nazareno debe comprobar si cada servicio añade `/v1` antes de definir la URL efectiva; evitar prefijos duplicados o ausentes.

---

## 7. Cambios esperados en Mobile

- El proyecto utiliza Expo 54, Expo Router y sesión/cliente HTTP con token en almacenamiento seguro.
- La estructura de rutas auditada incluye `(auth)` y `(child)`; **no se verificó** flujo parental completo.
- Incorporar navegación adulta autenticada y el panel de lectura sin mezclarlo con las rutas infantiles.
- Compartir **contratos y tipos**, no necesariamente componentes ni mecanismos de almacenamiento de tokens Web.
- Revalidar al reactivar la app, cambiar de menor y recuperar conectividad. Proteger previews y exposición del contenido en segundo plano según las capacidades de plataforma.

---

## 8. Errores, revocación y caché — criterios de integración

| Situación | Reacción requerida del cliente |
|---|---|
| Sin sesión válida | Ir al flujo de autenticación y limpiar estado sensible. |
| Tutela revocada / menor inaccesible | Retirar inmediatamente contenido supervisado visible; limpiar cursores y consultas previas. |
| Feature flag apagada | No mostrar un panel aparentemente funcional con datos mock; estado «funcionalidad no disponible». |
| Paginación / cursor inválido | No reutilizar cursores; permitir recarga de una lista autorizada. |
| Cambio de menor | Cancelar/ignorar resultados tardíos del menor anterior y reiniciar estado/paginación. |
| Error 5xx / caída de red | Mostrar fallo honesto sin sustituirlo por datos falsos o de otra sesión. |

**Códigos HTTP de Messaging confirmados:** ver la adenda M8.4 al final del documento. La tabla no incluye todos los errores de Families, Contacts o Alerts.

Tener presente que `Cache-Control: no-store` protege el transporte HTTP pero **no elimina** automáticamente estados React, historial de navegación, capturas de pantalla ni promesas asíncronas pendientes.

---

## 9. Pruebas, estados y dependencias de entrega

| Estado | Evidencia |
|---|---|
| Backend filtro M8 | Commit local `3a74d86`, ocho pruebas nuevas aprobadas. |
| Alerts completo | 179/179 OK. |
| Backend completo | 1.764/1.764 OK. |
| Supervisión Messaging | 19/19 OK con feature habilitada por tests aislados. |
| Endpoint supervisado en staging | **No verificado/habilitado.** |
| Web y Mobile usando contratos M8 | **Pendiente de desarrollo/pruebas** por Nazareno. |
| Autenticación y revocación end-to-end | **Pendiente**, con usuarios sintéticos y entorno controlado. |

**Condición de seguridad:** existe el riesgo R-04 de exposición de contenido sensible ante tutores implicados en abuso/violencia. El MVP académico no debe presentarse como seguro para menores reales sin revisión especializada, consentimiento/transparencia adecuada y protocolos de protección.

## 10. Estado de integración y pendientes — 11/11/2026

**Entrega técnica integrada; aceptación funcional pendiente.**

- [x] Verificar contratos de Families, Contacts, Messaging y Alerts.
- [x] Confirmar los códigos HTTP de supervisión para autenticación,
  flag deshabilitada, recursos fuera de alcance y métodos no permitidos.
- [x] Implementar `/api/v1/accounts/me/` para restauración de sesión.
- [x] Publicar Backend M8 junto con Web y Mobile en `main`.
- [x] Ejecutar pruebas automatizadas de los tres componentes.
- [x] Desplegar el backend M8 en staging con ambas flags deshabilitadas.
- [x] Documentar la API M4.5 de administración de adultos autorizados.
- [ ] Completar los campos pendientes de GuardianRelationshipSerializer
  y la matriz detallada de traducción de errores de Messaging.
- [ ] Confirmar la API base efectiva de Web y Mobile contra staging.
- [ ] Ejecutar QA funcional conjunto con identidades sintéticas:
  revocación, sesiones, paginación, segundo plano y ámbito incorrecto.
- [ ] Validar en dispositivo Android la protección de pantallas sensibles
  mediante FLAG_SECURE, cuando Nazareno complete su implementación.
- [ ] Revisar la política de privacidad y el riesgo R-04 antes
  de habilitar supervisión sobre información de menores reales.

Las pruebas automatizadas no sustituyen el QA funcional conjunto.

---

## Adenda de contrato M8.4 — 09/11/2026

### Restauración de sesión Web

Endpoint: `GET /api/v1/accounts/me/`

Autenticación: `Authorization: Bearer <access_token>`

Respuesta HTTP 200: objeto JSON con `id`, `alias` y `user_type` (`ADULT` o `CHILD`).

Sin token válido o con cuenta inactiva: HTTP 401.

El refresh Web continúa devolviendo únicamente `access`. Después del refresh, Web debe consultar `/accounts/me/` para reconstruir la identidad.

La respuesta incorpora `Cache-Control: no-store`.

### Tipos de conversación

El campo `conversation_type` admite:

- `CHILD_CHILD`
- `CHILD_ADULT`

`CHILD_GUARDIAN` y `CHILD_AUTHORIZED_ADULT` son modalidades funcionales, no valores serializados.

No inferir el rol del interlocutor a partir de `CHILD_ADULT`.

### Errores HTTP confirmados

| Situación | HTTP | error.code |
|---|---|---|
| Supervisión ON, sin JWT | 401 | authentication_failed |
| Supervisión OFF, adulto autenticado activo | 403 | feature_disabled |
| Supervisión OFF, solicitante no elegible | 404 | resource_not_found |
| Supervisión ON, recurso fuera de alcance | 404 | resource_not_found |
| Método HTTP no permitido | 405 | method_not_allowed |

Los errores de Messaging mantienen el formato de objeto `error` con `code` y `detail`.

Estos ajustes corresponden a los commits locales `e130736` y `0d99d56`.

Regresión backend: **1.776/1.776 aprobadas**.

Todavía no están desplegados en staging.

---

## Contrato complementario M4.5 — adultos autorizados

Las operaciones administrativas de contactos adultos están documentadas en [Contrato M4.5 para Nazareno](m8-contrato-adultos-autorizados-nazareno.md).
Este contrato es independiente de la API de supervisión de conversaciones.


---

## Actualización de cierre técnico — 11/11/2026

La adenda del 09/11/2026 constituye una referencia histórica.
El estado vigente es el siguiente:

- Backend M8 integrado en `main`: `e9fbf20`.
- Rama de integración local: `integration/m8-web-mobile`.
- Backend desplegado en staging con imagen `m8-e9fbf20`.
- Endpoint `/api/v1/accounts/me/` registrado en staging;
  sin JWT responde HTTP 401.
- Healthcheck de staging aprobado: Django, PostgreSQL y Redis.
- Timers de Alerts M7 activos después del despliegue.
- `M45_SUPERVISION_API_ENABLED=False`.
- `M45_ADULT_ADMIN_API_ENABLED=False`.
- Backend: 1.780/1.780 pruebas aprobadas.
- Web: 366/366 pruebas aprobadas; build correcto.
- Mobile: 194/194 pruebas aprobadas; lint correcto.
- Web lint: cero errores y dos advertencias conocidas.
- Sin migraciones pendientes.

Las 2.340 pruebas corresponden a suites automatizadas separadas,
ejecutadas sobre la integración local, no a un QA end-to-end
en staging.

La revocación ordinaria de un SECONDARY puede probarse utilizando
un PRIMARY y dos SECONDARY activos sobre el mismo menor.
El PRIMARY revoca a uno de los SECONDARY y permanecen dos
tutores activos. No requiere SQL manual ni exponer el servicio
de revocación extraordinaria.

El QA funcional conjunto, FLAG_SECURE en Android y R-04
siguen pendientes. No declarar este contrato definitivamente
aceptado hasta completar esas validaciones.

## M8.8 — Contexto navegable de alertas

El resumen REST autorizado de M7 incorpora `conversation_id`.

Endpoints afectados:

- `GET /api/v1/alerts/`
- `GET /api/v1/alerts/{alert_id}/`
- `POST /api/v1/alerts/{alert_id}/read/`

Campos del resumen:

- `alert_id`
- `subject_child_id`
- `conversation_id`
- `event_at`
- `granted_at`
- `read_at`

### Reglas de integración

1. `conversation_id` identifica la conversación asociada
   a la decisión de moderación que originó la alerta.
2. Web y Mobile pueden ofrecer "Ver conversación"
   utilizando ese identificador.
3. La navegación debe consultar nuevamente la autorización
   de supervisión M8; el UUID no concede acceso.
4. Una alerta puede originarse en un intento de envío
   bloqueado. En ese caso, la conversación existe,
   pero el mensaje bloqueado no es visible en su historial.
5. Una revocación de tutela debe impedir nuevas consultas,
   incluso con una sesión JWT emitida previamente.
6. No se incluyen texto, evidencia, categorías sensibles
   ni identificadores de mensajes en el resumen.
7. No se incorpora `priority`: las alertas actuales
   ya se materializan a partir de señales prioritarias
   M5 o escalaciones M6.
8. Se mantiene pendiente la revisión de privacidad R-04.

### Compatibilidad

Cambio aditivo de respuesta REST. No requiere migraciones
ni altera la generación, selección de destinatarios o
entrega de alertas.

Validación local: pruebas HTTP y regresión de Alerts
satisfactorias (182/182).
