FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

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

CMD ["uvicorn", "config.asgi:application", "--host", "0.0.0.0", "--port", "8000", "--ws", "websockets", "--ws-max-size", "16384", "--ws-ping-interval", "20", "--ws-ping-timeout", "20"]
