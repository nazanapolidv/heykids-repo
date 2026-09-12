# M4 — Messaging 1:1
## Documento de decisiones de diseño

**Proyecto:** HeyKids!  
**Milestone:** M4 — Messaging 1:1  
**Estado:** ALCANCE FUNCIONAL CERRADO — diseño técnico en curso — implementación no iniciada  
**Fecha de definición inicial:** 12/09/2026  
**Base:** M1 — Backend Foundation & Accounts, M2 — Families, M2.5 — Integration y M3 — Contacts & Authorization cerrados  
**Rama de trabajo prevista:** `feat/m4-messaging`

**Carácter:** Documento canónico y evolutivo de diseño de M4. Las decisiones confirmadas aquí constituyen el contrato de trabajo del milestone. Los aspectos marcados como **PROPUESTO** o **PENDIENTE DE DEFINICIÓN / INVESTIGACIÓN** no deben consolidarse en código como decisiones definitivas hasta ser discutidos y documentados.

---

# 1. Objetivo del documento

Este documento consolida las decisiones funcionales y técnicas tomadas para **M4 — Messaging 1:1** antes de comenzar su implementación.

M4 constituye la primera etapa en la que HeyKids! permitirá comunicación real entre menores. Los milestones anteriores ya resolvieron:

```text
M1 — Accounts
¿Quién es el usuario?
        ↓
M2 — Families
¿Quién es responsable de quién?
        ↓
M3 — Contacts & Authorization
¿Estos dos menores están autorizados a comunicarse?
        ↓
M4 — Messaging 1:1
¿Cómo se comunican de forma segura?
```

El propósito de M4 es construir el núcleo de mensajería privada de texto entre dos usuarios `CHILD`, preservando las reglas de autorización, privacidad, trazabilidad y seguridad ya establecidas.

---

# 2. Fuente funcional y técnica

M4 se apoya en cuatro bases principales:

## 2.1. Manifiesto del Proyecto de Tesis

El Manifiesto establece, entre otros principios:

- los menores son los usuarios principales de la comunicación;
- la comunicación debe limitarse a relaciones previamente autorizadas;
- los tutores deben poder supervisar posteriormente la actividad;
- la plataforma debe mantener persistencia y trazabilidad;
- la seguridad debe ser una propiedad estructural del sistema;
- el modelo de cifrado debe permitir protección de datos y acceso supervisado legítimo.

## 2.2. M1 — Backend Foundation & Accounts

M1 dejó disponibles:

```text
User
ADULT / CHILD
JWT
autenticación Web
autenticación Mobile
PostgreSQL
Redis
ASGI / Uvicorn
Docker / Docker Compose
```

`accounts` continúa siendo propietario de identidad, autenticación y estado de cuenta.

## 2.3. M2 — Families

M2 dejó disponibles las reglas de:

```text
Family
FamilyMembership
GuardianRelationship
PRIMARY / SECONDARY
aislamiento familiar
elegibilidad de tutela
```

`families` continúa siendo propietario de pertenencia familiar y relaciones de tutela.

## 2.4. M3 — Contacts & Authorization

M3 dejó disponibles:

```python
can_communicate(child_a, child_b) -> bool
```

y:

```python
authorization_transaction()
```

Además estableció la invariante obligatoria para M4:

> **Ningún mensaje puede persistirse ni entregarse si Contacts no autoriza la comunicación en ese instante.**

`contacts` continúa siendo propietario de la autorización social entre menores.

`messaging` debe consumir esa autorización y no duplicar sus reglas.

---

# 3. Objetivo de M4

M4 implementará el núcleo de **mensajería privada 1:1 de texto** entre dos usuarios `CHILD` con autorización vigente de Contacts.

La definición funcional del milestone es:

> Permitir que dos menores previamente autorizados intercambien mensajes de texto 1:1, con persistencia en PostgreSQL, historial recuperable y entrega en tiempo real, garantizando que ningún mensaje pueda almacenarse ni entregarse cuando la autorización de Contacts no sea válida.

M4 debe funcionar correctamente tanto cuando ambos participantes están conectados como cuando uno de ellos se encuentra temporalmente offline.

---

# 4. Alcance confirmado

## 4.1. Tipo de comunicación

M4 incluye exclusivamente:

```text
CHILD ↔ CHILD
1:1
texto
```

