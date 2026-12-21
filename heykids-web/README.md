# HeyKids! — Web (Centro de Control Parental + chats del chico)

Cliente Web de HeyKids!. Su parte principal es el **Centro de Control Parental**
del tutor. El chico también puede entrar (pestaña "Soy chico" del login, con su
alias y su PIN) para **chatear con los amigos y tutores que ya tiene** y cambiar
su PIN. Sumar amigos (código QR y solicitudes) sigue siendo solo de la app Mobile
(React Native / Expo).

## Alcance funcional

1. **Landing page pública** — explica el producto y la visión de seguridad. La
   sección "Descargar" ofrece el APK de Android con una contraseña de descarga: al
   tocar el botón se pide la contraseña y el nginx del servidor decide si entrega el
   archivo (recibe solo el SHA-256 de la contraseña; ver `features/landing/apkDownload.ts`).
2. **Registro y login de Tutor Principal y Tutores Secundarios**, y login del chico
   (alias + PIN de 6 números) en la pestaña "Soy chico" (`/login?cuenta=chico`).
3. **Dashboard de supervisión parental**:
   - Resumen: hijos, contactos activos, solicitudes por aprobar y alertas sin leer.
   - Supervisión de solo lectura: el tutor lee las conversaciones de cada hijo (R-03, detrás de flag en el backend).
   - Bandeja de alertas (M7): qué hijo, cuándo y si ya se leyó; sin contenido, motivo ni nivel de riesgo.
   - Adultos autorizados (RF-04, M4.5): un tutor autoriza a un adulto a chatear con UN hijo. Hacen falta la aceptación del adulto y la aprobación del tutor principal y de otro secundario; cualquier tutor puede suspender al instante, y revocar o reactivar también pide las dos aprobaciones. Detrás de `M45_ADULT_ADMIN_API_ENABLED` (apagado por defecto en el backend). El adulto se identifica por su "código" (su id de cuenta) porque el backend todavía no busca adultos por alias.
   - Chat con los hijos (RF-06): bandeja y conversación. La conversación la crea
     siempre el hijo; el tutor la lee y responde, con un aviso "Nuevo" por
     navegador (el backend no tiene contador de no leídos).
4. **Gestión administrativa**:
   - Familia (RF-02, RF-03): crear la cuenta de cada hijo, invitar tutores
     secundarios, transferir la tutela principal, y archivar o salir de una familia.
   - Contactos (RF-05, RF-09): aprobar o rechazar las solicitudes entre hijos,
     ver y revocar los contactos de cada hijo, y resolver bloqueos.

5. **Área del chico** (`/chico`):
   - Chats: sus tutores y sus amigos (contactos vigentes y chats ya existentes). Si
     todavía no hay conversación, se crea al abrirla. Si la comunicación está cortada,
     el chat se puede leer pero no escribir.
   - Si Moderation bloquea un mensaje, se muestra el motivo y, en chats con otros
     chicos, la sugerencia de escribirle a un tutor (sin afirmar que se avisó a nadie).
   - Aviso de supervisión: se muestra la primera vez en Chats y queda fijo en Perfil.
   - Perfil: su alias y el cambio de PIN.

Queda fuera de Web: sumar amigos (QR y solicitudes de contacto), que es de Mobile.

## Stack

- React 19 + TypeScript
- Vite
- SASS (design tokens en `src/styles/_variables.scss`, basados en el Brandbook)
- React Router
- oxlint + Prettier
- Vitest + Testing Library (pruebas)

## Estructura

Feature-Driven Architecture: el código se organiza por dominio/feature (no por
capa técnica), reflejando los módulos del backend (Modular Monolith:
`accounts`, `families`, `supervision`, `alerts`, ...). Cada feature
es dueña de sus propios componentes, tipos y llamadas a la API.

