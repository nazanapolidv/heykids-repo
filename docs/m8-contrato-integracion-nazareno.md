# HeyKids! — M8 Contrato de integración Backend ↔ Web/Mobile
## Entrega técnica para Nazareno — borrador verificable (17/10/2026)

| Campo | Valor |
|---|---|
| Responsable backend / seguridad | Nicolás |
| Responsable de interfaces Web / Mobile | Nazareno |
| Estado | **BORRADOR para integración**, paginaciones y serializers principales de Families/Contacts verificados; pendientes campos de tutelas, errores HTTP efectivos y configuración de API base. |
| Rama de backend | `feat/m8-supervision`, commit local `3a74d86` (sin push/despliegue verificados). |
| Validación local | 1.764/1.764 pruebas backend, 179/179 Alerts, 19/19 supervisión dirigida. |
| API base Django | Prefijo de rutas `/api/v1/` (no confundir con el `VITE_API_BASE_URL` efectivo del cliente). |

> **Importante:** Web ya contiene mocks de niveles de supervisión y alertas, junto con servicios apuntando a rutas antiguas o hipotéticas. **No utilizar esos endpoints** como contrato de backend. El objetivo MVP aprobado es la **lectura completa**, no niveles configurables `FULL/MODERATE/EXCEPTIONS`.

---

## 1. Autenticación y permisos

- Todas las consultas descritas requieren sesión adulta autenticada y cuenta activa. Web mantiene access token en memoria y refresh mediante cookie HttpOnly; Mobile utiliza mecanismos de token/almacenamiento seguro existentes.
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

**Feature flag:** `M45_SUPERVISION_API_ENABLED` vale `False` por defecto. Cuando está deshabilitada, la API devuelve **404** incluso antes de autenticar. No asumir que está activa en staging.

### 3.1. Listar conversaciones

```http
GET /api/v1/messaging/supervision/children/{child_id}/conversations/
GET /api/v1/messaging/supervision/children/{child_id}/conversations/?cursor={cursor}
```

Respuesta HTTP 200 (estructura verificada):

```ts
export type SupervisedConversation = {
  id: string;
  conversation_type: string;  // valores de dominio: CHILD_CHILD, CHILD_GUARDIAN, CHILD_AUTHORIZED_ADULT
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

**Códigos exactos de error por tipo de fallo** (401/403/404/400 y envelope DRF/Messaging) **pendientes de inspección puntual y smoke HTTP autenticado**. No asignar códigos específicos sin revisar `translate_messaging_error`, los permisos y el comportamiento concreto. Los endpoints de Mensajería generan mensajes de error con `error` en algunos casos; `apiClient` ya admite `data.detail` o `data.error.detail`.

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

## 10. Pendientes antes de declarar este contrato «definitivo»

- [x] Verificar arrays de Families, serializers y paginación de Contacts (20 por página), y límites de Messaging (50 por defecto, máximo 100). **Pendiente separado:** campos exactos de `GuardianRelationshipSerializer`.
- [ ] Inspeccionar `translate_messaging_error` y respuestas efectivas de permisos/validación; documentar tabla de estados definitiva.
- [ ] Verificar configuración efectiva de API base y exposición de `/api/v1` en Web/Mobile.
- [ ] Coordinar ventana de activación de flag y pruebas con datos sintéticos antes de staging.
- [ ] Revisar y aprobar con Nazareno UX para revocación, caché, suspensión de red, protección de contenido descifrado y navegación parental Mobile.
- [ ] Hacer commit de los documentos tras revisión y contrastar este contrato con el repositorio correspondiente.