No se habilita comunicación entre usuarios que no posean autorización vigente.

## 4.2. Autorización por mensaje

La existencia de una conversación no constituye autorización permanente.

Cada nuevo mensaje debe comprobar que la comunicación continúa autorizada.

La regla es:

```text
Conversation existente
        ≠
permiso permanente para enviar
```

Antes de persistir un mensaje:

```text
sender
  ↓
autorización actual de Contacts
  ↓
validación
  ↓
persistencia
```

## 4.3. Persistencia

PostgreSQL será la fuente de verdad de los mensajes.

Redis y WebSocket no reemplazan la persistencia.

Conceptualmente:

```text
PostgreSQL = verdad persistente
Redis      = infraestructura realtime/efímera
WebSocket  = canal realtime
```

La existencia de un mensaje debe depender de su persistencia exitosa en PostgreSQL.

## 4.4. Tiempo real

M4 incluirá entrega en tiempo real mediante WebSocket.

El objetivo es permitir:

```text
CHILD A envía
        ↓
backend autoriza y persiste
        ↓
CHILD A recibe ACK
        ↓
CHILD B recibe evento realtime si está conectado
```

La tecnología concreta para WebSocket se definirá durante el diseño técnico.

## 4.5. Historial

Los participantes podrán recuperar su historial persistido.

El historial deberá:

- estar restringido exclusivamente a participantes autorizados para consultarlo;
- utilizar paginación;
- mantener orden estable;
- soportar recuperación después de períodos offline;
- preservar mensajes previamente enviados aunque luego cambie el estado de autorización.

## 4.6. Receptor offline

M4 no requiere una cola persistente adicional para un usuario desconectado.

Si el receptor está offline:

```text
mensaje autorizado
        ↓
persistencia PostgreSQL
        ↓
sin entrega WebSocket
        ↓
receptor vuelve
        ↓
recupera historial
```

Las push notifications pertenecen a otro módulo/milestone.

## 4.7. ACK técnico

M4 incluirá una confirmación técnica de aceptación del mensaje.

Ejemplo conceptual:

```text
CLIENT
message.send
client_message_id = X

SERVER
message.accepted
message_id = Y
client_message_id = X
created_at = ...
```

El ACK significa:

> El servidor autorizó, validó y persistió correctamente el mensaje.

No significa:

```text
entregado al dispositivo
leído
visto
```

Los read receipts quedan fuera de M4.

## 4.8. Idempotencia

Los reintentos del cliente no deben producir mensajes duplicados.

M4 deberá incorporar un identificador de mensaje generado por el cliente, conceptualmente:

```text
client_message_id
```

y una restricción/idempotencia que permita reconocer un reintento del mismo envío.

La forma exacta del constraint se definirá junto con el modelo `Message`.

## 4.9. Historial luego de bloqueo o revocación

Una revocación o bloqueo impide nuevos mensajes, pero no elimina el historial previo.

Regla confirmada:

```text
historial previo
        ↓
se conserva

autorización revocada/bloqueada
        ↓
no se aceptan nuevos mensajes
```

## 4.10. Edición y borrado

M4 no implementará:

```text
DELETE Message
editar Message
mensajes temporales
```

Los mensajes aceptados se conservarán como registros históricos.

## 4.11. Web y Mobile

Web y Mobile consumirán el mismo contrato de dominio y backend.

El cierre de **M4 Core** no dependerá de que toda la interfaz visual de chat se encuentre terminada.

La integración visual completa podrá realizarse en paralelo o en una etapa de integración posterior sin modificar el contrato de Messaging.

---

# 5. Fuera de alcance de M4

Quedan explícitamente fuera de M4:

```text
grupos
audios
imágenes
archivos
stickers
llamadas
videollamadas

Risk Engine
clasificación verde / amarillo / rojo
alertas a tutores
intervención educativa previa al envío
moderación de imágenes

push notifications

typing indicators
presencia online/offline
última conexión
reacciones
replies
forwarding

edición de mensajes
borrado de mensajes
mensajes temporales
read receipts / visto

búsqueda dentro del chat

dashboard parental
API final de supervisión parental
exportación de evidencia

CHILD ↔ adulto autorizado
```

Estas exclusiones no implican que el modelo de M4 pueda ignorar futuras integraciones.

