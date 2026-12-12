# Operación y despliegue previsto

## Advertencia

Este documento describe el contrato operativo que deberá
materializarse en R11. No constituye una instalación ejecutada
ni autoriza copiar las identidades experimentales a producción.

## Identidades y privilegios

| Rol | Privilegios necesarios |
|---|---|
| Redis Monitor | ACL limitada, sin socket Docker |
| Host Collector | Acceso controlado a Docker y cgroup v2 |
| Supervisor | Lectura de mailboxes y escritura de estado propio |
| Operador autorizado | Consulta y mantenimiento de infraestructura |

El acceso al socket Docker debe tratarse como un privilegio
equivalente a root.

Los launchers que utilicen ese socket deberán ser propiedad
de root, no modificables por las identidades no privilegiadas,
y deberán restringir el contenedor, imagen, red y argumentos.

No utilizar nobody como identidad definitiva.

## ACL del monitor

Permisos experimentales validados:

    +ping
    +hello
    +client|setinfo
    +info
    +latency|latest

La identidad no necesita comandos de escritura sobre claves.

La ACL debe materializarse utilizando credenciales generadas
para el entorno, fuera del repositorio.

No incorporar contraseñas, hashes reales ni archivos env al
paquete versionado.

## Rutas de despliegue propuestas

Estas rutas son propuestas para R11, no rutas ya instaladas.

| Elemento | Ruta candidata |
|---|---|
| Código | /opt/heykids/redis-monitor/ |
| Configuración | /etc/heykids/redis-monitor/ |
| Estados persistentes | /var/lib/heykids/redis-monitor/ |
| Mailboxes operativos | /run/heykids/redis-monitor/ |

## Permisos

- Código y política: propiedad root, sin escritura de productores.
- Directorios de estado privado: 0700.
- Archivos de estado privado: 0600.
- Mailboxes: 2750 con grupo compartido dedicado.
- Archivos de mailbox: 0640.
- Archivos de credenciales: acceso exclusivo del rol autorizado.
- Supervisor: sin acceso al socket Docker ni a credenciales Redis.

Se deben verificar propietarios, grupos, enlaces simbólicos,
ACL del sistema de archivos y directorios padre.

## Interfaces de orquestación

Los siguientes comandos describen el contrato del programa.
Los argumentos representan rutas e identidades previamente
aprovisionadas; no deben ejecutarse literalmente sin preparación.

Productor Redis:

    python3 -B redis_monitor_orchestration.py redis STATE POLICY HEARTBEAT_DIR

Productor del host:

    python3 -B redis_monitor_orchestration.py host CONTAINER_ID HOST_DIR

Supervisor:

    python3 -B redis_monitor_orchestration.py supervisor STATE POLICY HEARTBEAT_DIR HEARTBEAT_UID HOST_DIR HOST_UID

El recolector Redis requiere las dependencias Python y las
variables de conexión correspondientes.

El supervisor debe permanecer independiente de la disponibilidad
del productor Redis y del socket Docker.

## Contrato systemd

Se deberán crear tres servicios Type=oneshot y tres timers
independientes.

Configuración temporal validada para los timers:

    [Timer]
    OnActiveSec=1s
    OnUnitInactiveSec=30s
    AccuracySec=1s
    RandomizedDelaySec=0

Los servicios deberán utilizar restricciones de privilegios,
límites de recursos, timeout de ejecución, rutas de escritura
específicas y un namespace de journald independiente.

El aislamiento debe verificarse con las identidades definitivas.

## Journald

config/journald-validated-qa.conf contiene la configuración
utilizada durante el experimento de saturación.

La configuración original candidata se preserva como referencia
histórica y no se modifica para ocultar diferencias.

| Parámetro | Valor experimental |
|---|---|
| Storage | persistent |
| SystemMaxUse | 64M |
| SystemMaxFileSize | 8M |
| MaxRetentionSec | 7day |
| MaxFileSec | 1day |
| RateLimitIntervalSec | 30s |
| RateLimitBurst | 1000 |

En staging se propone utilizar el namespace heykids-monitor.

El límite efectivo de mensajes depende de journald y de sus
condiciones de operación. Los límites de almacenamiento tampoco
garantizan un período mínimo de disponibilidad de registros.

## Rotación Docker

Driver candidato: json-file.

    max-size: 10m
    max-file: 5

El volumen nominal por contenedor no equivale a una garantía
de retención temporal.

No acceder directamente a los archivos internos de Docker
para implementar una rotación manual.

## Diagnóstico operativo

Una vez instaladas las unidades definitivas, verificar:

    systemctl list-timers --all
    journalctl --namespace=heykids-monitor --no-pager -n 100

Los comandos de consulta deberán limitarse a las identidades
autorizadas. La salida no debe exportarse automáticamente.

### Redis no disponible

1. Confirmar estado del contenedor y su época.
2. Revisar alertas de disponibilidad y autenticación.
3. Verificar límites de memoria y condiciones del host.
4. Identificar fallos de ACL o conectividad sin exportar secretos.
5. Aplicar la recuperación autorizada.
6. Confirmar normalización mediante nuevas muestras.

### OOM kill

1. Confirmar OOMKilled, estado del contenedor y eventos Docker.
2. Distinguir agotamiento de maxmemory de un OOM del cgroup.
3. Revisar utilización, carga y política de memoria.
4. Autorizar la recuperación del servicio afectado.
5. Confirmar nueva época y recuperación del supervisor.

No utilizar una terminación manual como evidencia de OOM real.

### Heartbeat vencido

1. Confirmar la antigüedad del último heartbeat.
2. Verificar estado del timer y del servicio productor.
3. Comprobar independientemente la disponibilidad de Redis.
4. Revisar el estado y las alertas del supervisor.
5. Restaurar el productor después del diagnóstico.
6. Verificar una nueva muestra y el evento de recuperación.

### Saturación de journald

1. Identificar notificaciones de supresión.
2. Revisar la frecuencia anómala de eventos del servicio.
3. Evaluar capacidad, rate limiting y prioridad efectiva.
4. Considerar potencialmente perdidas las alertas del intervalo.
5. Comprobar recuperación del canal.

No interpretar una escritura exitosa en stdout como
confirmación durable de almacenamiento.

## Recuperación de estado

No eliminar automáticamente archivos de estado o bloqueos.

Antes de reparar o reinicializar:

- Detener únicamente el productor afectado.
- Preservar la evidencia.
- Revisar esquema, permisos e integridad.
- Evaluar los eventos pendientes y el riesgo de duplicación.
- Aplicar una recuperación autorizada.
- Verificar un nuevo baseline.

Una reinicialización puede perder continuidad histórica.

## Validaciones pendientes de despliegue

- Identidades y permisos definitivos.
- Launchers y unidades systemd permanentes.
- Configuración efectiva de Docker y journald.
- Cadencia bajo carga representativa.
- Recepción y gestión operativa de alertas.
- Observación de retención temporal.
- Regresión integral con PostgreSQL y Redis reales.
