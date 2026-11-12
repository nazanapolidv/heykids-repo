# M8 — Guion del QA conjunto (Web + Mobile)

| | |
|---|---|
| Fecha | 11/11/2026 |
| Preparó | Nazareno (Web/Mobile) |
| Para | QA conjunto con Nicolás (pendientes de §10 en `m8-contrato-integracion-nazareno.md`) |
| Datos | Solo identidades sintéticas, creadas con `qa/m8/seed_qa_m8.py` |

Cubre lo que quedó abierto para la aceptación de M8: revocación con pantallas
abiertas, sesiones, paginación, segundo plano, ámbito incorrecto y separación
entre familias, `FLAG_SECURE` en un Android físico y la API base efectiva de
los clientes (sección 6). No cubre R-04: esa revisión no es de código.

---

## 1. Preparación

### 1.1. Backend

- Entorno aislado (local o el QA de `/opt/heykids/qa-m8/compose.qa.yml`), con
  `M45_SUPERVISION_API_ENABLED=true` solo ahí. Nunca sobre datos de menores
  reales.
- El caso G (sección 4) necesita además un momento con la flag apagada.

### 1.2. Datos

Desde la raíz del repo:

```bash
python qa/m8/seed_qa_m8.py --api http://<host>:8000/api
```

Crea todo por la API pública (sin SQL ni revocación extraordinaria), con el
prefijo `qam8<tag>`. La contraseña de los adultos, los PIN y los ids quedan en
`qa/m8/out/<tag>.json`, que git ignora. Con `--tag <tag>` se retoma el mismo
juego sin duplicar nada. Sirve también para restaurar: si un tutor quedó
revocado, lo vuelve a invitar.

En el backend local tarda unos minutos, porque respeta el límite de envíos de
mensajes del backend.

### 1.3. Clientes

Ver sección 6 para apuntar el Web y Mobile al backend que corresponda.

---

## 2. Cuentas del juego de datos

| Clave | Rol | Sobre |
|---|---|---|
| `norte.primary` | PRIMARY | N1 y N2 (familia Norte) |
| `norte.sec1` | SECONDARY | N1 y N2 |
| `norte.sec2` | SECONDARY | N1 (tercer tutor: el que se revoca) |
| `sur.primary` | PRIMARY | S1 (familia Sur) |
| `sur.sec` | SECONDARY | S1 |
| `n1`, `n2`, `s1` | Chicos | Ingresan con alias y PIN |

Conversaciones:

| Chat | Tipo | Mensajes | Para qué |
|---|---|---|---|
| N1↔N2 | `CHILD_CHILD`, misma familia | 120 | Paginación (50 + 50 + 20) |
| N1↔S1 | `CHILD_CHILD`, entre familias | 6 | Separación entre familias |
| N1↔`norte.sec1` | `CHILD_ADULT` | 4 | Los otros tutores ven el chat con un tutor |

---

## 3. Cómo leer los casos

"Esperado" es lo que hacen hoy los clientes en `main`. La columna "Local
11/11" indica qué ya se comprobó antes de la sesión (ver sección 5); el resto
se valida juntos.

Mensajes de los clientes que aparecen en los casos (iguales en Web y Mobile):

- Sin acceso o recurso inexistente (404): «No se puede mostrar este contenido:
  ya no tenés acceso o ya no existe.»
- Flag apagada (403 `feature_disabled`): «La supervisión de conversaciones
  todavía no está habilitada.»

---

## 4. Casos

### A. Sesiones

| ID | Pasos | Esperado | Local 11/11 |
|---|---|---|---|
| A1 | Web: ingresar como `norte.primary` y recargar la página. | Sigue con la sesión iniciada (renueva con la cookie y `accounts/me`). | Sí |
| A2 | Mobile: ingresar como tutor, cerrar la app del todo y volver a abrirla. | Abre directo en Supervisión. | Sí (emulador) |
| A3 | Cerrar sesión en Web y en Mobile, y volver a abrir. | Pide ingresar de nuevo. | Sí |
| A4 | Dejar Web y Mobile quietos más de 15 minutos (vence el access) y navegar. | Renueva sin pedir login. En Mobile, el refresh rota. | No |
| A5 | Mobile: ingresar como `n1` e ir a `/tutor`; ingresar como tutor e ir a `/contacts`. | Cada uno vuelve a su área. | Sí |

### B. Alcance y transparencia

