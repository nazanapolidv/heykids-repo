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

## Checkpoint 2A — captura histórica (aún sin conexión a Messaging)

- `capture_services.capture_audience_for_new_decision(decision_id=...)` se
  invoca únicamente para decisiones **nuevas**, dentro de la transacción de
  autorización de Messaging y antes del commit. Requiere PostgreSQL.
- Captura ambas identidades CHILD en conversaciones CHILD_CHILD y la única
  identidad CHILD en CHILD_ADULT. Solo consulta tutelas y membresías activas
  de la familia activa no ambigua de cada menor.
- Con señales M5 persistidas, cada menor obtiene una captura atómica con
  candidatos o una captura válida vacía. `completed_at` es NULL hasta guardar
  todos los candidatos; una captura incompleta nunca valida permisos.
  Ante fallo, se revierte el savepoint completo y queda ausencia de constancia,
  nunca acceso por defecto.
- El adaptador `capture_integration.try_capture_audience_for_new_decision`
  registra solamente ID de decisión y tipo de error, sin contenido sensible.
- **No llamar el servicio al recuperar decisiones pasadas con captura
  faltante:** reconstruiría un estado temporal que ya no puede probarse.
- No hay grants, materialización de alertas ni APIs en este checkpoint.
- La integración en las cuatro rutas de Messaging se hará después de pasar
  estas pruebas dirigidas y revisar el acoplamiento con M5/Risk.
