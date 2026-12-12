# Resultados de validación R08

## Baseline

Fecha de consolidación: 2026-12-12.

R08: 523 comprobaciones aceptadas.

Acumulado Redis Hardening: 1180 comprobaciones aceptadas.

Las regresiones repetidas no se contabilizan nuevamente.

## Cobertura funcional

- Minimización de registros Redis y del backend.
- Slowlog deshabilitado.
- Métricas y diferencias entre muestras.
- Umbrales, alertas y persistencia.
- Rotación y controles de acceso.
- Recolección de métricas del host.
- Integración mediante systemd y journald.
- Privacidad Django/Uvicorn.
- OOM real, heartbeat vencido y rate limiting.

## Pruebas permanentes

| Grupo | Resultado |
|---|---:|
| Monitoreo | 164/164 |
| Privacidad framework | 8/8 |
| Regresión seleccionada del backend | 47/47 |
| Regresión conjunta ejecutada | 211/211 |

La regresión seleccionada no equivale a una regresión integral
del backend.

Las pruebas con PostgreSQL y Redis real quedan para R10.

## Privacidad del framework

| Indicador | Resultado |
|---|---:|
| Exposiciones originales Uvicorn | 9/10 |
| Exposiciones restantes en escenarios evaluados | 0/10 |
| Dependencias Python con misma versión | 29/29 |
| Controles de artefacto | 8/8 |
| Archivos backend verificados | 333 |

Se validaron el ASGI real, el CMD de la imagen, logs efectivos
de Docker y el handler HTTP de desarrollo de Django.

La comparación de dependencias se realizó por nombre y versión,
no por identidad binaria de todos los componentes.

Imagen QA:

    sha256:06bcc30f9538542bdbe9aef0edfcec4452e43d4f167f04bf8f2d5b609df816af

## R08.8.4A — OOM real

| Indicador | Observado |
|---|---:|
| Límite experimental | 96 MiB |
| Memoria inicial | 4968448 bytes |
| Escrituras confirmadas | 361 |
| Tamaño de cada escritura | 262144 bytes |
| Total confirmado | 94633984 bytes |
| Eventos Docker OOM | 1 |
| OOMKilled | true |
| Código de salida | 137 |
| Alertas críticas OOM | 1 |
| Alertas críticas de disponibilidad | 1 |
| Alertas duplicadas | 0 |
| Eventos de recuperación | 1 |
| Eventos de reinicio | 1 |
| Controles aceptados | 8/8 |

El volumen de datos escritos no representa el pico exacto
de memoria consumida.

El experimento confirmó la detección de un OOM que terminó
el proceso principal del contenedor.

## R08.8.4B — Heartbeat vencido

| Indicador | Observado |
|---|---:|
| Timer configurado | 30 s |
| Cadencia Redis Monitor | 37–40 s |
| Cadencia Host Collector | 31 s |
| Cadencia Supervisor | 31 s |
| Umbral de vencimiento | 90 s |
| Antigüedad al detectar | 113 s |
| Diferencia respecto del umbral | 23 s |
| Alertas críticas | 1 |
| Alertas duplicadas | 0 |
| Alertas de recuperación | 1 |
| Reinicios de Redis | 0 |
| Controles aceptados | 10/10 |

La prueba utilizó el reloj real y no modificó artificialmente
el heartbeat ni los umbrales originales.

## R08.8.4C — Rate limiting

| Indicador | Observado |
|---|---:|
| Mensajes del burst escritos | 12000 |
| Duración | 0,068 s |
| Mensajes del burst almacenados | 2247 |
| Mensajes del burst faltantes | 9753 |
| Porcentaje faltante | 81,275% |
| Descartes informados por journald | 9754 |
| Notificaciones de supresión | 1 |
| Productor independiente | 5/5 |
| Mensajes posteriores a recuperación | 3/3 |
| Evento crítico sintético escrito | Sí |
| Evento crítico sintético almacenado | No |
| Registros experimentales en journal general | 0 |
| Controles aceptados | 10/10 |

La diferencia de un mensaje corresponde al evento crítico
sintético enviado después del burst.

La severidad del JSON era critical, pero la prioridad de
transporte efectiva era INFO.

El experimento reprodujo el mecanismo de publicación stdout,
sin ejecutar el outbox real durante la saturación.

## Evidencias principales

Los siguientes manifiestos originales permanecen en QA:

- redis-r08-framework-privacy-commit.sha256
- redis-r08-framework-artifact-validation-rerun01.sha256
- redis-r08-framework-regression-rerun01.sha256
- redis-r08-systemd-integration-997d6829943b.sha256
- redis-r08-orchestration-validation.sha256
- redis-r08-real-oom-validation.sha256
- redis-r08-heartbeat-runtime-validation.sha256
- redis-r08-journal-rate-limit-validation.sha256

Los intentos fallidos anteriores se conservan como evidencia
histórica y no se contabilizan como comprobaciones aceptadas.

SOURCES.tsv identifica la procedencia de cada componente
consolidado mediante su hash y manifiesto original.

## Alcance de aceptación

La aceptación corresponde al entorno QA local.

No se afirma que staging haya recibido estas configuraciones,
que exista una instalación definitiva del monitor o que se
haya comprobado la retención efectiva durante siete días.


## Portabilidad de la regresión

La primera consolidación detectó seis errores de importación
por la separación de la política JSON respecto de las pruebas.
También se identificó una dependencia de las muestras históricas
del recolector del host.

La solución incorpora run_tests.py y un fixture verificado
mediante el manifiesto histórico correspondiente.
No modifica la lógica de los módulos ni de las pruebas originales.

El procedimiento de regresión exige 164 casos únicos, sin
errores, fallos ni omisiones.


### Consolidación de fixtures Redis

La primera regresión portable ejecutó 164 pruebas, con 163
resultados satisfactorios y un error de archivo faltante.

Se incorporaron las muestras históricas verificadas del
recolector Redis para reproducir el replay original sin
modificar las pruebas ni los módulos de monitoreo.