| ID | Pasos | Esperado | Local 11/11 |
|---|---|---|---|
| B1 | Como `norte.primary`, `norte.sec1` y `norte.sec2`, abrir Supervisión de N1. | Los tres ven las 3 conversaciones, incluido el chat N1↔`norte.sec1`. | Sí (API y Mobile) |
| B2 | Mirar el encabezado de Supervisión y de un chat. | Aviso permanente de que los tutores con tutela vigente pueden leer todo, solo lectura. | Sí |
| B3 | Abrir un chat. | No hay forma de escribir, editar ni borrar. | Sí |

### C. Paginación y actualización

| ID | Pasos | Esperado | Local 11/11 |
|---|---|---|---|
| C1 | Abrir N1↔N2 y tocar «Cargar mensajes anteriores» hasta que no haya más. | 50, luego 100, luego 120, en orden y sin repetidos. | Sí (API: 50/50/20) |
| C2 | Con el chat abierto, mandar un mensaje como `n2` desde Mobile y tocar «Actualizar». | Aparece el mensaje nuevo, sin recargar lo anterior. No hay polling. | Sí (con otros datos) |

### D. Segundo plano y privacidad

| ID | Pasos | Esperado | Local 11/11 |
|---|---|---|---|
| D1 | Mobile, con un chat abierto: mandar la app a segundo plano y mirar el selector de apps. | Android: vista previa en negro (`FLAG_SECURE`). iOS: tapa con el logo. | Sí (emulador Android 16) |
| D2 | **Android físico:** sacar una captura en Supervisión, en un chat, en Alertas y en Cuenta. | Bloqueada en Supervisión y en el chat; normal en Alertas y Cuenta. | Emulador sí; físico no |
| D3 | Mobile: con un chat abierto, pasar a segundo plano, revocar al tutor (caso E1) y volver. | Al volver revalida: descarta el contenido y el hijo sale de la lista. | Sí (revocación simulada) |
| D4 | Revisar el almacenamiento del navegador y de la app. | Ningún texto de mensajes guardado. | Sí |

### E. Revocación con pantallas abiertas

Receta acordada: un PRIMARY y dos SECONDARY sobre N1. El PRIMARY revoca uno
por la API ordinaria y quedan dos tutores.

| ID | Pasos | Esperado | Local 11/11 |
|---|---|---|---|
| E1 | `norte.sec2` con N1↔N2 abierto en Web y en Mobile. `norte.primary` lo revoca desde Web → Familia. | Revocación 200. Lo que ya estaba en pantalla sigue hasta la próxima consulta (no hay polling, a propósito). Al tocar «Actualizar», volver a primer plano o navegar: se descarta el contenido, aparece el aviso de sin acceso y N1 sale de la lista. | Sí (Web y Mobile; revocación por API) |
| E2 | Con dos tutores sobre N1, `norte.primary` intenta revocar a `norte.sec1` desde Web → Familia. | La API responde 409 y los dos tutores siguen activos. Ver qué mensaje muestra el Web. | API sí; interfaz no |
| E3 | Restaurar: volver a correr el script con el mismo `--tag`. | `norte.sec2` vuelve a ser tutor y vuelve a ver a N1. | Sí |

### F. Ámbito incorrecto y separación entre familias

| ID | Pasos | Esperado | Local 11/11 |
|---|---|---|---|
| F1 | Como `sur.primary`, abrir Supervisión. | Solo S1, y en S1 solo el chat N1↔S1. | Sí (API) |
| F2 | Como `sur.primary`, en el Web, abrir la URL de Supervisión con el id de N1 o con el chat N1↔N2 bajo S1. | Aviso de sin acceso, ningún contenido. La API responde 404. | Sí (API) |
| F3 | Como `norte.sec2`, pedir N2 (no es su tutor). | No aparece en la lista; por URL, aviso de sin acceso (404). | Sí (API) |

### G. Flag apagada

| ID | Pasos | Esperado | Local 11/11 |
|---|---|---|---|
| G1 | Backend con `M45_SUPERVISION_API_ENABLED=false`. Abrir Supervisión en Web y Mobile. | «La supervisión de conversaciones todavía no está habilitada.» Sin datos. | Web sí (rama M8); Mobile solo con tests del 403 |

---

## 5. Verificación previa (local, 11/11/2026)

- Script de datos: corrido dos veces con el mismo tag; la segunda no creó nada
  nuevo.
- API, con la flag activada, sobre ese juego: 13/13 casos correctos. Incluye B1,
  C1, E1 (200 y luego 404 en lista e hilo), E2 (409), E3, F1, F2 y F3.
