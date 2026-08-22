import os

import redis
from django.db import connection
from django.http import JsonResponse


def health_check(request):
    services = {
        "django": "ok",
        "postgres": "error",
        "redis": "error",
    }

    try:
        connection.ensure_connection()
        services["postgres"] = "ok"
    except Exception:
        pass

    try:
        redis_client = redis.from_url(os.environ["REDIS_URL"])
        if redis_client.ping():
            services["redis"] = "ok"
    except Exception:
        pass

    is_healthy = all(status == "ok" for status in services.values())

    return JsonResponse(
        {
            "status": "ok" if is_healthy else "degraded",
            "services": services,
        },
        status=200 if is_healthy else 503,
    )
