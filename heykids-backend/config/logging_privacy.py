"""Privacy-preserving framework logging for HeyKids.

Framework records are rebuilt from explicitly allowed
metadata. Original messages and exception values are
never formatted or serialized by this handler.
"""

import json
import logging


SCHEMA_VERSION = "1.0"


COMPONENTS = (
    "django.db.backends",
    "django.security",
    "django.request",
    "django.server",
    "django",
    "uvicorn.access",
    "uvicorn.error",
    "uvicorn.asgi",
    "uvicorn",
    "channels_redis",
    "channels",
    "websockets",
    "wsproto",
    "asyncio",
)


DJANGO_LEVELS = {
    "django": "INFO",
    "django.request": "INFO",
    "django.security": "WARNING",
    "django.server": "INFO",
    "django.db.backends": "WARNING",
    "channels": "WARNING",
    "channels_redis": "WARNING",
    "websockets": "INFO",
    "wsproto": "WARNING",
    "asyncio": "WARNING",
}


UVICORN_LEVELS = {
    "uvicorn": "INFO",
    "uvicorn.error": "INFO",
    "uvicorn.access": "INFO",
    "uvicorn.asgi": "WARNING",
}


def component_name(value):

    if type(value) is not str:
        return "framework"

    for prefix in COMPONENTS:

        if value == prefix or value.startswith(prefix + "."):
            return prefix

    return "framework"


def safe_level(value):

    if type(value) is not int:
        return "WARNING"

    if value >= logging.CRITICAL:
        return "CRITICAL"

    if value >= logging.ERROR:
        return "ERROR"

    if value >= logging.WARNING:
        return "WARNING"

    if value >= logging.INFO:
        return "INFO"

    return "DEBUG"


def valid_http_status(value):

    return (
        type(value) is int
        and 100 <= value <= 599
    )


def status_code(record, component):

    if component == "uvicorn.access":

        args = record.args

        if type(args) is tuple and len(args) == 5:

            candidate = args[4]

            if valid_http_status(candidate):
                return candidate

    elif component in (
        "django.request",
        "django.server",
    ):

        candidate = getattr(
            record,
            "status_code",
            None,
        )

        if valid_http_status(candidate):
            return candidate

    return None


class SafeFrameworkFormatter(logging.Formatter):

    def __init__(self, use_colors=None):

        # Uvicorn may provide use_colors when configuring
        # its default and access formatters.
        super().__init__()

    def format(self, record):

        component = component_name(
            record.name
        )

        has_exception = bool(record.exc_info)

        event = (
            "exception"
            if has_exception
            else (
                "http_access"
                if component == "uvicorn.access"
                else "framework_event"
            )
        )

        payload = {
            "logging_schema_version":
                SCHEMA_VERSION,

            "component": component,

            "level": safe_level(
                record.levelno
            ),

            "event": event,

            "exception": has_exception,
        }

        status = status_code(
            record,
            component,
        )

        if status is not None:
            payload["status_code"] = status

        # Never call:
        # record.getMessage()
        # formatException()
        # formatStack()
        # str(record.msg)

        return json.dumps(
            payload,
            ensure_ascii=True,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )


class SafeStreamHandler(logging.StreamHandler):

    def handleError(self, record):

        # The default logging error handler can print
        # the original message and formatting arguments.
        # Never reproduce them on a sink failure.
        return None


def logging_config(levels):

    return {
        "version": 1,

        "disable_existing_loggers": False,

        "formatters": {
            "default": {
                "()":
                    "config.logging_privacy.SafeFrameworkFormatter",
            },

            "access": {
                "()":
                    "config.logging_privacy.SafeFrameworkFormatter",
            },
        },

        "handlers": {
            "framework_safe": {
                "class":
                    "config.logging_privacy.SafeStreamHandler",

                "formatter": "default",

                "stream": "ext://sys.stderr",
            },

            "framework_access_safe": {
                "class":
                    "config.logging_privacy.SafeStreamHandler",

                "formatter": "access",

                "stream": "ext://sys.stdout",
            },
        },

        "loggers": {
            name: {
                "handlers": [
                    "framework_access_safe"
                    if name == "uvicorn.access"
                    else "framework_safe"
                ],

                "level": level,

                "propagate": False,
            }

            for name, level in levels.items()
        },
    }


def django_logging_config():

    # Do not reconfigure Uvicorn's named loggers.
    # Preserve its configured access-log state.

    return logging_config(
        DJANGO_LEVELS
    )


def uvicorn_logging_config():

    return logging_config({
        **DJANGO_LEVELS,
        **UVICORN_LEVELS,
    })
