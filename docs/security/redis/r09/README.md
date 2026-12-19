# R09 - Redis Healthchecks

Documentación de consolidación: versión 1.0.
Candidato técnico preservado: 0.4-candidate.

Estado: validación funcional LOCAL_QA completada y aceptada.

## Objetivo

Validar el healthcheck autenticado de Redis y el endpoint de
salud del backend, incluyendo autenticación, permisos ACL,
timeouts, privacidad y recuperación de dependencias.

## Contenido

- `candidate/`: paquete técnico validado, preservado byte por byte.
- `validation.md`: resultados y trazabilidad de aceptación.
- `residual-risks.md`: condiciones y restricciones pendientes.
- `SHA256SUMS`: manifiesto de la documentación consolidada.

## Alcance

El candidato no reemplaza automáticamente los archivos Compose
operativos. La integración conjunta R01-R09 se realizará en R10.

No contiene los archivos operativos de credenciales ni los
fixtures privados utilizados por el laboratorio.

El healthcheck no sustituye al monitoreo operativo R08.

## Verificación de integridad

Desde este directorio:

    sha256sum --check SHA256SUMS

Desde `candidate/`:

    sha256sum --check SHA256SUMS

La verificación de hashes no sustituye la regresión funcional.
