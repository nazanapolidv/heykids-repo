# HeyKids! — Web (Centro de Control Parental)

Cliente Web de HeyKids!. **Su alcance está limitado exclusivamente al Centro
de Control Parental** — no existe rol de hijo, login infantil ni chat en Web.
Esa funcionalidad vive únicamente en la app Mobile (React Native / Expo).

## Alcance funcional

1. **Landing page pública** — explica el producto y la visión de seguridad.
2. **Registro y login de Tutor Principal y Tutores Secundarios.**
3. **Dashboard de supervisión parental**:
   - Supervisión de solo lectura: el tutor lee las conversaciones de cada hijo (R-03, detrás de flag en el backend).
   - Bandeja de alertas (M7): qué hijo, cuándo y si ya se leyó; sin contenido, motivo ni nivel de riesgo.
   - Adultos autorizados (RF-04, M4.5): un tutor autoriza a un adulto a chatear con UN hijo. Hacen falta la aceptación del adulto y la aprobación del tutor principal y de otro secundario; cualquier tutor puede suspender al instante, y revocar o reactivar también pide las dos aprobaciones. Detrás de `M45_ADULT_ADMIN_API_ENABLED` (apagado por defecto en el backend). El adulto se identifica por su "código" (su id de cuenta) porque el backend todavía no busca adultos por alias.
4. **Gestión administrativa** de relaciones familiares y dispositivos vinculados.

Todo lo que no entra en esta lista (chat, sesión de hijo, etc.) queda
explícitamente fuera de Web.

## Stack

- React 19 + TypeScript
- Vite
- SASS (design tokens en `src/styles/_variables.scss`, basados en el Brandbook)
- React Router
- oxlint + Prettier

## Estructura

Feature-Driven Architecture: el código se organiza por dominio/feature (no por
capa técnica), reflejando los módulos del backend (Modular Monolith:
`accounts`, `families`, `supervision`, `alerts`, `devices`, ...). Cada feature
es dueña de sus propios componentes, tipos y llamadas a la API.

```
src/
├── app/                    # composición raíz: App, AppRouter, ProtectedRoute
├── shared/                  # genuinamente cross-feature (2+ features lo usan)
│   ├── components/            # AppLayout, Wordmark, HeyKidsLogo
│   ├── api/                    # apiClient (cliente HTTP base)
│   └── types/                   # User/Session/GuardianRelationship (Accounts & Families)
├── features/
│   ├── landing/              # landing pública (Nav, Hero, Pricing, FAQ, ...)
│   ├── auth/                  # login/registro de tutor (AuthContext, forms)
│   ├── dashboard/              # shell del panel (DashboardLayout, Overview)
│   ├── supervision/             # lectura de conversaciones de los hijos (R-03)
│   ├── alerts/                   # bandeja de alertas (M7)
│   ├── authorizedAdults/          # adultos autorizados por hijo (RF-04, M4.5)
│   ├── family/                    # relaciones familiares, tutores secundarios
│   └── devices/                    # dispositivos vinculados
├── styles/                  # design tokens y estilos globales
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
| `/login`                   | Público  | Login de tutor                            |
| `/register`                | Público  | Registro de Tutor Principal               |
| `/dashboard`                | Tutor    | Resumen general                           |
| `/dashboard/supervision`   | Tutor    | Conversaciones de los hijos (solo lectura)|
| `/dashboard/alerts`         | Tutor    | Bandeja de alertas                        |
| `/dashboard/adults`         | Tutor    | Adultos autorizados (y sus invitaciones)  |
| `/dashboard/family`         | Tutor    | Gestión de hijos y tutores secundarios    |
| `/dashboard/devices`        | Tutor    | Dispositivos vinculados                   |

## Empezar

```bash
cp .env.example .env
npm install
npm run dev
```

## Convenciones

- Componentes con CSS Modules (`Componente.module.scss`) salvo estilos globales.
- Tipos de dominio reflejan el Modelo de Datos definido en el documento de
  arquitectura — si cambia el modelo backend, actualizar el `types.ts` de la
  feature correspondiente (o `shared/types/user.ts` para Accounts & Families)
  en el mismo PR.
- Todo acceso a la API pasa por `shared/api/apiClient.ts`.
- `ProtectedRoute` (en `app/`) asume que cualquier sesión válida en Web es de
  un tutor (no hace falta chequeo de rol adicional, a diferencia de Mobile).
- No importar entre features directamente (ej. `alerts` no debería importar
  de `family`). Si dos features necesitan compartir algo, ese algo va a
  `shared/`.

## Estado

Scaffold + reestructuración de alcance (Semana 1). Pendiente: conectar
servicios con la API real de Nicolás y construir la UI real con la paleta
del Brandbook sobre estos placeholders.
