# HeyKids! — Contrato M4.5 de adultos autorizados

## Integración Backend ↔ Web/Mobile — 09/11/2026

**Responsables:** Nicolás (backend y seguridad), Nazareno (Web/Mobile).

**Rama:** `feat/m8-supervision`.

**Referencia técnica:** commit `5ecd967`.

**Estado:** implementación y pruebas locales aprobadas.
Pendientes: regresión completa actualizada, integración conjunta y staging.

## 1. Alcance y configuración

Esta API administra relaciones entre menores y adultos autorizados
que no necesariamente son sus tutores.

No reemplaza la tutela PRIMARY/SECONDARY ni concede acceso
a los historiales de supervisión de Messaging.

Prefijo común: `/api/v1/contacts/adult/`.

Todas las rutas requieren JWT, cuenta activa y rol ADULT.

Además, cada operación verifica el alcance particular del actor:
tutor vigente del menor o adulto destinatario de una invitación,
según corresponda.

Feature flag: `M45_ADULT_ADMIN_API_ENABLED`.

Valor predeterminado: `False`.

Cuando está deshabilitada, todas estas rutas responden HTTP 404.

Es independiente de `M45_SUPERVISION_API_ENABLED`.
La supervisión de conversaciones debe permanecer deshabilitada
hasta resolver su revisión de seguridad R-04.

## 2. Operaciones HTTP

### 2.1. Incorporación de adultos autorizados

| Método | Ruta relativa | Operación |
|---|---|---|
| POST | `requests/` | Crear solicitud ADD |
| POST | `requests/{request_id}/guardian-decision/` | Decisión de tutor |
| POST | `requests/{request_id}/invitation-decision/` | Decisión del adulto invitado |

#### Crear solicitud ADD

Campos JSON obligatorios:

- `operation_id`: UUID de la operación.
- `family_id`: UUID de la familia.
- `child_id`: UUID del menor.
- `adult_id`: UUID del adulto invitado.

Primera creación: HTTP 201.

Reintento válido de la misma operación: HTTP 200
con `replayed: true`.

La respuesta contiene:

- `id`: UUID de la solicitud.
- `status`: estado de la solicitud.
- `operation`: `ADD`.
- `replayed`: booleano.

#### Decisión de tutor

Campos JSON obligatorios:

- `operation_id`: UUID nuevo para esta decisión.
- `decision`: `APPROVED` o `REJECTED`.

Respuesta HTTP 200 con `id`, `status`, `operation`
y `replayed`.

La decisión se limita a tutores autorizados del menor.

#### Decisión del invitado

Campos JSON obligatorios:

- `operation_id`: UUID nuevo para esta decisión.
- `decision`: `ACCEPTED` o `REJECTED`.

Respuesta HTTP 200 con `id`, `status`, `operation`
y `replayed`.

Solo el adulto destinatario puede decidir su invitación.

La activación del vínculo ADD requiere las aprobaciones
correspondientes de ambos tutores y la aceptación del invitado.

El orden de recepción de las decisiones no debe interpretarse
como activación anticipada.

### 2.2. Intervenciones sobre relaciones existentes

| Método | Ruta relativa | Operación |
|---|---|---|
| POST | `relationships/{relationship_id}/suspend/` | Suspender |
| POST | `relationships/{relationship_id}/revoke/` | Solicitar revocación |
| POST | `relationships/{relationship_id}/reactivate/` | Solicitar reactivación |
| POST | `requests/{request_id}/intervention-decision/` | Decidir intervención |

Para suspender, revocar o reactivar:

- Cuerpo obligatorio: `operation_id` (UUID).
- Primera ejecución: HTTP 201.
- Reintento idempotente: HTTP 200.

La suspensión devuelve:

- `id`: UUID del episodio de suspensión.
- `relationship_id`: UUID de la relación.
- `status`: `SUSPENDED`.
- `replayed`: booleano.

REVOKE y REACTIVATE devuelven:

- `id`: UUID de la solicitud.
- `status`: estado de la solicitud.
- `operation`: `REVOKE` o `REACTIVATE`.
- `replayed`: booleano.

Para decidir una intervención:

- `operation_id`: UUID nuevo.
- `decision`: `APPROVED` o `REJECTED`.

La decisión responde HTTP 200.

Una solicitud de REVOKE suspende inmediatamente la relación.
La revocación definitiva requiere completar el procedimiento
de aprobación bilateral.

La suspensión impide continuar la comunicación mientras
la decisión final está pendiente.

No confundir esta revocación de contactos adultos con
la revocación extraordinaria de un tutor en Families.

### 2.3. Consultas administrativas

| Método | Ruta relativa | Operación |
|---|---|---|
| GET | `children/{child_id}/requests/` | Solicitudes del menor |
| GET | `children/{child_id}/relationships/` | Relaciones del menor |
| GET | `invitations/` | Invitaciones del adulto |
| GET | `requests/{request_id}/` | Detalle de solicitud |

Los tres listados utilizan paginación por número de página:

- Parámetro: `page`.
- Tamaño configurado: 50.
- Respuesta DRF: `count`, `next`, `previous`, `results`.

