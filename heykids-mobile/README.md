# HeyKids! — Mobile

Cliente móvil de HeyKids!. Está pensado sobre todo para el **hijo/a** (cuenta
`CHILD`): inicia sesión con su alias y su PIN, habla con sus contactos y con sus
tutores, y gestiona quiénes lo pueden encontrar.

El **tutor** (cuenta `ADULT`) también puede entrar, con un alcance acotado:
leer los chats de cada hijo y ver sus alertas (M8 §7). Todo lo demás del Centro
de Control Parental sigue en `heykids-web`. Cada tipo de cuenta tiene su área de
rutas y no puede entrar a la del otro.

Está hecha con React Native + [Expo](https://expo.dev) (SDK ~54) y `expo-router`
(rutas por archivos). Habla con el backend de `heykids-backend` (Django, ver
`../docs/`).

## Qué hace

1. **Login**, con un selector "Soy chico/a" / "Soy tutor/a":
   - chico: alias + PIN (`POST /v1/accounts/children/login/mobile/`). No hay
     registro: la cuenta del hijo la crea su tutor desde el Web;
   - tutor: email + contraseña (`POST /v1/accounts/adults/login/mobile/`). La
     cuenta se crea en el Web.
2. **Chats** (pestaña principal):
   - Lista de conversaciones con otros chicos (M4) y chat de texto por REST más
     WebSocket para recibir mensajes al instante.
   - **Mis tutores**: chat con los adultos vinculados (`GET /messaging/adult-counterparts/`,
     M4.5). Si todavía no hay conversación, se crea al tocar al tutor.
3. **Contactos** (M3): buscar a otro chico por alias o por QR, mandar solicitudes,
   ver los contactos activos y bloquear. Cada chico puede mostrar su propio QR y
   escanear el de otro (`expo-camera`).
4. **Perfil**: su alias, apariencia (claro / oscuro) y cerrar sesión.

### Área del tutor (`/tutor`)

1. **Supervisión** (R-03): elige un hijo y lee sus conversaciones, también las
   que tiene con el otro tutor, contra `/v1/messaging/supervision/children/…`.
   Es **solo lectura** y muestra siempre el aviso de transparencia. Requiere la
   flag `M45_SUPERVISION_API_ENABLED` en el backend; apagada, se muestra un aviso
   y nunca datos de ejemplo.
2. **Alertas** (M7): la bandeja de avisos de sus hijos, con contador en la
   pestaña y "Marcar como leída". Como en el Web, no muestra motivo, gravedad ni
   texto de mensajes, porque el backend no los expone.
3. **Cuenta**: alias, apariencia y cerrar sesión.

Cuidados con el contenido supervisado (M8 §1, §7 y §8):

- El texto descifrado vive solo en el estado de la pantalla: no se guarda en el
  dispositivo ni en caché.
- No hay polling. El hilo se actualiza a pedido y al volver a primer plano, y en
  ese momento también se revalida si el tutor sigue teniendo acceso.
- Si se perdió la tutela (404), se descarta todo lo mostrado y se vuelve a
  pedir la lista de hijos.
- Fuera de primer plano, la pantalla se tapa para que no quede a la vista en el
  selector de apps. En iOS la captura se toma en `inactive`, cuando el contenido
  ya está tapado.
- En Android, mientras Supervisión está enfocada la ventana lleva `FLAG_SECURE`
  (`useScreenCaptureProtection`, con `expo-screen-capture`): no se pueden sacar
  capturas ni grabar la pantalla, y la vista previa del selector de apps sale en
  negro. El hilo es un `Modal` (otra ventana), y React Native le copia el flag al
  abrirlo. Alertas, Cuenta y el área del chico no llevan el flag. Validado en un
  emulador con Android 16: capturas negras en Supervisión y en el hilo, normales
  en el resto.

### Lo que no hace (y por qué)

- **Aprobar solicitudes, desbloquear, revocar contactos y todo lo administrativo**
  es del tutor y vive en el Web. Son endpoints solo para adultos.
- **El tutor no gestiona nada desde Mobile**: familia, tutores, contactos,
  adultos autorizados y el chat con sus hijos siguen en el Web. Mobile cubre lo
  que pide M8 para el cliente móvil (navegación adulta y panel de lectura) más
  las alertas.
- **Dispositivos** (RF-10): el backend todavía no tiene ese módulo. La app genera
  un identificador de dispositivo (`useDeviceId`) pero no lo envía.

## Sesión

El Access Token vive **solo en memoria** (`shared/api/tokenStore`); lo único que se
guarda en el dispositivo es el Refresh Token, en el almacenamiento seguro
(`expo-secure-store`).

- **Al abrir la app** se renueva la sesión con ese refresh, así que nadie vuelve a
  poner el PIN ni la contraseña. Si el servidor la rechaza, vuelve al login. El
  tipo de cuenta guardado decide el área (`(child)` o `tutor/`).
- **El refresh rota**: el anterior queda inválido y reusarlo quema la sesión. Por
  eso nunca hay dos renovaciones a la vez (`shared/api/sessionRefresh`).
- **Ante un 401** (el access dura 15 minutos) se renueva una sola vez y se repite
  el pedido, sin que el chico lo note. Si solo falló la red, la sesión se conserva.
- **Identidad**: después de renovar, se confirma con `GET /v1/accounts/me/`. Si ese
  endpoint todavía no está disponible en el backend (404, error, sin red), se usa
  el usuario guardado en el dispositivo. Si el servidor dice que la cuenta es de
  otro tipo que la guardada, la sesión se descarta.

## Estructura

Feature-Driven Architecture, igual que el Web: el código se organiza por dominio,
reflejando los módulos del backend.

```
src/
├── app/                      # rutas (expo-router)
│   ├── (auth)/login.tsx          # login de chico (alias + PIN) o tutor (email + contraseña)
│   ├── (child)/                  # pestañas, solo con sesión de hijo
│   │   ├── index.tsx                # Chats
│   │   ├── contacts.tsx             # Contactos
│   │   └── profile.tsx              # Perfil
│   └── tutor/                    # pestañas, solo con sesión de tutor
│       ├── index.tsx                # Supervisión
│       ├── alerts.tsx               # Alertas
│       └── account.tsx              # Cuenta
├── features/                 # cada una con api/ components/ hooks/ (y context/ si hace falta)
│   ├── auth/                     # sesión, login, identificador de dispositivo
│   ├── contacts/                 # búsqueda, solicitudes, bloqueo, QR
│   ├── messaging/                # conversaciones, chat, tutores, tiempo real
│   ├── supervision/              # lectura de chats de un hijo (tutor)
│   └── alerts/                   # bandeja de alertas (tutor)
└── shared/                   # lo que usan 2+ features
    ├── api/                      # apiClient, sessionRefresh, tokenStore, config, paginación
    ├── families/                 # hijos del tutor (lo usan supervisión y alertas)
    ├── components/ constants/ format/ hooks/ theme/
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

Las pruebas cubren la lógica: sesión de chico y de tutor (restaurar, renovar,
`accounts/me`), cliente HTTP, mensajería, contactos, supervisión, alertas,
paginación y el proveedor de tiempo real. De las pantallas solo se prueba el hilo
supervisado (descartar contenido al perder el acceso, tapar en segundo plano,
revalidar al volver). **El resto de las pantallas no está cubierto.**

## Estado

- Conectado a la API real: login de chico y de tutor, sesión, chats con
  contactos y con tutores, tiempo real, contactos, bloqueo, QR, supervisión de
  chats y alertas del tutor.
- Pendiente del backend: el módulo de Dispositivos (RF-10) y el despliegue de
  `GET /v1/accounts/me/` (está en la rama `feat/m8-supervision`, todavía no en `main`).
- Deuda conocida: `npm audit` reporta vulnerabilidades en dependencias del
  ecosistema Expo/Metro. Hay que atenderlas con una actualización controlada antes
  de publicar; el detalle está en [`../docs/technical-debt.md`](../docs/technical-debt.md).
