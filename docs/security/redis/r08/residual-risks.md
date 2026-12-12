# Registro de riesgos residuales — R08

## Riesgos de privacidad

| Identificador | Riesgo | Estado |
|---|---|---|
| R08-PRIV-01 | Logging sensible de Messaging | Mitigado en QA |
| R08-PRIV-02 | Exposición parcial del query buffer Redis | Abierto |
| R08-PRIV-03 | Alcance efectivo de INFO | Abierto |
| R08-PRIV-04 | Ausencia de garantía temporal en logs Docker | Abierto |
| R08-PRIV-05 | Logging sensible Django/Uvicorn | Mitigado y versionado en QA |

R08-PRIV-05 requiere verificación de la configuración efectiva
en staging.

El alcance de INFO debe considerarse al administrar la identidad
del monitor y los permisos de acceso.

La sanitización de logs no garantiza que todos los mecanismos
de diagnóstico externos estén libres de datos sensibles.

## Riesgos operativos

Se incorporan los siguientes identificadores operativos como
propuesta de registro para consolidación y seguimiento.

### R08-OPS-01 — Pérdida de alertas por saturación

Estado: abierto, confirmado experimentalmente.

Impacto potencial: alto.

Probabilidad en operación normal: pendiente de medición.

Se observó que las escrituras exitosas mediante stdout no
garantizan almacenamiento en journald.

Durante el experimento se perdieron 9753 mensajes del burst y
un evento crítico sintético adicional.

El outbox actual no posee confirmación durable de recepción
por journald.

Tratamiento propuesto:

- Mantener journald como canal operativo dentro del alcance QA.
- Revisar la prioridad efectiva y política de publicación en R11.
- Supervisar notificaciones de supresión.
- No asumir que una alerta marcada como publicada fue almacenada.
- Incorporar transporte con confirmación durable si los requisitos
  operativos futuros lo exigen.

El riesgo no se considera cerrado por haber aprobado el experimento.

### R08-OPS-02 — Cadencia efectiva próxima al umbral

Estado: abierto.

El Redis Monitor registró intervalos de 37 a 40 segundos frente
a un máximo consecutivo de 45 segundos.

Debe evaluarse bajo carga representativa y revisar el costo
de creación de contenedores en cada ciclo.

### R08-OPS-03 — Pérdida simultánea del monitoreo

Estado: abierto.

El supervisor detecta la ausencia del productor Redis, pero
no garantiza detección cuando el propio supervisor también
deja de ejecutarse o el host completo queda indisponible.

Se requiere monitoreo externo para cubrir esos escenarios.

### R08-OPS-04 — Privilegios del host

Estado: pendiente de despliegue.

Los componentes con acceso al socket Docker poseen privilegios
elevados.

El despliegue definitivo deberá utilizar launchers restringidos,
código protegido e identidades dedicadas.

### R08-OPS-05 — Límites de observación

Estado: abierto.

El muestreo periódico puede omitir eventos transitorios que
ocurren y desaparecen entre capturas.

La pérdida del cgroup después de un reinicio puede impedir
observar determinados contadores históricos.

### R08-OPS-06 — Retención temporal no comprobada

Estado: abierto.

Se validaron políticas de rotación, tamaño y saturación, pero
no el transcurso efectivo de siete días.

El límite temporal máximo no constituye una garantía mínima
de conservación de registros.

### R08-OPS-07 — Persistencia y confirmación

Estado: abierto.

Los estados persistentes y outboxes reducen pérdidas ante
determinadas fallas, pero no garantizan entrega exactamente
una vez ni recuperación de toda la información histórica.

La eliminación, corrupción o reinicialización del estado
puede afectar la continuidad de las comparaciones.

## Criterio de seguimiento

Los riesgos deben ser revisados en R10 y R11 según corresponda.

La aceptación QA de R08 no equivale a una aceptación formal
de todos los riesgos residuales por parte del responsable
del despliegue.