Messaging debe quedar diseñado para que Risk, Alerts, Supervision, Notifications y Audit puedan incorporarse posteriormente sin romper el contrato principal.

---

# 6. Principios de diseño confirmados

M4 adopta los siguientes principios:

1. **Fail-closed.** Ante duda de autorización, el mensaje no se acepta.
2. **Contacts autoriza; Messaging comunica.**
3. **Autorización actual por envío.** La conversación no otorga autorización permanente.
4. **PostgreSQL como fuente de verdad.**
5. **Realtime después de persistencia.**
6. **Sin creación directa de Message desde transportes.** Toda creación debe pasar por el dominio/service de Messaging.
7. **Idempotencia.** Los reintentos de red no deben duplicar mensajes.
8. **Trazabilidad.** No se realiza hard delete de mensajes mediante el flujo normal de M4.
9. **Privacidad.** El contenido de los mensajes no debe aparecer en logs.
10. **Separación de responsabilidades.** Messaging no implementa reglas propias de Contacts, Families, Risk o Supervision.
11. **Diseño extensible.** El flujo debe permitir insertar posteriormente Risk Engine antes de la persistencia/entrega.
12. **Acceso mínimo.** Solo participantes válidos pueden consultar conversaciones e historial.
13. **Seguridad transaccional.** No debe existir una ventana en la que la autorización pueda invalidarse entre el chequeo y la persistencia.

---

# 7. Frontera obligatoria con Contacts

## 7.1. Regla heredada

M3 dejó explícitamente establecido:

```text
authorization_transaction
→ releer / validar autorización
→ persistir Message
→ commit
```

o un mecanismo equivalente probado.

`can_communicate()` es de solo lectura y por sí sola no protege contra TOCTOU.

## 7.2. Riesgo TOCTOU

Flujo incorrecto:

```text
T1                          T2

can_communicate = true

                            block/revoke
                            COMMIT

INSERT Message
COMMIT
```

Ese flujo podría persistir un mensaje después de invalidarse la comunicación.

M4 debe impedirlo.

## 7.3. Estado actual

**CONFIRMADO:**

- autorización y persistencia deben compartir una frontera transaccional segura;
- los cambios que invaliden comunicación deben respetar el mismo contrato de exclusión.

**PENDIENTE DE DISEÑO TÉCNICO:**

- utilizar directamente `authorization_transaction()` como compuerta inicial;
- evolucionar a locks más granulares;
- determinar todas las operaciones de Accounts/Families/Contacts capaces de invalidar autorización;
- definir y probar el orden de locking.

El advisory lock global preparado en M3 es una base segura inicial, pero no se considera todavía la granularidad final de producción.

---

# 8. Modelo criptográfico

## 8.1. Decisión conceptual confirmada

HeyKids! **no utilizará E2EE tradicional** para M4.

El proyecto adopta un modelo:

> **cifrado cliente-servidor con acceso supervisado**

La razón funcional es que HeyKids! requiere que el backend pueda procesar legítimamente el contenido para capacidades futuras como:

```text
Risk Engine
moderación
supervisión parental
auditoría
investigación de abuso
procedimientos autorizados
```

Un E2EE tradicional donde el servidor nunca puede acceder al plaintext sería incompatible con estas capacidades.

## 8.2. Objetivos del cifrado

El modelo debe contemplar:

```text
cifrado en tránsito
+
cifrado en almacenamiento
+
cifrado a nivel aplicación
+
acceso controlado y auditable
```

El acceso del backend al contenido no implica permitir lectura administrativa arbitraria.

## 8.3. Principio de acceso supervisado

Conceptualmente:

```text
PostgreSQL
payload cifrado
    ↓
servicio autorizado
    ↓
control de permisos
    ↓
descifrado
    ↓
uso legítimo
    ↓
auditoría
```

No se considera aceptable como diseño:

```text
administrador
    ↓
abre PostgreSQL
    ↓
lee conversaciones
```

## 8.4. Pendientes criptográficos

Antes de cerrar el modelo definitivo de `Message` deberán definirse:

```text
[ ] algoritmo de cifrado
[ ] librería criptográfica
[ ] esquema de claves
[ ] ubicación de claves
[ ] separación entre claves y base de datos
[ ] rotación de claves
[ ] versionado criptográfico
[ ] qué metadata permanece sin cifrar
[ ] estrategia de migración entre versiones
[ ] recuperación ante cambio de claves
[ ] auditoría de accesos sensibles
[ ] integración futura con Risk Engine
```

