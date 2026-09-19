# HeyKids! — Roadmap posterior a M4
## Decisiones funcionales y bucketlist del MVP académico

**Estado documental:** planificación funcional consolidada; NO es diseño técnico aprobado ni as-built.

**Fecha de corte:** 19/09/2026.

**Checkpoint técnico de cierre M4:** `8cf8193` — tag `m4-messaging-v1.0`. Los avances posteriores de `main` no modifican el alcance histórico validado de M4.

**Fuentes internas de continuidad:** `docs/m1-backend-foundation-accounts.md`, `docs/m2-families.md`, `docs/m3-contacts.md`, `docs/m4-messaging.md` y la documentación de M2.5 disponible en el repositorio.

**Regla de precedencia:** este documento registra requisitos NUEVOS y pendientes posteriores al cierre de M4; no altera retrospectivamente el alcance ni el estado validado de M1–M4. Ante diferencias entre una propuesta de este documento y los modelos actuales, la diferencia es un trabajo por diseñar, no una funcionalidad existente.

---

## 1. Estado de referencia

| Etapa | Estado al corte | Alcance acreditado |
|---|---|---|
| M1 — Accounts | CERRADO | Cuentas ADULT/CHILD, autenticación y sesiones. |
| M2 — Families | CERRADO | Familias y relaciones de tutela existentes. |
| M2.5 — Integration | CERRADO | Integración de contratos previos. |
| M3 — Contacts & Authorization | CERRADO | Autorización y bloqueo de contactos CHILD↔CHILD. |
| M4 — Messaging 1:1 | CERRADO | Mensajería CHILD↔CHILD, REST, WebSocket, persistencia, criptografía e idempotencia. |

**Evidencia histórica de M4:** 241 pruebas de Messaging y 1097 pruebas del backend superadas; smoke y despliegue de staging completados; documentación final en `docs/m4-messaging.md`. Estos resultados NO son evidencias de las funcionalidades nuevas de este roadmap.

---

## 2. Nuevos requisitos funcionales acordados

### R-01 — Dos adultos autorizados como condición general de habilitación

- Cada menor deberá tener **como mínimo dos adultos distintos** con cuentas propias y relaciones de tutela activas antes de habilitar la comunicación infantil.
- Los dos adultos deben aceptar su vinculación. Dos perfiles manejados por la misma cuenta no satisfacen el requisito; el mecanismo de independencia/identidad real queda por definir.
- La familia y el perfil infantil podrán crearse antes de completar las dos vinculaciones: **creación ≠ activación de la comunicación**.
- PRIMARY y SECONDARY podrán ejercer la **supervisión ordinaria**; sus diferencias administrativas y el encaje con los roles existentes de M2 deben auditarse.
- No se agregarán etiquetas de parentesco (madre, padre, tío, etc.) para decidir destinatarios de alertas durante el MVP.
- Pendiente: revocación/inactividad de un adulto, cuentas ya existentes con un tutor, familias con imposibilidad de incorporar un segundo adulto, estado de comunicación y posibilidad de pedir ayuda durante una suspensión.

### R-02 — Mensajería familiar limitada por relación de tutela

- Permitir chats individuales `CHILD ↔ ADULT` **únicamente** si el adulto es tutor activo de ese menor específico. Ser tutor de otro niño, o simplemente ADULT, no habilita el chat.
- No se exige una solicitud de contacto CHILD↔CHILD para comunicarse con el tutor propio; la autorización proviene de Families.
- Mantener `CHILD ↔ CHILD` conforme a Contacts. Mensajería general `ADULT ↔ ADULT`, chats niño↔adulto ajeno y grupos quedan fuera del MVP.
- El chat familiar debe conservar las garantías aplicables de M4: autorización actual, aislamiento del historial, cifrado de contenido, persistencia, idempotencia y realtime.
- **Limitación actual:** M4 vincula `Conversation` a `ContactPair` CHILD↔CHILD. La representación de conversaciones familiares, historial y revocaciones exige diseño y pruebas nuevos; no se resuelve cambiando sólo una comprobación de roles.

