# Arquitectura de monitoreo Redis

## Principios

- Recolección mediante una identidad Redis de mínimo privilegio.
- Separación de métricas Redis y métricas del host.
- Supervisor independiente del productor de heartbeat.
- Estados persistentes y escrituras atómicas.
- Registros estructurados sin valores de usuarios.
- Separación entre observabilidad operativa y alertas funcionales.
- Ausencia de garantías no verificadas de entrega durable.

## Componentes

| Componente | Responsabilidad |
|---|---|
| redis_metrics_collector | Captura y sanitización de métricas Redis |
| redis_metrics_delta | Comparación de muestras y discontinuidades |
| redis_metrics_state | Persistencia del baseline de métricas |
| redis_metrics_alerts | Umbrales, severidades e histéresis |
| redis_metrics_transaction | Estado transaccional y outbox |
| redis_metrics_runner | Ejecución y publicación de eventos |
| redis_host_metrics_collector | Docker inspect y cgroup v2 |
| redis_host_supervisor | Disponibilidad, OOM y heartbeat |
| redis_host_supervisor_state | Persistencia del supervisor y su outbox |
| redis_monitor_orchestration | Coordinación de ciclos y mailboxes |

## Flujo de ejecución

    Redis
      |
      v
    Redis Metrics Collector
      |
      v
    Delta / Alert Engine / Transaction
      |
      v
    Runner ------------> journald
      |
      v
    heartbeat.json
      |
      +------------------------------+
                                     |
    Docker / cgroup v2               v
      |                         Supervisor
      v                              |
    Host Metrics Collector           v
      |                       Estado / outbox
      v                              |
    host-sample.json ----------------+
                                     |
                                     v
                                  journald

Los productores y el supervisor se ejecutan mediante tres
servicios independientes y tres timers.

## Frecuencia de evaluación

| Parámetro | Valor candidato |
|---|---:|
| OnUnitInactiveSec | 30 s |
| AccuracySec | 1 s |
| Máximo intervalo consecutivo | 45 s |
| Máximo intervalo de comparación | 90 s |
| Umbral de antigüedad del heartbeat | 90 s |

OnUnitInactiveSec no garantiza una frecuencia exacta entre
capturas: el tiempo de ejecución de cada servicio también
interviene en su cadencia efectiva.

## Contrato de estado

Los estados persistentes se protegen mediante permisos privados,
validación de esquema, bloqueo de concurrencia, escritura
temporal, fsync y reemplazo atómico.

Los mecanismos SHA-256 permiten detectar determinadas
alteraciones o corrupciones. No equivalen a una firma digital
ni a un MAC autenticado.

Los identificadores de los eventos permiten reconocer reintentos
y deduplicar determinadas transiciones. No garantizan entrega
exactamente una vez.

## Política candidata de recursos

La configuración original se conserva en config/.

| Recurso | Valor |
|---|---:|
| Redis maxmemory | 256 MiB |
| Memoria Docker Redis | 512 MiB |
| Memoria de clientes Redis | 32 MiB |
| Máximo de clientes Redis | 256 |
| Umbral de utilización warning | 70% |
| Umbral de utilización critical | 85% |
| Confirmaciones warning | 3 |
| Confirmaciones critical | 2 |
| Confirmaciones de recuperación | 2 |

La política JSON y la implementación constituyen la referencia
exacta para cada regla. Esta tabla es un resumen.

## Privacidad del backend

La corrección de Django y Uvicorn está versionada directamente
en heykids-backend/config/ y su Dockerfile.

Commit:

    6e1b28205955942ddf5611eeecd3b55b839d5690

El formatter restringe los campos emitidos y evita formatear
mensajes, argumentos y tracebacks de los loggers cubiertos.

Se conservan diagnósticos técnicos y códigos HTTP permitidos.

Las salidas directas de consola, dependencias ajenas al catálogo
de loggers y proxies externos requieren evaluación independiente.