No se seleccionará una solución criptográfica únicamente por conveniencia de implementación.

---

# 9. Flujo lógico de envío

Flujo confirmado a nivel conceptual:

```text
CHILD sender
    ↓
mensaje
    ↓
autenticación
    ↓
validación de payload
    ↓
autorización Contacts
    ↓
[punto futuro Risk Engine]
    ↓
protección/cifrado de contenido
    ↓
persistencia Message
    ↓
COMMIT
    ↓
ACK sender
    ↓
publicación realtime
    ↓
receptor conectado
```

El orden exacto entre cifrado, persistencia y publicación se cerrará durante el diseño técnico, preservando siempre que:

```text
no persistido
        =
no aceptado
```

y:

```text
no autorizado
        =
no persistido
        =
no entregado
```

---

# 10. Frontera futura con Risk Engine

Risk Engine queda fuera de M4, pero M4 debe dejar un único punto de entrada de dominio para el envío.

Objetivo:

```python
send_message(...)
```

No se permitirá que una view o consumer WebSocket persista mensajes directamente.

Flujo M4:

```text
send_message
→ authorization
→ validation
→ encrypt/protect
→ persist
→ publish
```

Flujo futuro:

```text
send_message
→ authorization
→ validation
→ Risk Engine
    ├── ALLOW → encrypt/protect → persist → publish
    └── BLOCK → Risk/Audit event → no Message entregado
```

La incorporación futura de Risk Engine no debe requerir reescribir los clientes Web/Mobile ni la estructura fundamental del transporte.

---

# 11. Frontera futura con Supervision

La supervisión parental completa queda fuera de M4.

M4 será responsable de:

```text
crear mensajes
preservar mensajes
mantener metadata suficiente
mantener relaciones de autoría
mantener contexto de conversación
```

`supervision` será responsable posteriormente de:

```text
quién puede consultar actividad del menor
qué mensajes puede observar
cómo se presentan
qué acciones se auditan
```

M4 no debe incorporar permisos parentales ad-hoc dentro de endpoints infantiles.

---

# 12. Frontera futura con Audit

M4 no implementará todavía el módulo final de auditoría.

Sin embargo, el diseño deberá permitir registrar posteriormente eventos como:

```text
MESSAGE_SENT
MESSAGE_BLOCKED_BY_AUTHORIZATION
MESSAGE_BLOCKED_BY_RISK
MESSAGE_CONTENT_ACCESSED
```

Especialmente los accesos extraordinarios a contenido descifrado deberán ser trazables.

---

# 13. Conversation — estado de diseño

`Conversation` forma parte de M4, pero su modelo todavía no está cerrado.

## Alternativas principales

### Opción A

```text
Conversation
    ↓
ContactPair
```

Esto representa una única conversación lógica permanente para el par de menores.

### Opción B

```text
Conversation
    ↓
ContactRelationship
```

Esto representa una conversación ligada a un ciclo concreto de autorización.

Ejemplo:

```text
Relationship #1 ACTIVE
        ↓
Conversation #1

Relationship #1 REVOKED

nueva aprobación
        ↓
Relationship #2 ACTIVE
        ↓
Conversation #2
```

## Estado

**PENDIENTE DE DEFINICIÓN.**

Debe resolverse:

- qué ocurre con Conversation al bloquear;
- qué ocurre al desbloquear;
- qué ocurre al revocar;
- qué ocurre si el contacto vuelve a autorizarse;
- si el historial previo aparece unido o segmentado;
- relación con trazabilidad y supervisión.

Esta decisión debe cerrarse antes de implementar los modelos.

---

# 14. Message — estado de diseño

El modelo definitivo todavía no está cerrado.

Conceptualmente se espera que contenga al menos:

```text
Message
├── id
├── conversation
├── sender
├── client_message_id
├── protected/encrypted payload
├── encryption_version
├── created_at
└── metadata mínima necesaria
```

## Decisiones ya confirmadas

- `sender` debe ser participante de la conversación;
- `created_at` debe ser definido por el servidor;
- `client_message_id` soportará idempotencia;
- el cuerpo no debe persistirse en texto plano si se adopta cifrado de aplicación;
- no hay edición ni borrado funcional en M4.