### R-03 — Supervisión cruzada

- Cada adulto con permiso activo de supervisión sobre un menor podrá consultar los chats CHILD↔CHILD de ese menor y los chats individuales CHILD↔ADULT que ese menor mantenga con cualquiera de sus propios tutores.
- La supervisión cruzada confiere acceso de lectura/autorización de consulta, **no** capacidad para suplantar participantes ni enviar mensajes en su nombre.
- El menor y los adultos deben conocer que los chats familiares **no son confidenciales frente al otro tutor autorizado**.
- El acceso funcional al historial/panel se definirá en el milestone de Supervision; el momento exacto de implementación del contrato de autorización es una dependencia abierta.

### R-04 — Alertas graves y límite de protección familiar

- Las detecciones suficientemente claras de posible abuso sexual, violencia física grave, autolesión o amenaza grave recibida **deben activar una alerta prioritaria sin requerir recurrencia**.
- Para el alcance ACADÉMICO del MVP, el destinatario previsto son **todos los adultos autorizados del menor** (con un mínimo de dos), sin inferir parentescos ni intentar identificar automáticamente a un adulto implicado.
- La notificación externa no debe reproducir el texto íntegro ni datos personales sensibles. «Alerta generada», «intento de entrega», «entregada» y «leída» son estados distintos.
- **Limitación importante, aceptada para el alcance académico pero NO resuelta desde la protección infantil:** un tutor implicado en violencia familiar podría recibir la alerta o leer el relato mediante supervisión cruzada. Dos cuentas no garantizan un destinatario seguro. No se debe presentar el MVP como protector de la confidencialidad frente a tutores implicados ni probar esta ruta con menores reales antes de una revisión específica de seguridad y protección infantil.
- No se implementará durante el MVP selección automática de familiares seguros, contacto escolar/tercero árbitro ni derivación a servicios externos. Quedan como hipótesis post-MVP sujetas a revisión de privacidad, responsabilidad y operación.

### R-05 — Pedido de ayuda con información personal protegida

- Si un mensaje destinado a **otro menor** combina una petición/relato de peligro suficientemente reconocible con información personal cuya divulgación estaría prohibida, no se entrega el texto original al destinatario infantil. Se conserva una señal prioritaria y se inicia el circuito de alerta para los adultos autorizados.
- La comunicación directa `CHILD ↔ ADULT` con un tutor propio podrá utilizarse para pedir ayuda y aportar los datos necesarios, sujeta a su política específica de acceso y moderación.
- No se presupone que M5 ya puede entregar alertas ni que existe hoy un chat con adultos: son capacidades pendientes de implementación.
- Una solicitud de ayuda SIN información prohibida no queda automáticamente bloqueada; puede entregarse con señal y alerta prioritaria según la regla aplicable.
- La aplicación debe informar verazmente si el mensaje infantil NO se entregó y el estado real de aviso a adultos, sin afirmar que alguien ya recibió o leyó una alerta inexistente.

---

## 3. Roadmap de trabajo propuesto (numeración posterior a M4 provisional)

