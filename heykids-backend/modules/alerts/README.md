# M7 — Alerts (checkpoint de persistencia)

**Estado:** app/modelos únicamente. No hay producción de alertas, selección de
recipientes, APIs, lectura ni emisión externa en este checkpoint. No activar
flujos con menores reales.

Reglas estructurales:
- `Alert`: única por decisión y CHILD; event-time en `ModerationDecision.created_at`.
- `AlertEvidence`: FK exclusiva a señal M5 o evaluación M6; unicidad por fuente.
- `AlertAudienceCapture`: fila **solo cuando toda la captura se completó**,
  incluyendo cero candidatos. El futuro servicio deberá persistir candidatos y
  prueba de completitud atómicamente, y usar savepoint dentro de la compuerta.
  El servicio no debe permitir confirmar una captura parcialmente escrita.
- `AlertAudienceAtEvent`: candidato histórico, no permiso actual.
- `AlertRecipient`: un adulto por alerta y FK obligatoria al candidato
  histórico; `read_at` separado por destinatario.

**Importante:** `full_clean()` comprueba relaciones entre tablas de forma
preventiva, pero Django no lo llama automáticamente en `save()` ni en
`bulk_create`. Los servicios transaccionales de checkpoints posteriores deberán
validar todas esas invariantes, gestionar concurrencia, permitir solo grants
seguros y revalidar permisos de lectura siempre.

**Primera migración:** después de aplicar el parche al checkout real, ejecutar
`python manage.py makemigrations alerts --noinput` desde `heykids-backend` en el
entorno Django local y revisar la migración generada. Nunca ejecutar `migrate`
contra staging en este checkpoint.
