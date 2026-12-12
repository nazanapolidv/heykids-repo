FROM python:3.14.10-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt requirements.lock.txt ./

RUN python -m pip install \
        --no-cache-dir \
        --require-hashes \
        --only-binary=:all: \
        -r requirements.lock.txt \
    && python -m pip check

# Usuario sin privilegios para ejecutar la aplicación.
RUN groupadd --system --gid 10001 heykids \
    && useradd --system \
        --uid 10001 \
        --gid heykids \
        --create-home \
        --home-dir /home/heykids \
        heykids

COPY --chown=heykids:heykids . .

USER heykids

EXPOSE 8000

CMD ["uvicorn", "config.asgi:application", "--host", "0.0.0.0", "--port", "8000", "--ws", "websockets", "--ws-max-size", "16384", "--ws-ping-interval", "20", "--ws-ping-timeout", "20", "--log-config", "config/uvicorn-logging.json"]
