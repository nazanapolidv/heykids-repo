# R09 - Resultados de validación

Fecha de cierre funcional: 2026-12-19.
Entorno: LOCAL_QA.
Candidato: 0.4-candidate.

## Contabilidad de aceptación

- R01-R08: 1180 controles previamente aceptados.
- R09: 153 controles aceptados durante su ejecución.
- Bloque H: 20 controles aceptados, incluidos en los 153 de R09.
- Total acumulado: 1333 controles aceptados.
- Evidencias históricas verificadas durante R09.4-I: 57 pares.

La contabilidad procede de las aceptaciones manuales previas
y de la reconciliación del bloque H. Los diagnósticos, intentos
fallidos y repeticiones no incrementan los controles aceptados.

## Validaciones técnicas

- Autenticación y permisos ACL.
- Rechazo de respuestas de autenticación errónea con PONG.
- Lectura del secreto dedicado del backend desde archivo.
- Privacidad de credenciales en metadata Docker.
- Compatibilidad con la política R07.
- Integración con PostgreSQL, Redis y Django reales.
- Comportamiento fail-closed de los healthchecks.
- Timeout de comunicación y recuperación.

## Bloque H

| Control | Resultado |
|---|---:|
| H01 - Latencia base | 4/4 |
| H02 - Timeout real | 4/4 |
| H03 - Concurrencia | 4/4 |
| H04 - Estabilidad y recursos | 4/4 |
| H05 - Ciclo de salud Docker | 4/4 |
| Total | 20/20 |

### H01

30 muestras HTTP. p95: 17.402 ms.
Healthcheck automático Redis: p95 53.977 ms.
Healthcheck automático backend: p95 243.881 ms.

### H02

Tres ciclos de interrupción y recuperación.
Detección HTTP: 1014.635 a 1026.774 ms.
Respuesta esperada: HTTP 503 con Redis en estado de error.
Recuperación posterior mediante HTTP 200.

### H03

120 solicitudes concurrentes exitosas.
4 workers: p95 42.094 ms.
8 workers: p95 62.134 ms.
Sin errores HTTP en la carga ensayada.

### H04

60 solicitudes durante 124.950 segundos.
p95: 25.652 ms.
Sin nuevos eventos OOM ni rechazos por límite de PID.
Cantidad basal de tareas estable en los tres servicios.

La prueba es de corta duración. No certifica capacidad de
producción ni ausencia de fugas de memoria a largo plazo.

### H05

Redis y backend pasaron automáticamente a unhealthy.
Detección Redis: 64.571 segundos.
Detección backend: 55.670 segundos.
Recuperación completa: 4.921 segundos.

Se conservó el mismo proceso Redis. No se reiniciaron
los contenedores. PostgreSQL permaneció saludable
en los puntos de control.

## Trazabilidad

Las evidencias completas se preservan en LOCAL_QA.
No se incorporan archivos operativos de secretos ni logs
brutos de los contenedores al paquete documental.

| Control | Evidencia | SHA-256 |
|---|---|---|
| H01 | `redis-r09-4-h01-r01-20261219T153334438938Z.txt` | `ae61818aa335a891d6502f22d4f16999fe035c4f27847d2e1789c94e29bb3763` |
| H02 | `redis-r09-4-h02-20261219T154112155430Z.txt` | `bcd28e9c66451a5d1a6ad5495a7a80ad59f5a999aaa82042632543f9d8c544c1` |
| H03 | `redis-r09-4-h03-20261219T155045837163Z.txt` | `f5d98873c74176f46905dea243689052425f1b991edd528fe427a1e7054f192f` |
| H04 | `redis-r09-4-h04-20261219T155651917228Z.txt` | `48d3638bf9a16e6432d74e5a8cb248fcffa7612fc2c4aff244ae36ddd631788d` |
| H05 | `redis-r09-4-h05-r01-20261219T165209419614Z.txt` | `79b5323ea52f8acdfac12e39ebb63c49d69e11c2b9e320accc12ff80d54785e9` |
| R09.4-I | `redis-r09-4-i-20261219T165553750967Z.txt` | `dbbade68b45caf1edf44a1aeaf7ca01162d03c5dea2a7cec48e6db19c4c581ff` |

## Revisión posterior

R10: integración conjunta y regresión integral.
R11: validación en staging y rollback.