No asumir un parámetro configurable `page_size`.

#### Solicitudes del menor

Cada elemento contiene:

`id`, `family_id`, `child_id`, `adult_id`,
`adult_alias`, `relationship_id`, `operation`,
`status`, `adult_decision`, `created_at`, `resolved_at`.

`relationship_id` y `resolved_at` pueden ser null.

Solo pueden consultarlas tutores autorizados del menor
en su familia vigente.

#### Relaciones del menor

Cada elemento contiene:

`id`, `child_id`, `adult_id`, `adult_alias`,
`source_request_id`, `status`, `created_at`, `revoked_at`.

`revoked_at` puede ser null.

#### Invitaciones pendientes

Cada elemento contiene:

`id`, `child_id`, `child_alias`, `status`,
`adult_decision`, `created_at`.

El adulto invitado solo recibe sus propias invitaciones
pendientes y no recibe detalles de los tutores ni de la familia.

#### Detalle de solicitud

Para un tutor autorizado, devuelve el detalle de solicitud
correspondiente a su ámbito familiar.

Para el propio adulto invitado, cuando es una solicitud ADD,
devuelve la representación mínima de invitación.

No asumir que ambos actores reciben el mismo esquema JSON.

## 3. Enumerados

### Solicitud

- `operation`: `ADD`, `REVOKE`, `REACTIVATE`.
- `status`: `PENDING`, `APPROVED`, `REJECTED`, `CANCELLED`.

### Decisiones

- Decisión de tutor: `APPROVED`, `REJECTED`.
- Decisión del invitado: `ACCEPTED`, `REJECTED`.
- Estado interno del invitado: `NOT_REQUIRED`, `PENDING`,
  `ACCEPTED`, `REJECTED`.

### Relación

- `ACTIVE`.
- `SUSPENDED`.
- `REVOKED`.

## 4. Idempotencia y errores

Generar un UUID `operation_id` por acción lógica.

Reutilizar el mismo UUID solamente para reintentar
la misma operación.

No reutilizarlo para una decisión u operación diferente.

Estados HTTP documentados por la implementación y pruebas:

- HTTP 400: parámetros o payload inválido.
- HTTP 401: falta de autenticación válida.
- HTTP 403: rol u operación no permitidos.
- HTTP 404: recurso fuera de alcance, inexistente o API OFF.
- HTTP 409: conflicto de dominio o reutilización incompatible
  de un identificador de operación.

El formato JSON exacto de todos los errores de Contacts
no quedó confirmado mediante la auditoría disponible.
No reutilizar automáticamente el envelope de Messaging.

El frontend debe comprobar el status HTTP y contemplar
los errores de validación sin revelar datos de terceros.

## 5. Reglas para el frontend

- No habilitar acciones administrativas para cuentas CHILD.
- Resolver siempre la familia y el menor pertinentes.
- Utilizar los UUID de solicitud y relación correctos.
- No confundir estado de solicitud con estado de relación.
- Actualizar las consultas después de cada decisión.
- Invalidar datos en memoria ante revocaciones o pérdida
  de autorización.
- No guardar información sensible de menores en logs,
  analytics ni almacenamiento persistente no autorizado.
- No deducir acceso a supervisión a partir de una relación
  de adulto autorizado.
- No exponer esta interfaz en staging mientras la flag
  administrativa permanezca deshabilitada.

## 6. Evidencia de validación

- API administrativa: 24/24 pruebas aprobadas.
- Servicios, autorización, concurrencia e integridad:
  78/78 pruebas aprobadas.
- Integración HTTP real: 4/4 pruebas aprobadas.
- Total de pruebas específicas ejecutadas: 106.
- No se detectaron migraciones pendientes.

Última regresión completa previa: 1.776/1.776.

La nueva regresión con cuatro pruebas adicionales
todavía está pendiente.

El backend persistente conserva ambas flags M4.5 en False.

## 7. Pendientes

1. Verificar el formato definitivo de errores de Contacts.
2. Ejecutar regresión completa actualizada.
3. Integrar Web/Mobile con Nazareno.
4. Validar despliegue conjunto en staging.
5. Auditar revocación extraordinaria de tutores.
6. Mantener supervisión R-04 bloqueada hasta revisión
   de seguridad específica.


---

## Actualización de cierre técnico — 11/11/2026

Esta actualización reemplaza los estados pendientes de
regresión e integración mencionados en el checkpoint original.

- API administrativa M4.5 implementada y documentada.
- Pruebas específicas: 106 aprobadas por grupos.
- Regresión integrada del backend: 1.780/1.780 aprobadas.
- Sin migraciones pendientes.
- Código publicado en `main`, commit `e9fbf20`.
- Backend M8 desplegado y saludable en staging.
- `M45_ADULT_ADMIN_API_ENABLED=False` en staging.
- `M45_SUPERVISION_API_ENABLED=False` en staging.

El despliegue no implica habilitación de la API administrativa.
La integración funcional y el QA conjunto siguen pendientes.

La revocación extraordinaria de tutores es independiente
de este contrato y no se expondrá como endpoint público
durante M8.4.
