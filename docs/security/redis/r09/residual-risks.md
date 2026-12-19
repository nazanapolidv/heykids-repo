# R09 - Riesgos residuales y condiciones de publicación

## H11 - Credencial persistente del healthcheck

El candidato v0.4 incorpora el contrato de lectura desde
archivo de secreto para el backend.

La aceptación del candidato QA no implica que los contenedores
operativos ya utilicen dicho contrato.

Durante la integración y el despliegue se requiere:

- Eliminar la configuración heredada de REDIS_HEALTH_URL.
- Evitar valores REDIS_HEALTH_PASSWORD en variables persistentes.
- Validar los archivos de secreto y sus permisos efectivos.
- Confirmar que no se reintroducen secretos desde env_file.
- Verificar la configuración efectiva sin imprimir credenciales.

## H12

Aceptación condicional limitada a LOCAL_QA.

La condición residual debe reevaluarse durante R10 y R11
antes de aprobar la publicación.

## TLS

La validación de un handshake TLS real queda pendiente.
No debe interpretarse la compatibilidad del código con TLS
como evidencia de una conexión TLS operativa ya validada.

## Capacidad y monitoreo

Las pruebas de concurrencia y estabilidad fueron locales,
acotadas y controladas.

No sustituyen las verificaciones de capacidad del entorno
definitivo, ni el monitoreo R08.

## Publicación

Antes de habilitar el acceso de los evaluadores:

- Completar la integración y regresión R10.
- Validar staging y rollback en R11.
- Verificar HTTPS y controles de acceso efectivos.
- Aplicar y probar la lista de IP autorizadas.
- Confirmar que Redis y PostgreSQL no se publican directamente.
- Mantener datos y cuentas de evaluación apropiados para la tesis.
