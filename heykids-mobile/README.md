# HeyKids! — Mobile (app del chico)

Cliente móvil de HeyKids! para el **hijo/a** (cuenta `CHILD`). Es la contraparte
del Web: el Centro de Control Parental (tutores) vive en `heykids-web`. Acá el
chico inicia sesión con su alias y su PIN, habla con sus contactos y con sus
tutores, y gestiona quiénes lo pueden encontrar.

Está hecha con React Native + [Expo](https://expo.dev) (SDK ~54) y `expo-router`
(rutas por archivos). Habla con el backend de `heykids-backend` (Django, ver
`../docs/`).

## Qué hace

1. **Login infantil** con alias + PIN (`POST /v1/accounts/children/login/mobile/`).
   No hay registro: la cuenta del hijo la crea su tutor desde el Web.
2. **Chats** (pestaña principal):
   - Lista de conversaciones con otros chicos (M4) y chat de texto por REST más
     WebSocket para recibir mensajes al instante.
   - **Mis tutores**: chat con los adultos vinculados (`GET /messaging/adult-counterparts/`,
     M4.5). Si todavía no hay conversación, se crea al tocar al tutor.
3. **Contactos** (M3): buscar a otro chico por alias o por QR, mandar solicitudes,
   ver los contactos activos y bloquear. Cada chico puede mostrar su propio QR y
   escanear el de otro (`expo-camera`).
4. **Perfil**: su alias, apariencia (claro / oscuro) y cerrar sesión.

### Lo que no hace (y por qué)

- **Aprobar solicitudes, desbloquear, revocar contactos y todo lo administrativo**
  es del tutor y vive en el Web. Son endpoints solo para adultos.
- **No hay login de tutor en esta app.** El alcance del producto es Mobile = hijo,
  Web = tutor; ningún requisito pide el tutor en Mobile.
- **Dispositivos** (RF-10): el backend todavía no tiene ese módulo. La app genera
  un identificador de dispositivo (`useDeviceId`) pero no lo envía.

## Sesión

El Access Token vive **solo en memoria** (`shared/api/tokenStore`); lo único que se
guarda en el dispositivo es el Refresh Token, en el almacenamiento seguro
(`expo-secure-store`).

- **Al abrir la app** se renueva la sesión con ese refresh, así que el chico no
  vuelve a poner el PIN. Si el servidor la rechaza, vuelve al login.
- **El refresh rota**: el anterior queda inválido y reusarlo quema la sesión. Por
  eso nunca hay dos renovaciones a la vez (`shared/api/sessionRefresh`).
- **Ante un 401** (el access dura 15 minutos) se renueva una sola vez y se repite
  el pedido, sin que el chico lo note. Si solo falló la red, la sesión se conserva.
- **Identidad**: después de renovar, se confirma con `GET /v1/accounts/me/`. Si ese
  endpoint todavía no está disponible en el backend (404, error, sin red), se usa
  el usuario guardado en el dispositivo.

## Estructura

Feature-Driven Architecture, igual que el Web: el código se organiza por dominio,
reflejando los módulos del backend.

```
src/
├── app/                      # rutas (expo-router)
│   ├── (auth)/login.tsx          # login con alias + PIN
│   └── (child)/                  # pestañas, solo con sesión de hijo
│       ├── index.tsx                # Chats
│       ├── contacts.tsx             # Contactos
│       └── profile.tsx              # Perfil
├── features/                 # cada una con api/ components/ hooks/ (y context/ si hace falta)
│   ├── auth/                     # sesión, login, identificador de dispositivo
│   ├── contacts/                 # búsqueda, solicitudes, bloqueo, QR
│   └── messaging/                # conversaciones, chat, tutores, tiempo real
└── shared/                   # lo que usan 2+ features
    ├── api/                      # apiClient, sessionRefresh, tokenStore, config
    ├── components/ constants/ hooks/ theme/
    ├── storage/                  # almacenamiento seguro
    └── testing/                  # utilidades solo para pruebas
```

Todo acceso a la API pasa por `shared/api/apiClient.ts`. Las features no se importan
entre sí: lo que comparten sube a `shared/`.

## Configuración

Copiá `.env.example` a `.env` en esta carpeta (el `.env` no se versiona). Las
variables `EXPO_PUBLIC_*` las lee la app:

| Variable | Para qué | Por defecto |
|---|---|---|
| `EXPO_PUBLIC_API_BASE_URL` | URL de la API, **incluyendo `/api`** | `http://localhost:8000/api` |
| `EXPO_PUBLIC_WS_BASE_URL` | Host del WebSocket (opcional) | se deriva de la URL de la API (`http→ws`, `https→wss`) |

Desde un teléfono físico, `localhost` no es tu computadora: usá la IP de la máquina
donde corre el backend. En el emulador de Android, esa máquina es `10.0.2.2`.

## Empezar

Con el backend corriendo:

```bash
npm install
npx expo start
```

Desde ahí se abre en un emulador Android, un simulador iOS o en
[Expo Go](https://expo.dev/go). `npm run web` sirve solo para previsualizar en
desarrollo: en el navegador el almacenamiento seguro cae a `localStorage`, que no
es el comportamiento de la app nativa.

## Calidad

```bash
npm test                  # Jest (jest-expo)
npm run lint              # expo lint
npx tsc --noEmit          # tipos
```

Las pruebas cubren la lógica: sesión (restaurar, renovar, `accounts/me`), cliente
HTTP, mensajería, contactos, paginación y el proveedor de tiempo real. **No cubren
las pantallas.**

## Estado

- Conectado a la API real: login, sesión, chats con contactos y con tutores,
  tiempo real, contactos, bloqueo y QR.
- Pendiente del backend: el módulo de Dispositivos (RF-10) y el despliegue de
  `GET /v1/accounts/me/` (está en la rama `feat/m8-supervision`, todavía no en `main`).
- Deuda conocida: `npm audit` reporta vulnerabilidades en dependencias del
  ecosistema Expo/Metro. Hay que atenderlas con una actualización controlada antes
  de publicar; el detalle está en [`../docs/technical-debt.md`](../docs/technical-debt.md).