- E1 en la interfaz: `norte.sec2` con el chat abierto en el Web y en Mobile (en
  navegador); el PRIMARY lo revocó por la API. Al tocar «Actualizar», los dos
  descartaron los 50 mensajes y mostraron el aviso; las listas ya no muestran a
  N1.
- `FLAG_SECURE`: emulador con Android 16 (commit `eebceb7`). Capturas en negro
  en Supervisión, en el chat y en el selector de apps; normales en Alertas,
  Cuenta, login y área del chico.

---

## 6. API base efectiva de los clientes

### 6.1. Cómo se configura

| Cliente | Variable | Valor por defecto | Rutas |
|---|---|---|---|
| Web | `VITE_API_BASE_URL` | `http://localhost:8000/api` | `/v1/...` |
| Mobile | `EXPO_PUBLIC_API_BASE_URL` | `http://localhost:8000/api` | `/v1/...` |

Los dos llaman a `<base>/v1/...`, o sea `/api/v1/...`, igual que el backend. El
Web no usa `VITE_WS_BASE_URL` hoy. En Mobile, la URL del WebSocket se deriva de
la de la API.

### 6.2. Problema encontrado con el Web contra staging

Staging expone el backend solo en la IP de Tailscale, por `http`, puerto 8000.
Si el Web corre en `localhost:5173` y apunta directo a esa IP, para el
navegador son sitios distintos. Las cookies de sesión y de CSRF son
`SameSite=Lax`, así que el navegador no las guarda: **no se puede ni iniciar
sesión**.

Reproducido en local con el Web en `localhost` y la API en `127.0.0.1` (también
sitios distintos): el login responde 403 «CSRF cookie not set». Con el Web y
la API en el mismo host, funciona.

No alcanza con abrir el Web por la IP de Tailscale de la propia máquina: es
otra IP que la del servidor, así que sigue siendo otro sitio.

### 6.3. Solución del lado del Web

Proxy opcional en `npm run dev` (`heykids-web/vite.config.ts`). En un
`.env.local`:

```
VITE_API_BASE_URL=/api
VITE_DEV_API_PROXY=http://<ip-de-staging>:8000
```

El navegador solo habla con `localhost:5173` y Vite reenvía `/api` al backend.
Las cookies quedan en el mismo sitio y no hace falta CORS. Probado en local en
el caso que fallaba: login 200, recarga con renovación 200 y `accounts/me` 200.

**Requisito en staging/QA (a confirmar por Nico):** como el proxy reenvía con
el `Host` del backend, el `Origin` que llega es `http://localhost:5173`. Tiene
que estar en `CSRF_TRUSTED_ORIGINS`. `CORS_ALLOWED_ORIGINS` no hace falta para
el Web con proxy.

### 6.4. Mobile

- App nativa (Expo Go o build): no usa cookies ni CORS; el refresh va en el
  cuerpo. Alcanza con `EXPO_PUBLIC_API_BASE_URL=http://<ip-de-staging>:8000/api`
  y el teléfono conectado a Tailscale. `DJANGO_ALLOWED_HOSTS` tiene que incluir
  esa IP.
- `http`: en el emulador, Expo Go aceptó `http` hacia `localhost`. Hacia la IP
  de staging falta probarlo. Un build propio (no Expo Go) podría necesitar
  habilitar tráfico sin cifrar o usar `https`; no está verificado.
- Mobile en el navegador (`npm run web`, puerto 8081): necesita
  `http://localhost:8081` en `CORS_ALLOWED_ORIGINS` de staging.

### 6.5. Pendiente

- Nico: confirmar en `staging.env` (y en el de QA) `CSRF_TRUSTED_ORIGINS` y, si
  se usa Mobile en navegador, `CORS_ALLOWED_ORIGINS`.
- Juntos: una prueba real contra staging con Tailscale encendido (login,
  recarga y supervisión con la flag apagada → aviso de no habilitada).

---

## 7. Fuera de este guion

- **Alertas:** el script no las genera, porque salen del motor de riesgo. Para
  probarlas sirven las cuentas locales de prueba anteriores, que ya tienen
  alertas.
- **R-04:** revisión de seguridad y privacidad antes de usarlo con menores
  reales.

## 8. Observaciones menores encontradas

- Web, Supervisión: a un tutor que se quedó sin hijos (por ejemplo, un
  SECONDARY revocado) le muestra «Todavía no agregaste ningún hijo. Crear una
  cuenta de hijo». El texto supone que es quien crea las cuentas.
- Web, login: si falla el CSRF, el formulario muestra solo «Forbidden» (el
  backend responde HTML, no el sobre de error de la API).