```
src/
├── app/                    # composición raíz: App, AppRouter, ProtectedRoute, GuestRoute, DashboardShell, ChildShell, sessionHome
├── shared/                  # genuinamente cross-feature (2+ features lo usan)
│   ├── components/            # AppLayout, LoadingState, ErrorNotice, MessageBubble, MessageComposer, ...
│   ├── api/                    # apiClient, sessionRefresh, tokenStore, readCache, describeError
│   ├── families/                # lectura de familias/hijos/tutores que comparten varias features
│   └── format/ types/         # format/childPin: largo y saneo del PIN del chico
├── features/
│   ├── landing/              # landing pública (Nav, Hero, Pricing, FAQ, ...)
│   ├── auth/                  # login de tutor y de chico, registro y sesión (AuthContext, forms)
│   ├── dashboard/              # shell del panel (DashboardLayout, Resumen)
│   ├── supervision/             # lectura de conversaciones de los hijos (R-03)
│   ├── alerts/                   # bandeja de alertas (M7)
│   ├── authorizedAdults/          # adultos autorizados por hijo (RF-04, M4.5)
│   ├── contacts/                  # aprobaciones, contactos y bloqueos (M3)
│   ├── messaging/                  # bandeja y chat con los hijos (M4)
│   ├── family/                    # hijos, tutores, invitaciones, transferir/archivar/salir
│   └── childArea/                  # área del chico: chats con amigos y tutores, perfil y PIN
├── styles/                  # design tokens y estilos globales
├── test/                    # utilidades solo para pruebas (fetch simulado)
└── main.tsx
```

Cada feature sigue esta forma (solo lo que necesita):
`components/` (UI propia) · `api/<name>Service.ts` (llamadas a la API) ·
`context/` (si maneja estado propio) · `types.ts` (tipos del dominio) ·
`<Nombre>Page.tsx` en la raíz de la feature (el punto de entrada que usa
`AppRouter`).

Un tipo se promueve a `shared/` recién cuando lo necesita una segunda
feature (p. ej. `Wordmark`/`HeyKidsLogo`: nacieron en `landing`, se
movieron a `shared` cuando `auth` también los necesitó). Evitar promover
código a `shared/` "por las dudas".

### Carpeta por componente

Cada componente vive en su propia carpeta con un barrel `index.ts`:

```
components/
├── Hero/
│   ├── Hero.tsx
│   ├── Hero.module.scss
│   └── index.ts        // export * from './Hero';
└── FAQ/
    ├── FAQ.tsx
    ├── FAQ.module.scss
    └── index.ts
```

Esto permite importar `from '.../components/Hero'` sin conocer si por dentro
son uno o varios archivos. Excepción: un `.module.scss` que un componente
reutiliza de otro (ej. `PasswordField` reusa las clases de `FormField`) no
duplica estilos — importa el `.module.scss` del otro componente directamente.
Un stylesheet compartido por 2+ componentes de la misma feature que no es en
sí mismo un componente (ej. `AuthForm.module.scss`, usado por `LoginForm` y
`RegisterForm`) queda plano en `components/`, no dentro de una carpeta.

## Rutas

| Ruta                     | Acceso   | Descripción                              |
|---------------------------|----------|-------------------------------------------|
| `/`                        | Público  | Landing page                              |
| `/login`                   | Público  | Login ("Soy tutor" / "Soy chico")         |
| `/register`                | Público  | Registro de Tutor Principal               |
| `/dashboard`                | Tutor    | Resumen general                           |
| `/dashboard/supervision`   | Tutor    | Conversaciones de los hijos (solo lectura)|
| `/dashboard/alerts`         | Tutor    | Bandeja de alertas                        |
| `/dashboard/contacts`       | Tutor    | Aprobaciones, contactos y bloqueos        |
| `/dashboard/adults`         | Tutor    | Adultos autorizados (y sus invitaciones)  |
| `/dashboard/chat`           | Tutor    | Bandeja de chats con los hijos            |
| `/dashboard/family`         | Tutor    | Gestión de hijos y tutores secundarios    |
| `/chico`                    | Chico    | Sus chats: tutores y amigos               |
| `/chico/chat/:canal/:id`    | Chico    | Un chat (`canal`: `amigo` o `tutor`)      |
| `/chico/perfil`             | Chico    | Alias, aviso de supervisión y cambio de PIN |

Cada sesión solo entra a su área: un chico que abre `/dashboard` va a `/chico` y un
tutor que abre `/chico` va a `/dashboard`. Sin sesión, `/chico` manda a
`/login?cuenta=chico`.

## Empezar

```bash
cp .env.example .env
npm install
npm run dev
```

Necesita el backend corriendo. Variables (`.env`, no se versiona):

