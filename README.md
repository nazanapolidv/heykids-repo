# HeyKids!

HeyKids! es una plataforma de comunicación segura orientada a menores, con mecanismos de supervisión parental, prevención y moderación de contenido.

## Estructura del repositorio

```text
heykids-repo/
├── heykids-backend/   # Django + Django REST Framework
├── heykids-web/       # React + TypeScript
├── heykids-mobile/    # React Native + Expo + TypeScript
├── docs/
├── compose.yml
├── .env.example
├── .nvmrc
└── README.md
```

## Requisitos del entorno local

- Git
- Docker Engine
- Docker Compose
- NVM
- Node.js 24

Python, Django, PostgreSQL y Redis no requieren instalación directa en el host para ejecutar el backend.

## Variables de entorno

Crear el archivo local a partir de la plantilla:

```bash
cp .env.example .env
```

Completar los valores correspondientes.

El archivo `.env` contiene configuración local y secretos, por lo que nunca debe versionarse.

`LOCAL_UID` y `LOCAL_GID` deben coincidir con el usuario del host:

```bash
id -u
id -g
```

## Backend

Levantar el stack local:

```bash
docker compose up -d --build
```

Verificar los servicios:

```bash
docker compose ps
```

Aplicar migraciones:

```bash
docker compose exec backend python manage.py migrate
```

Validar Django:

```bash
docker compose exec backend python manage.py check
```

Ver logs:

```bash
docker compose logs -f backend
```

Detener el entorno:

```bash
docker compose down
```

No utilizar:

```bash
docker compose down -v
```

salvo que se quiera eliminar deliberadamente el volumen y los datos locales de PostgreSQL.

## Servicios

### Backend

```text
http://127.0.0.1:8000
```

### Health check

```text
http://127.0.0.1:8000/health/
```

PostgreSQL y Redis funcionan exclusivamente dentro de la red privada de Docker y no publican sus puertos al host.

## Frontend Web

```bash
cd heykids-web
nvm use
npm ci
npm run dev
```

Validaciones:

```bash
npm run lint
npm run build
```

## Mobile

```bash
cd heykids-mobile
nvm use
npm ci
npm start
```

Validaciones:

```bash
npm run lint
npx expo-doctor
```

## Seguridad

No versionar:

- archivos `.env`;
- contraseñas;
- tokens;
- API keys;
- claves privadas;
- secretos de infraestructura.

El archivo `.env.example` debe contener únicamente valores de referencia y nunca secretos reales.

## Arquitectura local

```text
Host Ubuntu
    │
    │ 127.0.0.1:8000
    ▼
Django
    │
    ├── PostgreSQL :5432
    │
    └── Redis      :6379
         red Docker privada
```

Solo el backend se publica en el host y únicamente sobre `127.0.0.1`.

PostgreSQL y Redis permanecen accesibles exclusivamente desde la red interna de Docker.

## Stack actual

### Backend

- Python 3.14
- Django 5.2 LTS
- Django REST Framework
- PostgreSQL 18
- Redis 8

### Web

- React
- TypeScript
- Vite

### Mobile

- React Native
- Expo
- TypeScript