## Pendiente

```text
[ ] PK concreta
[ ] constraints
[ ] longitud máxima
[ ] normalización de texto
[ ] manejo de mensajes vacíos
[ ] whitespace
[ ] formato de client_message_id
[ ] constraint de idempotencia
[ ] estructura del payload cifrado
[ ] metadata visible
[ ] ordenamiento
[ ] índices
```

---

# 15. REST API — estado de diseño

M4 requerirá una API REST para operaciones no realtime y recuperación de estado.

Operaciones conceptuales:

```text
listar conversaciones
obtener conversación
obtener historial paginado
```

Puede existir una operación para crear/asegurar una conversación dependiendo de la decisión final sobre `Conversation`.

## Confirmado

- autenticación obligatoria;
- acceso únicamente del participante correspondiente;
- fail-closed;
- paginación;
- respuestas que no revelen conversaciones ajenas;
- contenido sensible no cacheable en clientes/proxies intermedios.

## Pendiente

```text
[ ] paths definitivos
[ ] serializers
[ ] forma de paginación
[ ] cursor vs offset
[ ] límites
[ ] códigos de error
[ ] contrato exacto de creación/ensure Conversation
```

---

# 16. WebSocket — estado de diseño

M4 incluirá WebSocket para realtime.

## Confirmado funcionalmente

Debe permitir:

```text
conexión autenticada
envío de mensaje
ACK técnico
recepción realtime
errores controlados
desconexión/reconexión
```

## Pendiente de investigación/definición

```text
[ ] framework/librería concreta
[ ] compatibilidad con Django/ASGI actuales
[ ] integración con Redis
[ ] autenticación WebSocket
[ ] handshake
[ ] expiración de JWT
[ ] refresh/reconexión
[ ] estructura de grupos/canales
[ ] eventos cliente → servidor
[ ] eventos servidor → cliente
[ ] códigos de error
[ ] límites por conexión
[ ] heartbeat/ping-pong si corresponde
```

No se colocarán JWT sensibles en URLs sin evaluar previamente implicancias de seguridad y logging.

---

# 17. Redis

Redis ya forma parte de la infraestructura del proyecto.

En M4 podrá utilizarse para capacidades realtime/efímeras, pero no será fuente de verdad de mensajes.

Principio:

```text
si Redis se pierde
    ↓
los mensajes persistidos siguen existiendo
```

La tecnología concreta de channel layer o distribución realtime queda pendiente de investigación.

---

# 18. Seguridad y privacidad

M4 debe incorporar desde el inicio:

```text
[CONFIRMADO]
autenticación REST
autenticación WebSocket
autorización CHILD
autorización Contacts por envío
aislamiento por participante
fail-closed
anti-enumeración
validación estricta de payload
timestamps server-side
idempotencia
protección contra duplicados
no loguear body/plaintext
historial restringido
rate limiting
concurrencia
```

Queda pendiente definir:

```text
límites concretos
rate limits concretos
política de conexión WebSocket
payload máximo
algoritmo de cifrado
auditoría de descifrado
```

---

# 19. Rate limiting

Rate limiting forma parte del alcance de seguridad de M4.

Debe contemplar al menos:

```text
envío de mensajes
consultas de historial
apertura/reintento de conexiones
eventos WebSocket inválidos
```

Los valores exactos no están definidos.

No se copiarán automáticamente los límites de Contacts: Messaging tiene un patrón de tráfico diferente.

---

# 20. Offline y reconexión

M4 deberá soportar:

```text
receptor conectado
→ realtime

receptor desconectado
→ persistencia

receptor vuelve
→ historial/catch-up
```

No se implementarán en M4:

```text
delivery receipts
read receipts
push notification
cola persistente por dispositivo
```

---

# 21. Errores y privacidad

La política detallada se definirá junto con API/WS.

Principios:

- un usuario no debe poder inferir conversaciones ajenas;
- IDs válidos pero fuera de scope deben manejarse con política fail-closed;
- los errores del dominio no deben filtrar información sensible;
- el contenido del mensaje no debe aparecer en errores;
- errores criptográficos no deben exponer secretos;
- errores internos no deben enviar trazas al cliente.

---

# 22. Concurrencia

M4 requerirá una suite de concurrencia específica.