| Variable | Para qué |
|---|---|
| `VITE_API_BASE_URL` | URL de la API, incluyendo `/api` (por defecto `http://localhost:8000/api`) |
| `VITE_WS_BASE_URL` | Reservada: hoy el Web usa REST con polling, no WebSocket |
| `VITE_ANDROID_APK_URL` | Link del APK para "Descargar" (en producción `/descargas/heykids.apk`, en el mismo sitio y protegido por nginx con la contraseña de descarga). Sin definir, se ve "Próximamente" |

Otros comandos:

```bash
npm test          # pruebas (Vitest)
npm run lint      # oxlint
npm run build     # tipos + build de producción
```

## Sesión

El Access Token vive **solo en memoria** (`shared/api/tokenStore`); el Refresh Token
viaja en una cookie HttpOnly que el código no puede leer.

- **Al abrir o recargar la página** se renueva la sesión con esa cookie y se pregunta
  quién es con `GET /v1/accounts/me/` (el refresh devuelve solo el access). Mientras
  tanto, las rutas protegidas esperan en vez de mandar al login.
- **Ante un 401** (el access dura 15 minutos) se renueva una sola vez y se repite el
  pedido. El refresh rota: reusarlo quemaría la sesión, por eso todas las renovaciones
  comparten una sola en curso (`shared/api/sessionRefresh`).
- Un fallo transitorio (sin red, 5xx, 429) **no** cierra la sesión; un rechazo del
  servidor sí.

## Convenciones

- Componentes con CSS Modules (`Componente.module.scss`) salvo estilos globales.
- Tipos de dominio reflejan el Modelo de Datos definido en el documento de
  arquitectura — si cambia el modelo backend, actualizar el `types.ts` de la
  feature correspondiente (o `shared/types/user.ts` para Accounts & Families)
  en el mismo PR.
- Todo acceso a la API pasa por `shared/api/apiClient.ts`.
- `ProtectedRoute` (en `app/`) recibe el tipo de cuenta de la ruta (`ADULT` o
  `CHILD`); con otro tipo de sesión redirige al inicio que le corresponde
  (`app/sessionHome`). Otros tipos de cuenta no tienen sesión en Web.
- En el chat, reintentar el mismo texto reusa el mismo `client_message_id`: un id
  nuevo por toque haría que el backend lo cuente como reincidencia tras un bloqueo.
- Las lecturas de contactos pasan por `shared/api/readCache` (30 s) por el límite de
  60 por minuto del backend; **toda escritura debe vaciarla**.
- Cargas y errores con `LoadingState`, `ErrorNotice` y `describeError`, no a mano.
- El contenido descifrado de Supervisión nunca se cachea ni se guarda en el navegador.
- No importar entre features directamente (ej. `alerts` no debería importar
  de `family`). Si dos features necesitan compartir algo, ese algo va a
  `shared/`.

## Estado

**Conectado a la API real:** sesión (login de tutor y de chico, registro, restaurar al
recargar, renovar), Familia, Contactos, Chat con los hijos, Alertas, Supervisión\*,
Adultos autorizados\*, el Resumen (hijos, contactos, solicitudes y alertas sin leer) y
el área del chico (chats con amigos y tutores, cambio de PIN).

\* Detrás de un flag del backend, apagado por defecto (`M45_SUPERVISION_API_ENABLED`,
`M45_ADULT_ADMIN_API_ENABLED`). Apagado, Adultos autorizados muestra un aviso genérico
(el backend responde 404). Supervisión muestra "todavía no está habilitada" con el
backend de `feat/m8-supervision` (responde `403 feature_disabled`); con el de `main`
responde 404 y se ve como falta de acceso.

**Limitaciones conocidas**

- Las alertas no traen gravedad, motivo ni texto (así lo define el contrato M7 por
  privacidad): la bandeja solo dice qué hijo, cuándo y si se leyó.
- Con dos tutores no hay forma ordinaria de que uno salga o sea quitado (el backend
  responde 409 y sugiere un procedimiento extraordinario que no tiene API pública).
- El aviso "Nuevo" del chat es por navegador.
- El chico ve sus chats por polling (cada 5 s), igual que el tutor; sin WebSocket.

**Pruebas:** `npm test` cubre la lógica (cliente HTTP, sesión, caché, servicios, estado
de alertas, supervisión, familia, área del chico). No cubre las pantallas puramente
visuales.
