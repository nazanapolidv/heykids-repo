import os
from pathlib import Path
from datetime import timedelta

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]

DEBUG = os.environ.get("DJANGO_DEBUG", "False").lower() in {
    "1",
    "true",
    "yes",
}

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",")
    if host.strip()
]


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    "channels",
    "rest_framework",
    "corsheaders",
    "rest_framework_simplejwt.token_blacklist",
    "modules.accounts.apps.AccountsConfig",
    "modules.families.apps.FamiliesConfig",
    "modules.contacts.apps.ContactsConfig",
    "modules.messaging.apps.MessagingConfig",
    "modules.moderation.apps.ModerationConfig",
    "modules.risk.apps.RiskConfig",
    "modules.alerts.apps.AlertsConfig",
    "modules.audit.apps.AuditConfig",
]

AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["POSTGRES_DB"],
        "USER": os.environ["POSTGRES_USER"],
        "PASSWORD": os.environ["POSTGRES_PASSWORD"],
        "HOST": os.environ.get("POSTGRES_HOST", "postgres"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'modules.accounts.password_validators.UppercaseAndDigitPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'es-ar'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = 'static/'

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]

CORS_URLS_REGEX = r"^/api/.*$"

CORS_ALLOW_CREDENTIALS = True

# Messaging WebSocket.
# Browser Origin debe pertenecer a la misma allowlist explícita
# utilizada por los clientes Web autorizados.
# Los clientes native pueden no enviar Origin.
# Orígenes adicionales exclusivos de WebSocket.
# Útiles para clientes nativos que envían Origin automáticamente.
# No se utilizan como prueba de identidad del cliente.
MESSAGING_WS_EXTRA_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "MESSAGING_WS_EXTRA_ALLOWED_ORIGINS", ""
    ).split(",")
    if origin.strip()
]

# Conservamos los orígenes Web y agregamos solamente los
# adicionales configurados de manera explícita.
MESSAGING_WS_ALLOWED_ORIGINS = tuple(
    dict.fromkeys(
        [
            *CORS_ALLOWED_ORIGINS,
            *MESSAGING_WS_EXTRA_ALLOWED_ORIGINS,
        ]
    )
)

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CSRF_TRUSTED_ORIGINS",
        "",
    ).split(",")
    if origin.strip()
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),

    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,

    "UPDATE_LAST_LOGIN": False,

    "AUTH_HEADER_TYPES": ("Bearer",),

    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}

AUTH_REFRESH_COOKIE_NAME = os.environ.get(
    "AUTH_REFRESH_COOKIE_NAME",
    "heykids_refresh",
)

AUTH_REFRESH_COOKIE_SECURE = (
    os.environ.get(
        "AUTH_REFRESH_COOKIE_SECURE",
        "false",
    ).lower()
    == "true"
)

AUTH_REFRESH_COOKIE_SAMESITE = os.environ.get(
    "AUTH_REFRESH_COOKIE_SAMESITE",
    "Lax",
)

AUTH_REFRESH_COOKIE_PATH = "/api/v1/accounts/session/"

CSRF_COOKIE_SECURE = AUTH_REFRESH_COOKIE_SECURE
CSRF_COOKIE_SAMESITE = AUTH_REFRESH_COOKIE_SAMESITE

# Contacts — rate limiting compartido entre procesos.
# La base 1 se reserva para estos contadores.
CONTACTS_RATE_LIMIT_REDIS_URL = os.environ.get(
    "CONTACTS_RATE_LIMIT_REDIS_URL",
    "redis://redis:6379/1",
)


# Messaging — rate limiting REST.
# Comparte Redis DB1 con otros datos efímeros de aplicación,
# pero utiliza un namespace independiente.
MESSAGING_RATE_LIMIT_REDIS_URL = os.environ.get(
    "MESSAGING_RATE_LIMIT_REDIS_URL",
    "redis://redis:6379/1",
)


# Messaging — estado efímero WebSocket.
# Tickets y leases utilizan Redis DB1.
MESSAGING_WS_REDIS_URL = os.environ.get(
    "MESSAGING_WS_REDIS_URL",
    "redis://redis:6379/1",
)


# Channels / realtime — Redis DB0.
#
# Redis contiene únicamente estado efímero del Channel Layer:
# channels, groups y eventos técnicos. PostgreSQL sigue siendo
# la fuente durable y autoritativa de Messaging.
CHANNEL_LAYER_REDIS_URL = os.environ.get(
    "CHANNEL_LAYER_REDIS_URL",
    os.environ.get(
        "REDIS_URL",
        "redis://redis:6379/0",
    ),
)

CHANNEL_LAYER_PREFIX = os.environ.get(
    "CHANNEL_LAYER_PREFIX",
    "heykids:channels:v1",
)

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": (
            "channels_redis.core.RedisChannelLayer"
        ),
        "CONFIG": {
            "hosts": [
                {
                    "address": CHANNEL_LAYER_REDIS_URL,
                    # channels-redis 4.3.0 usa internamente
                    # BZPOPMIN con un bloqueo de 5 segundos.
                    # redis-py 8.x introdujo un timeout de
                    # lectura que puede competir con ese
                    # bloqueo. Usamos un margen explícito.
                    "socket_timeout": 10,
                    "socket_connect_timeout": 1,
                },
            ],
            "prefix": CHANNEL_LAYER_PREFIX,
            "capacity": 100,
            "expiry": 60,
            "group_expiry": 120,
        },
    },
}

# Messaging cryptography
MESSAGING_KEK_VERSION = os.environ.get(
    "MESSAGING_KEK_VERSION",
    "",
)
MESSAGING_KEK_B64 = os.environ.get(
    "MESSAGING_KEK_B64",
    "",
)

# M5 — Moderation fingerprinting.
#
# Clave independiente utilizada exclusivamente para HMAC-SHA256
# sobre el body normalizado y su contexto idempotente.
# No reutilizar DJANGO_SECRET_KEY ni MESSAGING_KEK_B64.
MODERATION_FINGERPRINT_KEY_VERSION = os.environ.get(
    "MODERATION_FINGERPRINT_KEY_VERSION",
    "",
)
MODERATION_FINGERPRINT_KEY_B64 = os.environ.get(
    "MODERATION_FINGERPRINT_KEY_B64",
    "",
)

# M4.5 — API administrativa de contactos adultos.
#
# Incluye ADD, intervenciones y consultas administrativas.
# Independiente de la API de supervisión parental.
#
# Deshabilitada por defecto. Su activación requiere
# habilitación explícita mediante variable de entorno.

M45_ADULT_ADMIN_API_ENABLED = (
    os.environ.get(
        "M45_ADULT_ADMIN_API_ENABLED",
        "False",
    ).lower() in {"true", "1", "yes"}
)

# M4.5 — Supervisión parental HTTP.
#
# Independiente de M45_ADULT_ADMIN_API_ENABLED.
# Deshabilitada por defecto hasta completar la validación funcional
# y de seguridad del milestone.

M45_SUPERVISION_API_ENABLED = (
    os.environ.get(
        "M45_SUPERVISION_API_ENABLED",
        "False",
    ).lower() in {"true", "1", "yes"}
)