| Etapa | Objetivo y límite | Dependencias principales | Estado |
|---|---|---|---|
| **M4.5 — Family Messaging & Dual Guardianship** | Extensión de Families para doble tutela/activación; mensajería CHILD↔tutor propio; diseño de permisos de supervisión cruzada. **Nombre y punto exacto de entrega de supervisión todavía no cerrados**. | M1–M4, revisión real de M2/M3/M4. | PROPUESTO; funcionalidades acordadas, diseño no iniciado. |
| **M5 — Moderation** | Evaluación preventiva mediante reglas, resultado de entrega, señales ordinarias/prioritarias y manejo de contenido sensible. No IA en MVP. | Chat entre menores; política diferenciada para chat familiar; contratos de señales/alertas. | Diseño funcional avanzado; faltan decisiones técnicas y reglas. |
| **M6 — Risk Engine** | Correlación y evaluación de señales de moderación, recurrencia y severidad; no duplicar el motor lingüístico de M5. | Contrato de señales M5. | Pendiente. |
| **M7 — Alerts & Notifications** | Persistencia, destinatarios, entrega y estados de alertas; prioritarias sin recurrencia. | Families, señales prioritarias M5 y ordinarias M6. | Pendiente. |
| **M8 — Supervision** | Servicios, permisos y panel de lectura/gestión de conversaciones y alertas para los tutores del menor; supervisión cruzada. | Families, Messaging familiar, Alerts. | Pendiente. |
| **M9 — Devices** | Sólo capacidades necesarias para Web/Mobile, sesiones y eventual entrega de notificaciones. | Cuentas, notificaciones. | Pendiente; alcance por confirmar. |
| **M10 — Audit & Security** | Auditoría transversal, permisos, secretos, revisión de protección infantil y consolidación de seguridad. La auditoría mínima exigida por fases previas NO debe postergarse si una nueva operación sensible la necesita. | Todos los módulos anteriores. | Pendiente. |
| **M11 — MVP Integration & Release** | Integración backend/Web/Mobile, E2E, estabilidad, documentación y defensa académica. | Módulos MVP efectivamente aceptados. | Pendiente. |

**Dependencia de seguridad y activación:** el hecho de que M5 detecte una señal prioritaria no significa que un adulto haya sido avisado. Hasta que el mecanismo real de alertas M7 y el control de acceso estén implementados y validados, ese circuito será de prueba con datos sintéticos. No habilitar la solución para menores reales por una mera secuencia de milestones técnicos.

### Fuera del MVP o sujeto a reevaluación

Mensajería general entre adultos, grupos, audios/media, moderación por IA, Elastic/Kibana, coordinación de encuentros dentro de la plataforma, etiquetas de parentesco para enrutamiento automático, mediadores escolares/terceros, protección automática frente a adultos implicados y derivación autónoma a organismos externos.

---

## 4. Bucketlist transversal

### Producto / Web / Mobile

- [ ] Flujo de alta de familia, menor y segundo adulto con aceptación e indicación de cuenta aún no habilitada.
- [ ] Chat infantil y chat familiar con permisos consistentes entre backend, Web y Mobile.
- [ ] Señalización clara de la supervisión cruzada a los usuarios adultos y al menor, adecuada a su edad.
- [ ] Experiencia de mensajes bloqueados, observados y comunicación de ayuda sin promesas falsas de entrega de alertas.
- [ ] Panel de supervisión y consulta de alertas para ambos adultos.
- [ ] Revisar dependencias y compatibilidad de Expo/React Native.

### Operación y seguridad

- [ ] Mantener la VPS de staging y sus controles existentes; no asumir que es producción pública.
- [ ] Definir dominio, TLS, backups/recuperación, custodia de KEK, controles de acceso y operación final.
- [ ] Ensayar fallos de Redis, PostgreSQL, WebSocket, notificaciones, revocación de tutela y duplicados de solicitudes.
- [ ] Revisar expresamente riesgos de la supervisión cruzada y las alertas familiares antes de pruebas con menores reales.
- [ ] Documentar y validar cada incremento; no editar el tag `m4-messaging-v1.0` ni reescribir retroactivamente su as-built.

---

## 5. Próximo punto de decisión (NO implementado)

1. Auditar las restricciones reales de `GuardianRelationship` y demás modelos de M2, y cómo se aplican hoy en M3/M4: no deducir que el contrato actual admite exactamente la nueva política.
2. Congelar la ubicación de la extensión familiar y el alcance exacto de la supervisión cruzada por milestone.
3. Definir el comportamiento de habilitación/suspensión del chat ante pérdida del segundo tutor, incluyendo una vía de ayuda.
4. Consolidar el contrato de M5 descrito en `docs/m5-moderation.md` y sus criterios de seguridad pendientes.
5. Fijar una puerta de validación de protección infantil y alertas efectivas antes de usar datos o cuentas de menores reales.

**Estado de cierre de este documento:** decisiones funcionales registradas y backlog trazable. Ninguna de las funcionalidades post-M4 aquí descritas se considera implementada, validada ni desplegada por la sola existencia de este documento.