Casos mínimos a estudiar:

```text
envío vs bloqueo
envío vs revocación
envío vs cambio de elegibilidad familiar
dos envíos simultáneos
retry simultáneo con mismo client_message_id
dos conexiones del mismo CHILD
dos participantes enviando simultáneamente
reautorización vs envío
```

La matriz definitiva se cerrará después del modelo de Conversation/Message y del protocolo de locking.

---

# 23. Estrategia Git

M4 se desarrollará en una rama específica creada desde `main` actualizado.

Rama acordada:

```text
feat/m4-messaging
```

Flujo:

```text
main limpio y actualizado
        ↓
feat/m4-messaging
        ↓
diseño + implementación + tests
        ↓
integración de cambios recientes de main si fuera necesario
        ↓
regresión
        ↓
staging
        ↓
documentación final
        ↓
merge a main
```

No se trabajará directamente sobre `main`.

Los commits seguirán Conventional Commits en español.

Ejemplos orientativos:

```text
docs: iniciar diseño de M4 messaging
feat: implementar modelo base de messaging
feat: implementar envío transaccional de mensajes
feat: implementar historial de conversaciones
feat: implementar realtime de messaging
test: reforzar concurrencia de messaging
docs: consolidar cierre de M4 messaging
merge: integrar M4 messaging con main
```

---

# 24. Secuencia prevista de trabajo

La secuencia inicial propuesta es:

```text
M4.0  Alcance
M4.1  Conversation lifecycle
M4.2  Message model
M4.3  Arquitectura criptográfica
M4.4  Autorización transaccional / locking
M4.5  REST contract
M4.6  WebSocket / realtime contract
M4.7  Autenticación WebSocket
M4.8  Redis / realtime infrastructure
M4.9  Services / selectors
M4.10 Rate limiting / privacy
M4.11 Tests / concurrency
M4.12 Smoke local
M4.13 Regresión integrada
M4.14 Deploy staging
M4.15 Smoke realtime remoto
M4.16 Reboot / persistencia
M4.17 Consolidación documental
M4.18 Merge a main
```

La numeración podrá ajustarse a medida que el diseño se cierre.

---

# 25. Definition of Done preliminar

M4 no se considerará cerrado hasta completar o justificar explícitamente:

```text
[x] alcance funcional de M4 cerrado

[ ] lifecycle de Conversation cerrado
[ ] modelo Conversation implementado
[ ] modelo Message cerrado
[ ] modelo Message implementado
[ ] constraints DB
[ ] migraciones

[ ] arquitectura criptográfica definida
[ ] cifrado persistente implementado
[ ] versionado criptográfico
[ ] gestión segura de claves

[ ] autorización M3 integrada por envío
[ ] autorización + persistencia atómicas
[ ] protección TOCTOU probada

[ ] retry idempotente
[ ] historial paginado
[ ] aislamiento entre conversaciones
[ ] bloqueo impide nuevos mensajes
[ ] revocación impide nuevos mensajes
[ ] inelegibilidad impide nuevos mensajes
[ ] historial previo permanece

[ ] REST API
[ ] WebSocket autenticado
[ ] ACK técnico al emisor
[ ] realtime al receptor conectado
[ ] receptor offline soportado
[ ] reconexión/catch-up

[ ] rate limiting
[ ] payload validation
[ ] privacidad / anti-enumeración
[ ] no logging de contenido

[ ] tests Models
[ ] tests Selectors
[ ] tests Services
[ ] tests REST
[ ] tests WebSocket
[ ] tests Crypto
[ ] tests Concurrency

[ ] regresión Accounts
[ ] regresión Families
[ ] regresión Contacts
[ ] regresión backend completa
[ ] Web lint/build
[ ] Mobile lint/tsc
[ ] Expo Doctor

[ ] smoke local REST
[ ] smoke local WebSocket
[ ] prueba offline/reconexión

[ ] backup PostgreSQL pre-M4 staging
[ ] migraciones staging
[ ] deploy controlado
[ ] health staging
[ ] smoke realtime remoto
[ ] reboot VPS
[ ] recuperación automática
[ ] persistencia post-reboot

[ ] documentación final consolidada
[ ] merge final feat/m4-messaging → main
[ ] staging alineado con main
```

---

# 26. Decisiones confirmadas

A la fecha de definición inicial:

```text
M4 Core
────────────────────────────────────────────────────
CHILD ↔ CHILD                         CONFIRMADO
1:1                                   CONFIRMADO
texto                                 CONFIRMADO
PostgreSQL fuente de verdad           CONFIRMADO
WebSocket realtime                    CONFIRMADO
historial persistente                 CONFIRMADO
offline mediante historial            CONFIRMADO
ACK técnico                           CONFIRMADO
idempotencia                          CONFIRMADO
autorización por cada envío           CONFIRMADO
fail-closed                           CONFIRMADO
sin edición                           CONFIRMADO
sin borrado                           CONFIRMADO
historial tras block/revoke           CONFIRMADO
UI completa no bloquea M4 Core        CONFIRMADO

Seguridad
────────────────────────────────────────────────────
no E2EE tradicional                   CONFIRMADO
cifrado cliente-servidor supervisado  CONFIRMADO
cifrado en tránsito                   CONFIRMADO
cifrado persistente/aplicación        CONFIRMADO
backend con acceso legítimo controlado CONFIRMADO
no plaintext en logs                  CONFIRMADO

Fuera de M4
────────────────────────────────────────────────────
Risk Engine                           FUERA
Alerts                                FUERA
Supervision UI/API final              FUERA
Push                                  FUERA
Audio                                 FUERA
Images                                FUERA
Groups                                FUERA
Read receipts                         FUERA
Adulto autorizado ↔ CHILD             FUERA
```

---

# 27. Pendientes de definición

Antes de comenzar la implementación completa deben cerrarse:

```text
[ ] Conversation ↔ ContactPair o ContactRelationship
[ ] lifecycle de Conversation
[ ] comportamiento ante reautorización
[ ] modelo físico Message
[ ] longitud máxima de texto
[ ] constraint de idempotencia
[ ] algoritmo criptográfico
[ ] estrategia de claves
[ ] versionado criptográfico
[ ] metadata cifrada/no cifrada
[ ] protocolo de locking
[ ] tecnología realtime concreta
[ ] autenticación WebSocket
[ ] contrato REST
[ ] contrato WebSocket
[ ] paginación
[ ] rate limits
[ ] matriz de concurrencia
```

Estos puntos no son blockers del documento inicial, pero sí deben resolverse antes de consolidar las partes correspondientes en código.

---

# 28. Estado actual de M4

Estado al 12/09/2026:

```text
M4.0 Alcance funcional                CERRADO
M4.1 Conversation lifecycle           PENDIENTE
M4.2 Message model                    PENDIENTE
M4.3 Arquitectura criptográfica       PENDIENTE
M4.4 Autorización / locking           PENDIENTE
M4.5 REST                             PENDIENTE
M4.6 WebSocket                        PENDIENTE
M4.7 Realtime / Redis                 PENDIENTE
M4.8 Seguridad / throttling           PENDIENTE
M4.9 Tests / concurrencia             PENDIENTE
M4.10 Implementación                  NO INICIADA
M4.11 Staging                         NO INICIADO
M4.12 Cierre                          NO INICIADO
```

Resultado actual:

> **M4 tiene su alcance funcional cerrado y está preparado para continuar con el diseño del ciclo de vida de `Conversation`.**

La siguiente decisión técnica es determinar si `Conversation` pertenece al `ContactPair` o a cada `ContactRelationship`, y definir qué ocurre ante bloqueo, revocación y posterior reautorización.

---

# 29. Regla de actualización del documento

Este archivo es evolutivo.

Durante M4:

- una decisión confirmada debe actualizarse aquí;
- una hipótesis no debe presentarse como implementación real;
- los resultados de tests deberán registrarse con evidencia;
- los números finales de tests se incorporarán únicamente cuando hayan sido ejecutados;
- los commits y hashes se documentarán después de existir;
- staging se documentará después de validarse;
- los pendientes deberán transformarse en decisiones o quedar explícitamente fuera de alcance.

Al cierre del milestone, este documento deberá pasar de:

```text
ALCANCE FUNCIONAL CERRADO
DISEÑO TÉCNICO EN CURSO
IMPLEMENTACIÓN NO INICIADA
```

a:

```text
CERRADO
IMPLEMENTADO
VALIDADO
DOCUMENTADO
INTEGRADO A main
```
