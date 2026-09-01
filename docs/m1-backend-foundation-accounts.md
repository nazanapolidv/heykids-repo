# M1 — Backend Foundation & Accounts

## 1. Objetivo del milestone

El objetivo de este primer milestone fue establecer la base técnica del backend de HeyKids y desarrollar el módulo `accounts`, responsable de la identidad, autenticación y gestión inicial de cuentas adultas e infantiles.

Durante esta etapa se buscó construir una base segura y extensible sobre la cual puedan integrarse posteriormente los demás módulos del sistema, manteniendo la arquitectura de monolito modular definida para el proyecto.

En particular, M1 contempló:

- la configuración inicial del backend con Django y Django REST Framework;
- la integración con PostgreSQL y Redis;
- la definición de un modelo de usuario personalizado;
- la diferenciación entre cuentas `ADULT` y `CHILD`;
- la autenticación adulta mediante email y contraseña;
- la autenticación infantil mediante alias y PIN;
- la emisión y renovación de sesiones mediante JWT;
- la separación de los mecanismos de sesión para clientes Web y Mobile;
- la implementación de controles de seguridad asociados a CSRF, CORS, bloqueo de credenciales y autorización;
- la preparación de permisos específicos según el tipo de usuario;
- la incorporación de pruebas automatizadas para validar el comportamiento funcional y de seguridad del módulo.

El alcance de este milestone se limitó deliberadamente a la infraestructura base y al dominio de cuentas. Las relaciones familiares, autorización de tutores, creación de cuentas infantiles desde una familia y recuperación de PIN por parte de un adulto quedan fuera de M1 y serán abordadas en milestones posteriores.

Al finalizar esta etapa, el módulo `accounts` constituye la fuente central de identidad y autenticación de HeyKids, y queda preparado para ser consumido por futuros módulos como `families`, `contacts`, `messaging`, `devices` y `supervision`.

## 2. Alcance implementado

El desarrollo de M1 quedó dividido en dos grandes áreas: la fundación técnica del backend y la implementación del módulo de cuentas.

### 2.1. Backend Foundation

Durante el milestone se estableció la infraestructura base de la aplicación backend:

- Python como lenguaje principal del backend.
- Django como framework principal.
- Django REST Framework para la construcción de la API REST.
- PostgreSQL como base de datos relacional.
- Redis como servicio auxiliar preparado para funcionalidades que requieran almacenamiento temporal o comunicación en tiempo real.
- Uvicorn como servidor ASGI para los entornos de staging y producción.
- Docker y Docker Compose para estandarizar los entornos de ejecución.
- Configuración mediante variables de entorno para evitar incluir secretos y configuraciones específicas de cada entorno dentro del código fuente.
- Endpoint `/health/` para validar el estado de Django, PostgreSQL y Redis.
- Organización del backend siguiendo una arquitectura de monolito modular.

La estructura general adoptada permite que cada dominio funcional evolucione de manera independiente dentro del mismo backend, evitando introducir desde el inicio la complejidad operativa de una arquitectura distribuida.

### 2.2. Accounts

Dentro del módulo `accounts` se implementaron las siguientes capacidades:

- modelo `User` personalizado con identificador UUID;
- clasificación de usuarios mediante los tipos `ADULT` y `CHILD`;
- alias único y case-insensitive para todos los usuarios;
- email obligatorio y case-insensitive para cuentas adultas;
- ausencia de email y contraseña estándar utilizable para cuentas infantiles;
- perfil infantil mediante `ChildProfile`;
- credencial infantil independiente mediante `ChildCredential`;
- almacenamiento del PIN únicamente mediante hash;
- validación de formato y rechazo de PIN triviales;
- bloqueo temporal de la credencial infantil luego de cinco intentos fallidos consecutivos;
- registro y autenticación de cuentas adultas;
- creación interna y autenticación de cuentas infantiles;
- cambio autenticado del PIN infantil;
- generación de Access Token y Refresh Token mediante JWT;
- rotación y blacklist de Refresh Tokens;
- flujos diferenciados de sesión para Web y Mobile;
- protección CSRF en los flujos Web que utilizan cookies;
- permisos específicos para usuarios adultos e infantiles;
- configuración de autenticación obligatoria por defecto en Django REST Framework;
- endurecimiento del Django Admin para impedir operaciones incompatibles con las reglas del dominio.

## 3. Arquitectura del módulo `accounts`

El módulo `accounts` fue organizado separando las responsabilidades de dominio, persistencia, autenticación, autorización y exposición HTTP.

La estructura implementada es la siguiente:

```text
modules/accounts/
├── admin.py
├── admin_forms.py
├── apps.py
├── exceptions.py
├── managers.py
├── models.py
├── permissions.py
├── selectors.py
├── services.py
├── tokens.py
├── validators.py
├── api/
│   ├── exceptions.py
│   ├── serializers.py
│   ├── urls.py
│   └── views.py
├── migrations/
│   └── 0001_initial.py
└── tests/
    ├── test_admin.py
    ├── test_api.py
    ├── test_managers.py
    ├── test_models.py
    ├── test_permissions.py
    ├── test_serializers.py
    ├── test_services.py
    ├── test_tokens.py
    └── test_validators.py
```

La distribución de responsabilidades se definió de la siguiente manera:

- `models.py`: contiene las entidades persistentes y las invariantes asociadas al modelo de datos.
- `managers.py`: encapsula la creación controlada de usuarios adultos e infantiles.
- `validators.py`: centraliza reglas reutilizables de validación para alias, fecha de nacimiento y PIN infantil.
- `services.py`: contiene operaciones de negocio que requieren coordinación entre varias entidades, transacciones o reglas de seguridad.
- `tokens.py`: centraliza la emisión de Access Token y Refresh Token.
- `permissions.py`: define permisos vinculados al tipo de usuario autenticado.
- `exceptions.py`: define excepciones propias del dominio.
- `api/serializers.py`: valida payloads HTTP y traduce errores del dominio a errores de API.
- `api/views.py`: gestiona el transporte HTTP y delega la lógica de negocio.
- `api/urls.py`: define el contrato de rutas del módulo.
- `api/exceptions.py`: contiene errores específicos de la capa HTTP.
- `admin.py` y `admin_forms.py`: adaptan Django Admin respetando las reglas del dominio.
- `tests/`: contiene las pruebas automatizadas correspondientes a cada una de las capas anteriores.

Esta separación permite evitar que la lógica de negocio quede concentrada en las views o serializers.

Por ejemplo, la autenticación infantil no se implementa directamente dentro del endpoint HTTP. El flujo se distribuye de la siguiente manera:

```text
Request HTTP
    ↓
ChildLoginSerializer
    ↓
authenticate_child()
    ↓
ChildCredential
    ↓
resultado de dominio
    ↓
Serializer / View
    ↓
Response HTTP
```

De esta forma, servicios como `authenticate_child()` pueden reutilizarse independientemente de la interfaz que los invoque.

### 3.1. Uso de transacciones

Las operaciones que pueden modificar múltiples registros relacionados se ejecutan utilizando `transaction.atomic()`.

Esto se aplica especialmente en:

- registro de cuentas adultas;
- registro completo de cuentas infantiles;
- autenticación infantil con actualización del contador de intentos;
- cambio de PIN infantil.

En el registro infantil, por ejemplo, las entidades:

```text
User
ChildProfile
ChildCredential
```

se crean dentro de una única transacción.

Si cualquiera de las operaciones falla, se realiza rollback y no queda una identidad infantil parcialmente creada.

### 3.2. Control de concurrencia

Las operaciones que modifican el estado de `ChildCredential` utilizan `SELECT ... FOR UPDATE` mediante:

```python
select_for_update()
```

Este mecanismo se utiliza en la autenticación infantil y en el cambio de PIN.

Su objetivo es evitar condiciones de carrera sobre campos como:

```text
failed_attempts
locked_until
pin_hash
```

De esta manera, dos solicitudes concurrentes no pueden actualizar de forma inconsistente el contador de intentos fallidos o el estado de bloqueo de una misma credencial.

## 4. Modelo de dominio de cuentas

El dominio de cuentas utiliza un único modelo principal `User` para representar todas las identidades del sistema.

La diferenciación entre adultos y niños se realiza mediante el atributo:

```text
user_type
```

que acepta los valores:

```text
ADULT
CHILD
```

La relación conceptual queda representada de la siguiente manera:

```text
                    User
                      │
          ┌───────────┴───────────┐
          │                       │
        ADULT                   CHILD
          │                       │
 email + password         alias + ChildCredential
                                  │
                          ┌───────┴────────┐
                          │                │
                   ChildProfile      PIN / lockout
```

### 4.1. Entidad `User`

`User` extiende `AbstractBaseUser` y `PermissionsMixin`.

Sus principales atributos son:

- `id`: UUID utilizado como identificador primario.
- `user_type`: tipo de usuario.
- `email`: correo electrónico utilizado por las cuentas adultas.
- `alias`: identificador visible utilizado por todas las cuentas.
- `is_active`: estado lógico de la cuenta.
- `is_staff`: habilitación para Django Admin.
- `date_joined`: fecha de creación.
- `updated_at`: última modificación.

Las cuentas adultas cumplen las siguientes reglas:

```text
user_type = ADULT
email obligatorio
password estándar Django utilizable
alias obligatorio
```

Las cuentas infantiles cumplen:

```text
user_type = CHILD
email = NULL
password estándar Django inutilizable
alias obligatorio
```

La contraseña estándar de Django no se utiliza como mecanismo de autenticación infantil.

### 4.2. Unicidad y normalización

Los emails de cuentas adultas se normalizan a minúsculas y se almacenan sin espacios exteriores.

Los alias también son normalizados:

```text
"  Child.Test  "
        ↓
"child.test"
```

La base de datos incorpora restricciones case-insensitive para evitar duplicados como:

```text
Child.Test
child.test
CHILD.TEST
```

También se utiliza una restricción para garantizar que:

- una cuenta adulta tenga email;
- una cuenta infantil no tenga email.

Estas invariantes están protegidas tanto en la capa de aplicación como en PostgreSQL.

### 4.3. `ChildProfile`

La información específica de una cuenta infantil se mantiene separada en `ChildProfile`.

Actualmente contiene:

```text
user
birth_date
created_at
updated_at
```

La relación con `User` es `OneToOne`.

`ChildProfile` solo puede estar asociado a usuarios cuyo `user_type` sea `CHILD`.

La fecha de nacimiento se valida para impedir valores futuros.

### 4.4. `ChildCredential`

La autenticación infantil utiliza una entidad independiente denominada `ChildCredential`.

Sus principales campos son:

```text
user
pin_hash
failed_attempts
locked_until
pin_changed_at
created_at
updated_at
```

El PIN nunca se almacena en texto plano.

El método:

```python
set_pin()
```

valida primero el PIN y posteriormente genera el hash utilizando el sistema de hashing de contraseñas de Django.

La validación actual exige:

- exactamente seis dígitos ASCII;
- rechazo de secuencias triviales;
- rechazo de seis dígitos repetidos.

Entre los PIN rechazados se encuentran, por ejemplo:

```text
000000
111111
123456
654321
```

### 4.5. Bloqueo temporal de credenciales

Cada `ChildCredential` mantiene un contador de intentos fallidos.

La política implementada es:

```text
Máximo de intentos consecutivos: 5
Duración del bloqueo: 15 minutos
```

Cuando se alcanza el quinto intento fallido:

```text
failed_attempts = 5
locked_until = momento actual + 15 minutos
```

Durante ese período, incluso un PIN correcto es rechazado.

Una autenticación exitosa restablece:

```text
failed_attempts = 0
locked_until = NULL
```

También se restablece la ventana de intentos cuando un bloqueo previo ya expiró.

### 4.6. Riesgo conocido del PIN infantil

El PIN infantil facilita una experiencia de autenticación adecuada para niños, pero un secreto de seis dígitos posee un espacio de búsqueda limitado.

El hashing y el bloqueo temporal reducen significativamente el riesgo de ataques online, pero el PIN no debe considerarse por sí solo una credencial de alta entropía.

Por este motivo, la arquitectura prevista para HeyKids contempla complementar posteriormente el PIN con la asociación de dispositivos.

La implementación del vínculo entre usuario infantil y dispositivo no forma parte de M1 y queda pendiente para el módulo correspondiente.

## 5. Autenticación de cuentas adultas

Las cuentas adultas utilizan el mecanismo estándar de autenticación de Django basado en email y contraseña.

El flujo se apoya en el modelo `User` personalizado y en los servicios definidos dentro del módulo `accounts`.

### 5.1. Registro de cuentas adultas

El registro adulto se implementa mediante el servicio:

```python
register_adult()
```

El servicio ejecuta la creación dentro de una transacción atómica.

El flujo general es:

```text
Request de registro
        ↓
AdultRegisterSerializer
        ↓
register_adult()
        ↓
UserManager.create_adult()
        ↓
set_password()
        ↓
full_clean()
        ↓
validate_password()
        ↓
COMMIT
```

Durante el proceso se validan:

- email obligatorio;
- alias obligatorio;
- unicidad de email;
- unicidad de alias;
- normalización case-insensitive;
- política de contraseña de Django;
- tipo de usuario `ADULT`.

La validación de contraseña se realiza dentro de la misma transacción utilizada para crear la cuenta.

Si la contraseña no cumple la política configurada, la transacción se revierte y no queda una cuenta parcialmente creada.

El endpoint de registro adulto no genera una sesión automáticamente. Luego de registrarse, el usuario debe autenticarse mediante el endpoint de login correspondiente al cliente Web o Mobile.

### 5.2. Autenticación adulta

La autenticación se centraliza en:

```python
authenticate_adult()
```

El servicio:

1. normaliza el email;
2. rechaza credenciales incompletas;
3. delega la verificación de contraseña al backend de autenticación de Django;
4. comprueba que el usuario sea de tipo `ADULT`;
5. comprueba que la cuenta se encuentre activa.

El flujo puede representarse de la siguiente manera:

```text
email + password
       ↓
normalización
       ↓
Django authenticate()
       ↓
usuario válido + ADULT + activo
       ↓
sesión autenticada
```

Los errores de autenticación se representan internamente mediante:

```python
InvalidAdultCredentialsError
```

La API expone un mensaje genérico:

```text
Credenciales inválidas.
```

De esta manera, el cliente no puede distinguir mediante el contenido de la respuesta si:

- el email no existe;
- la contraseña es incorrecta;
- la cuenta no puede autenticarse.

### 5.3. Contraseñas adultas

Las contraseñas adultas no se almacenan en texto plano.

El módulo utiliza el sistema de hashing de contraseñas provisto por Django mediante:

```python
set_password()
check_password()
```

Además, el registro utiliza los validadores configurados en `AUTH_PASSWORD_VALIDATORS`.

La configuración actual incluye:

- `UserAttributeSimilarityValidator`;
- `MinimumLengthValidator`;
- `CommonPasswordValidator`;
- `NumericPasswordValidator`.

### 5.4. Cuentas adultas inactivas

El atributo:

```text
is_active
```

permite deshabilitar una cuenta sin eliminarla físicamente.

Las cuentas adultas inactivas no pueden autenticarse ni recibir nuevos tokens de sesión.

Este enfoque también permite preservar relaciones y trazabilidad histórica sin recurrir a hard deletes.

## 6. Autenticación de cuentas infantiles

Las cuentas infantiles utilizan un mecanismo de autenticación diferente al de las cuentas adultas.

En lugar de email y contraseña, el flujo infantil utiliza:

```text
alias + PIN
```

El PIN se gestiona mediante `ChildCredential` y no mediante el campo estándar `password` de Django.

### 6.1. Creación de identidades infantiles

La creación completa de una cuenta infantil se centraliza en:

```python
register_child()
```

Este servicio crea dentro de una única transacción:

```text
User
   ↓
ChildProfile
   ↓
ChildCredential
```

El flujo evita la existencia de cuentas infantiles incompletas.

Si falla la validación del perfil, del PIN o cualquier operación de persistencia, la transacción completa se revierte.

En M1 este servicio existe como capacidad interna del dominio, pero no se expone mediante un endpoint público de registro infantil.

La creación de niños deberá realizarse posteriormente dentro del contexto de una relación familiar o de tutor autorizado.

### 6.2. Login infantil

La autenticación se implementa mediante:

```python
authenticate_child()
```

El servicio recibe:

```text
alias
PIN
```

y realiza el siguiente flujo:

```text
alias + PIN
    ↓
normalización del alias
    ↓
búsqueda de ChildCredential
    ↓
SELECT ... FOR UPDATE
    ↓
verificación de bloqueo
    ↓
check_pin()
    ↓
éxito o incremento de failed_attempts
```

La consulta utiliza `select_for_update()` para serializar modificaciones concurrentes de la credencial.

Esto evita que solicitudes simultáneas produzcan inconsistencias sobre:

```text
failed_attempts
locked_until
```

### 6.3. Intentos fallidos y lockout

Cada intento incorrecto incrementa:

```text
failed_attempts
```

La política actual establece:

```text
5 intentos fallidos consecutivos
        ↓
bloqueo durante 15 minutos
```

Durante el bloqueo, incluso un PIN correcto es rechazado.

Cuando el bloqueo expira, la siguiente operación válida puede iniciar una nueva ventana de intentos.

Una autenticación exitosa restablece:

```text
failed_attempts = 0
locked_until = NULL
```

### 6.4. Mitigación de enumeración por tiempo

Cuando se intenta autenticar un alias inexistente, el sistema ejecuta una comprobación criptográfica contra un hash dummy.

El objetivo es reducir la diferencia de coste entre:

```text
alias existente
→ verificación de hash real

alias inexistente
→ verificación de hash dummy
```

Esta medida dificulta la enumeración de aliases basada únicamente en diferencias de tiempo de respuesta.

No se pretende garantizar tiempos matemáticamente idénticos, sino evitar la diferencia dominante que existiría si el camino de alias inexistente omitiera completamente el cálculo criptográfico.

### 6.5. Respuesta pública ante errores de login

Internamente, el dominio distingue entre:

```text
InvalidChildCredentialsError
ChildCredentialLockedError
```

Sin embargo, el endpoint público de login infantil no expone esta diferencia.

Ante:

- alias inexistente;
- PIN incorrecto;
- credencial temporalmente bloqueada;

la API responde con el mismo mensaje genérico:

```text
Credenciales inválidas.
```

Esto evita que un cliente anónimo pueda confirmar si un alias existe o si una credencial determinada se encuentra bloqueada.

### 6.6. Cambio de PIN infantil

Un usuario infantil autenticado puede cambiar su PIN mediante el endpoint protegido correspondiente.

La operación requiere:

```text
Access Token JWT válido
        +
usuario CHILD
        +
PIN actual correcto
```

La lógica se centraliza en:

```python
change_child_pin()
```

El cambio de PIN:

- valida el nuevo PIN;
- verifica la credencial actual;
- respeta el contador de intentos fallidos;
- respeta el lockout activo;
- impide reutilizar exactamente el PIN actual;
- genera un nuevo hash;
- actualiza `pin_changed_at`;
- reinicia el estado de intentos fallidos tras una operación exitosa.

La operación utiliza `select_for_update()` para evitar condiciones de carrera sobre una misma credencial.

### 6.7. Restricción del password estándar de Django

Las cuentas `CHILD` utilizan:

```python
set_unusable_password()
```

y no pueden utilizar el mecanismo estándar de contraseña de Django.

Esta regla se valida también en el modelo.

Adicionalmente, Django Admin fue endurecido para impedir que un administrador asigne una contraseña estándar utilizable a una cuenta infantil mediante la ruta administrativa de cambio de password.

Las cuentas adultas mantienen disponible ese mecanismo.

### 6.8. Seguridad pendiente asociada al dispositivo

El PIN infantil se considera una credencial de baja entropía comparada con una contraseña tradicional.

Por este motivo, la arquitectura definitiva prevé combinar:

```text
PIN + dispositivo asociado
```

La asociación de dispositivos no forma parte de M1 y deberá implementarse posteriormente en el módulo correspondiente.

## 7. JWT y gestión de sesiones

HeyKids utiliza JSON Web Tokens (JWT) para representar las sesiones autenticadas de cuentas adultas e infantiles.

La implementación utiliza `djangorestframework-simplejwt`.

Se manejan dos tipos de token:

```text
Access Token
Refresh Token
```

### 7.1. Duración de los tokens

La configuración actual establece:

```text
Access Token:  15 minutos
Refresh Token: 7 días
```

El Access Token se utiliza para autenticar solicitudes contra endpoints protegidos.

El Refresh Token permite obtener un nuevo Access Token sin solicitar nuevamente las credenciales principales del usuario.

### 7.2. Emisión de tokens

La generación se centraliza en:

```python
issue_auth_tokens()
```

El servicio solo permite emitir tokens para usuarios activos.

Los claims específicos incorporados por HeyKids se mantienen deliberadamente mínimos:

```text
user_id
user_type
```

Además se encuentran los claims técnicos propios de JWT y SimpleJWT, por ejemplo:

```text
token_type
exp
iat
jti
```

No se incorporan dentro del token datos como:

- email;
- fecha de nacimiento;
- PIN;
- relaciones familiares;
- nivel de supervisión;
- información de riesgo.

PostgreSQL continúa siendo la fuente de verdad para los datos persistentes y la autorización actual del usuario.

### 7.3. Autenticación global de la API

Django REST Framework utiliza globalmente:

```python
JWTAuthentication
```

La configuración de permisos sigue un enfoque fail-closed.

Por defecto, los endpoints requieren:

```python
IsAuthenticated
```

Los endpoints que deben ser públicos se declaran explícitamente mediante:

```python
AllowAny
```

Esto reduce el riesgo de publicar accidentalmente una nueva API por olvidar configurar permisos en una view.

### 7.4. Rotación de Refresh Tokens

La configuración habilita:

```text
ROTATE_REFRESH_TOKENS = True
BLACKLIST_AFTER_ROTATION = True
```

Cuando un Refresh Token válido se utiliza para renovar una sesión:

```text
Refresh A
   ↓
validación
   ↓
Access nuevo
Refresh B
   ↓
Refresh A → blacklist
```

El token anterior deja de ser reutilizable.

Esta política reduce el impacto de la reutilización de un Refresh Token antiguo.

### 7.5. Blacklist

Se utiliza la aplicación:

```text
rest_framework_simplejwt.token_blacklist
```

para persistir Refresh Tokens emitidos y registrar aquellos que fueron invalidados.

Las tablas correspondientes forman parte de las migraciones de SimpleJWT y permiten controlar la reutilización de tokens rotados o cerrados.

### 7.6. Sesiones Web

El flujo Web separa el almacenamiento del Access Token y del Refresh Token.

La estrategia definida es:

```text
Access Token
→ response body
→ memoria de la aplicación React

Refresh Token
→ cookie HttpOnly
```

El Refresh Token no se expone a JavaScript mediante el body de las respuestas Web.

La cookie utiliza:

- `HttpOnly`;
- `SameSite` configurable;
- `Secure` configurable por entorno;
- path restringido a `/api/v1/accounts/session/`.

El path limitado evita que el navegador envíe la cookie de refresh a endpoints que no la necesitan.

### 7.7. Sesiones Mobile

En Mobile ambos tokens se devuelven en el body:

```text
Access Token
Refresh Token
```

La aplicación Mobile será responsable de almacenar el Refresh Token mediante el almacenamiento seguro provisto por el sistema operativo.

El diseño previsto utiliza un mecanismo como Expo SecureStore y evita persistir el Refresh Token en almacenamiento genérico como AsyncStorage.

### 7.8. CSRF en clientes Web

Los flujos Web que utilizan la cookie de Refresh Token están protegidos mediante CSRF.

Se aplica protección CSRF a:

```text
login Web adulto
login Web infantil
refresh Web
logout Web
```

El cliente Web puede obtener previamente un token CSRF mediante:

```text
GET /api/v1/accounts/session/csrf/
```

La configuración utiliza una lista explícita de:

```text
CSRF_TRUSTED_ORIGINS
```

definida mediante variables de entorno.

Los flujos Mobile no utilizan CSRF porque los tokens se transportan explícitamente en el body o en el header `Authorization` y no dependen de una credencial ambiental del navegador.

### 7.9. CORS

Los orígenes autorizados se configuran mediante:

```text
CORS_ALLOWED_ORIGINS
```

No se utiliza una política de aceptación global de orígenes.

Además, la aplicación limita la aplicación de CORS a rutas bajo:

```text
/api/*
```

mediante:

```python
CORS_URLS_REGEX = r"^/api/.*$"
```

La configuración permite credenciales únicamente para los orígenes explícitamente autorizados.

### 7.10. Refresh de sesión

Existen flujos independientes para Web y Mobile.

En Web:

```text
Refresh Token
→ cookie HttpOnly
→ nuevo Access Token en body
→ nuevo Refresh Token en cookie
```

En Mobile:

```text
Refresh Token
→ body
→ nuevo Access Token
→ nuevo Refresh Token
```

Cuando el Refresh Token está ausente, expirado, invalidado o en blacklist, la API utiliza una respuesta de sesión inválida con estado:

```text
401 Unauthorized
```

### 7.11. Logout

El logout invalida el Refresh Token mediante blacklist.

El Access Token existente no se revoca de forma inmediata y continúa siendo válido hasta su expiración natural, cuyo máximo actual es de 15 minutos.

El logout Web:

- intenta invalidar el Refresh Token si existe;
- elimina siempre la cookie;
- mantiene comportamiento idempotente.

El logout Mobile:

- recibe el Refresh Token en el body;
- intenta agregarlo a blacklist;
- mantiene comportamiento idempotente cuando el token ya está expirado o invalidado.

### 7.12. Autorización por tipo de usuario

El módulo incorpora permisos específicos:

```python
IsAdult
IsChild
```

Estos permisos utilizan el usuario autenticado recuperado por `JWTAuthentication`.

La autorización no depende exclusivamente del claim `user_type` almacenado en el token.

El objeto `request.user`, obtenido desde la base de datos, continúa siendo utilizado para validar el tipo y estado actual del usuario.

Esto permite mantener PostgreSQL como fuente de verdad para la autorización.

## 8. Endpoints REST del módulo `accounts`

El módulo `accounts` expone sus endpoints bajo el prefijo:

```text
/api/v1/accounts/
```

La API diferencia explícitamente los flujos Web y Mobile cuando el transporte de los tokens es distinto.

### 8.1. Resumen de endpoints

| Método | Endpoint | Acceso | Propósito |
|---|---|---|---|
| `POST` | `/api/v1/accounts/adults/register/` | Público | Registrar una cuenta adulta |
| `POST` | `/api/v1/accounts/adults/login/web/` | Público + CSRF | Login adulto para Web |
| `POST` | `/api/v1/accounts/adults/login/mobile/` | Público | Login adulto para Mobile |
| `POST` | `/api/v1/accounts/children/login/web/` | Público + CSRF | Login infantil para Web |
| `POST` | `/api/v1/accounts/children/login/mobile/` | Público | Login infantil para Mobile |
| `GET` | `/api/v1/accounts/session/csrf/` | Público | Obtener token CSRF para flujos Web |
| `POST` | `/api/v1/accounts/session/refresh/web/` | Público + cookie + CSRF | Renovar sesión Web |
| `POST` | `/api/v1/accounts/session/refresh/mobile/` | Público + Refresh Token | Renovar sesión Mobile |
| `POST` | `/api/v1/accounts/session/logout/web/` | Público + cookie + CSRF | Cerrar sesión Web |
| `POST` | `/api/v1/accounts/session/logout/mobile/` | Público + Refresh Token | Cerrar sesión Mobile |
| `POST` | `/api/v1/accounts/children/change-pin/` | JWT + `CHILD` | Cambiar PIN infantil |

Los endpoints de login y renovación son públicos a nivel de permisos porque la autenticación se realiza mediante las credenciales o Refresh Token proporcionados por el cliente.

Los endpoints funcionales protegidos utilizan la autenticación JWT configurada globalmente.

---

### 8.2. Registro adulto

```http
POST /api/v1/accounts/adults/register/
```

Payload esperado:

```json
{
  "email": "adult@example.com",
  "alias": "adult.alias",
  "password": "contraseña-segura"
}
```

Respuesta exitosa:

```text
201 Created
```

La respuesta expone únicamente datos no sensibles definidos por el serializer de registro.

El endpoint no genera automáticamente Access Token ni Refresh Token.

---

### 8.3. Login adulto Web

```http
POST /api/v1/accounts/adults/login/web/
```

Requiere protección CSRF.

Payload:

```json
{
  "email": "adult@example.com",
  "password": "contraseña"
}
```

Respuesta exitosa:

```json
{
  "access": "<access-token>",
  "user": {
    "id": "<uuid>",
    "alias": "adult.alias",
    "user_type": "ADULT"
  }
}
```

El Refresh Token no aparece en el body.

Se entrega mediante cookie HttpOnly.

---

### 8.4. Login adulto Mobile

```http
POST /api/v1/accounts/adults/login/mobile/
```

Payload:

```json
{
  "email": "adult@example.com",
  "password": "contraseña"
}
```

Respuesta exitosa:

```json
{
  "access": "<access-token>",
  "refresh": "<refresh-token>",
  "user": {
    "id": "<uuid>",
    "alias": "adult.alias",
    "user_type": "ADULT"
  }
}
```

El cliente Mobile deberá persistir el Refresh Token mediante almacenamiento seguro del sistema operativo.

---

### 8.5. Login infantil Web

```http
POST /api/v1/accounts/children/login/web/
```

Requiere protección CSRF.

Payload:

```json
{
  "alias": "child.alias",
  "pin": "482731"
}
```

Respuesta exitosa:

```json
{
  "access": "<access-token>",
  "user": {
    "id": "<uuid>",
    "alias": "child.alias",
    "user_type": "CHILD"
  }
}
```

El Refresh Token se entrega mediante cookie HttpOnly.

Los errores de alias, PIN o lockout se presentan públicamente mediante un mensaje genérico de credenciales inválidas.

---

### 8.6. Login infantil Mobile

```http
POST /api/v1/accounts/children/login/mobile/
```

Payload:

```json
{
  "alias": "child.alias",
  "pin": "482731"
}
```

Respuesta exitosa:

```json
{
  "access": "<access-token>",
  "refresh": "<refresh-token>",
  "user": {
    "id": "<uuid>",
    "alias": "child.alias",
    "user_type": "CHILD"
  }
}
```

---

### 8.7. Obtención de CSRF Token

```http
GET /api/v1/accounts/session/csrf/
```

Respuesta:

```json
{
  "csrf_token": "<csrf-token>"
}
```

Además de devolver el token, Django gestiona la cookie CSRF necesaria para los flujos Web protegidos.

---

### 8.8. Refresh Web

```http
POST /api/v1/accounts/session/refresh/web/
```

El Refresh Token se obtiene desde la cookie HttpOnly configurada para la sesión Web.

Requiere CSRF válido.

Respuesta exitosa:

```json
{
  "access": "<nuevo-access-token>"
}
```

El nuevo Refresh Token generado por la rotación reemplaza la cookie anterior.

Un Refresh Token ausente, expirado, invalidado o incluido en blacklist produce:

```text
401 Unauthorized
```

---

### 8.9. Refresh Mobile

```http
POST /api/v1/accounts/session/refresh/mobile/
```

Payload:

```json
{
  "refresh": "<refresh-token>"
}
```

Respuesta exitosa:

```json
{
  "access": "<nuevo-access-token>",
  "refresh": "<nuevo-refresh-token>"
}
```

---

### 8.10. Logout Web

```http
POST /api/v1/accounts/session/logout/web/
```

Requiere protección CSRF.

El backend:

1. busca el Refresh Token en la cookie;
2. intenta invalidarlo mediante blacklist;
3. elimina siempre la cookie de sesión.

La operación es idempotente.

Un logout exitoso responde:

```text
204 No Content
```

---

### 8.11. Logout Mobile

```http
POST /api/v1/accounts/session/logout/mobile/
```

Payload:

```json
{
  "refresh": "<refresh-token>"
}
```

Si el token ya está expirado, invalidado o en blacklist, la operación continúa considerándose completada.

Respuesta:

```text
204 No Content
```

---

### 8.12. Cambio de PIN infantil

```http
POST /api/v1/accounts/children/change-pin/
```

Requiere:

```text
Authorization: Bearer <access-token>
```

y que el usuario autenticado sea de tipo:

```text
CHILD
```

Payload:

```json
{
  "current_pin": "482731",
  "new_pin": "739284"
}
```

Respuesta exitosa:

```text
204 No Content
```

La operación valida el PIN actual, las reglas del nuevo PIN y el estado de bloqueo de la credencial.

Un usuario adulto autenticado no puede utilizar este endpoint.

## 9. Seguridad implementada en M1

La seguridad del módulo `accounts` se abordó en distintas capas: modelo de datos, autenticación, autorización, sesión, API, concurrencia y administración.

### 9.1. Configuración mediante variables de entorno

Los valores sensibles y específicos de cada entorno no se incluyen directamente en el código fuente.

Entre ellos se encuentran:

```text
DJANGO_SECRET_KEY
POSTGRES_DB
POSTGRES_USER
POSTGRES_PASSWORD
DJANGO_ALLOWED_HOSTS
CORS_ALLOWED_ORIGINS
CSRF_TRUSTED_ORIGINS
```

El backend obtiene estos valores desde variables de entorno.

Los archivos `.env` reales no deben versionarse.

---

### 9.2. Autenticación obligatoria por defecto

Django REST Framework fue configurado siguiendo un enfoque fail-closed.

La política global utiliza:

```text
JWTAuthentication
IsAuthenticated
```

Por lo tanto, cualquier nueva view queda protegida por defecto salvo que se indique explícitamente:

```python
AllowAny
```

Esto reduce el riesgo de exposición accidental de nuevos endpoints.

---

### 9.3. Passwords adultos

Las contraseñas adultas:

- no se almacenan en texto plano;
- utilizan el sistema de hashing de Django;
- pasan por los validadores configurados;
- no se exponen mediante serializers;
- no se muestran como texto editable desde Django Admin.

---

### 9.4. PIN infantil

El PIN infantil:

- nunca se almacena en texto plano;
- se persiste únicamente como hash;
- debe contener exactamente seis dígitos ASCII;
- rechaza valores triviales definidos por la política;
- se almacena fuera del campo estándar `password` de Django.

Las cuentas `CHILD` mantienen una contraseña estándar inutilizable.

Django Admin fue endurecido para impedir que un administrador convierta accidentalmente una cuenta infantil en una cuenta con password Django utilizable.

---

### 9.5. Lockout infantil

La autenticación infantil implementa bloqueo temporal:

```text
5 intentos incorrectos
        ↓
15 minutos de bloqueo
```

El bloqueo también se respeta durante el cambio de PIN.

Los contadores se actualizan dentro de transacciones y con bloqueo de fila para evitar condiciones de carrera.

---

### 9.6. Control de concurrencia

Las operaciones sensibles sobre `ChildCredential` utilizan:

```python
select_for_update()
```

Esto serializa modificaciones concurrentes relacionadas con:

```text
failed_attempts
locked_until
pin_hash
```

y reduce el riesgo de inconsistencias frente a solicitudes simultáneas.

---

### 9.7. Mitigación de enumeración de cuentas infantiles

El login infantil aplica dos medidas:

1. respuesta pública genérica;
2. comprobación criptográfica dummy para aliases inexistentes.

El cliente recibe el mismo mensaje ante:

```text
alias inexistente
PIN incorrecto
credencial bloqueada
```

La respuesta pública es:

```text
Credenciales inválidas.
```

Además, cuando no existe la credencial, se ejecuta una comprobación contra un hash dummy para reducir la diferencia temporal respecto de un alias válido.

---

### 9.8. JWT con información mínima

Los JWT agregan únicamente la información mínima necesaria para identificar el usuario:

```text
user_id
user_type
```

No contienen información sensible como:

```text
email
birth_date
PIN
familia
supervisión
riesgo
```

El estado actual del usuario continúa resolviéndose contra la base de datos mediante `JWTAuthentication`.

---

### 9.9. Expiración y rotación de tokens

La sesión utiliza:

```text
Access Token: 15 minutos
Refresh Token: 7 días
```

Los Refresh Tokens se rotan después de cada renovación y el token anterior se incorpora a blacklist.

Esto reduce la ventana de reutilización de credenciales de sesión antiguas.

---

### 9.10. Separación Web y Mobile

La estrategia de almacenamiento de sesión depende del cliente.

Web:

```text
Access → memoria de la aplicación
Refresh → cookie HttpOnly
```

Mobile:

```text
Access → memoria
Refresh → almacenamiento seguro del sistema operativo
```

El diseño evita persistir el Refresh Token Web en APIs accesibles directamente desde JavaScript.

---

### 9.11. Cookies Web

La cookie de Refresh Token utiliza:

```text
HttpOnly
SameSite configurable
Secure configurable
Path restringido
```

El path se limita a:

```text
/api/v1/accounts/session/
```

de manera que el navegador no envíe el Refresh Token a endpoints que no lo necesitan.

En entornos con HTTPS, `Secure` deberá estar habilitado.

---

### 9.12. CSRF

Los flujos Web que utilizan cookies están protegidos mediante CSRF.

Esto incluye:

```text
login adulto Web
login infantil Web
refresh Web
logout Web
```

La lista de orígenes confiables se mantiene separada de la política CORS.

---

### 9.13. CORS

CORS utiliza una allowlist explícita de orígenes.

No se utiliza:

```text
CORS_ALLOW_ALL_ORIGINS = True
```

Además, los headers CORS se restringen a:

```text
/api/*
```

evitando aplicar esta política a superficies que no la necesitan, como Django Admin.

---

### 9.14. Django Admin

El Admin fue limitado para respetar las reglas del dominio:

- `ChildProfile` no puede crearse manualmente;
- `ChildCredential` no puede crearse manualmente;
- `pin_hash` no se expone;
- las credenciales infantiles son read-only;
- se bloquean hard deletes de las entidades revisadas;
- `user_type` es read-only;
- el flujo administrativo de cambio de password está prohibido para usuarios `CHILD`;
- el cambio de password estándar continúa disponible para cuentas adultas autorizadas.

---

### 9.15. Riesgos y hardening pendientes

M1 no representa todavía la configuración final para exposición pública.

Quedan pendientes, entre otros:

```text
MFA para cuentas adultas
device binding para cuentas infantiles
rate limiting / throttling en autenticación y registro
HTTPS y cookies Secure para producción
hardening adicional previo a exposición pública
```

Estas medidas forman parte de etapas posteriores y deben resolverse antes de considerar el sistema preparado para uso público.

## 10. Tests y validaciones

El módulo `accounts` se desarrolló acompañado de una suite automatizada orientada tanto a comportamiento funcional como a invariantes y controles de seguridad.

Al cierre de la revisión técnica de M1, la suite completa del módulo contiene:

```text
191 tests
```

Todos los tests se ejecutan contra una base de datos de prueba independiente creada por Django.

### 10.1. Distribución de pruebas

La estructura actual incluye:

```text
tests/
├── test_admin.py
├── test_api.py
├── test_managers.py
├── test_models.py
├── test_permissions.py
├── test_serializers.py
├── test_services.py
├── test_tokens.py
└── test_validators.py
```

Cada archivo cubre una responsabilidad específica.

---

### 10.2. Models

Los tests de modelos validan, entre otros:

- creación válida de usuarios;
- diferencias entre `ADULT` y `CHILD`;
- email obligatorio para adultos;
- ausencia de email para niños;
- password inutilizable en cuentas infantiles;
- normalización;
- constraints de base de datos;
- `ChildProfile`;
- `ChildCredential`;
- hashing y comprobación de PIN;
- estado de bloqueo.

---

### 10.3. Managers

Los tests de managers cubren:

```text
create_adult()
create_child()
create_user()
create_superuser()
```

Se comprueba que:

- los tipos no puedan inferirse incorrectamente;
- las cuentas adultas tengan credenciales válidas;
- las cuentas infantiles no acepten password estándar;
- los superusuarios sean tratados como cuentas adultas técnicas.

---

### 10.4. Validators

Se verifican las reglas correspondientes a:

```text
alias
birth_date
PIN
```

Entre los casos cubiertos se incluyen:

- alias válidos e inválidos;
- normalización;
- fechas futuras;
- PIN con longitud incorrecta;
- caracteres no permitidos;
- PIN triviales.

---

### 10.5. Services

Los servicios se prueban de forma independiente de la capa HTTP.

La cobertura incluye:

```text
register_adult()
authenticate_adult()
register_child()
authenticate_child()
change_child_pin()
```

Se verifican:

- transacciones;
- rollback;
- credenciales válidas e inválidas;
- usuarios inactivos;
- incremento de intentos fallidos;
- bloqueo al quinto intento;
- expiración del bloqueo;
- restablecimiento de contadores;
- cambio correcto de PIN;
- rechazo del PIN actual;
- rechazo de PIN triviales;
- comportamiento concurrente protegido por la lógica implementada;
- ejecución de la comprobación dummy ante aliases inexistentes.

---

### 10.6. Tokens

Los tests de tokens validan:

- generación de Access y Refresh Token;
- claims esperados;
- `user_id`;
- `user_type`;
- creación de Outstanding Tokens;
- rechazo de emisión para usuarios inactivos.

---

### 10.7. Permissions

Se validan:

```python
IsAdult
IsChild
```

Los tests comprueban que cada permiso acepte exclusivamente el tipo de usuario correspondiente.

---

### 10.8. Serializers

Los serializers son probados para comprobar:

- validación de payloads;
- campos write-only;
- traducción de excepciones del dominio;
- mensajes públicos;
- login adulto;
- login infantil;
- refresh;
- logout;
- cambio de PIN.

También se valida que el login infantil no exponga públicamente el estado de lockout.

---

### 10.9. API

Los tests HTTP cubren los principales contratos del módulo:

- registro adulto;
- login adulto Web;
- login adulto Mobile;
- login infantil Web;
- login infantil Mobile;
- obtención de CSRF Token;
- protección CSRF;
- refresh Web;
- refresh Mobile;
- logout Web;
- logout Mobile;
- rotación de Refresh Token;
- blacklist;
- cambio de PIN;
- autenticación JWT;
- autorización `CHILD`;
- respuestas `401`, `403`, `400`, `201`, `200` y `204` según corresponda.

La suite específica de API contiene:

```text
68 tests
```

---

### 10.10. Django Admin

La suite de Admin contiene:

```text
11 tests
```

Entre otros controles, valida:

- registro de modelos en Admin;
- creación de adultos;
- hashing de contraseña;
- duplicados case-insensitive;
- ausencia de `pin_hash` en la interfaz administrativa;
- prohibición de alta manual de `ChildProfile`;
- prohibición de alta manual de `ChildCredential`;
- bloqueo de hard deletes;
- prohibición de asignar password estándar a un usuario `CHILD`;
- mantenimiento del cambio de password para usuarios `ADULT`.

---

### 10.11. Validaciones de cierre

Al finalizar la revisión técnica de Accounts se ejecutó:

```bash
python manage.py test modules.accounts
```

Resultado:

```text
Found 191 test(s).
Ran 191 tests.
OK
```

También se verificó que no existieran cambios de esquema sin migración mediante:

```bash
python manage.py makemigrations --check --dry-run
```

Resultado:

```text
No changes detected
```

Finalmente se ejecutó:

```bash
python manage.py check
```

con resultado:

```text
System check identified no issues (0 silenced).
```

También se utilizó:

```bash
git diff --check
```

para detectar errores de whitespace en los cambios revisados.

### 10.12. Criterio de calidad aplicado

La suite no busca únicamente comprobar respuestas exitosas.

Se incluyeron deliberadamente escenarios negativos y de seguridad, como:

```text
credenciales inválidas
JWT inválido
usuario con tipo incorrecto
lockout
CSRF ausente
Refresh Token expirado o en blacklist
intentos de reutilización de sesión
PIN trivial
cambio de password administrativo sobre CHILD
```

Esto permite utilizar los tests como documentación ejecutable de varias reglas del dominio y del contrato de seguridad definido para M1.

## 11. Decisiones pendientes y elementos fuera de M1

El cierre del módulo `accounts` no implica que toda la identidad y seguridad de HeyKids se encuentre finalizada.

Durante M1 se implementaron las capacidades necesarias para establecer una base funcional y segura, pero determinadas decisiones dependen de módulos posteriores o de etapas previas a una futura exposición pública.

Esta sección registra explícitamente esos puntos para evitar que se interpreten como funcionalidades ya resueltas.

### 11.1. Creación de cuentas infantiles desde la API

M1 incorpora el servicio interno:

```python
register_child()
```

capaz de crear de forma atómica:

```text
User
ChildProfile
ChildCredential
```

Sin embargo, no existe un endpoint público como:

```text
POST /api/v1/accounts/children/register/
```

Esta decisión es deliberada.

La creación de una cuenta infantil deberá producirse dentro de un contexto familiar y bajo autorización de un adulto o tutor válido.

Por lo tanto, la exposición HTTP de este flujo queda vinculada al futuro módulo:

```text
families
```

### 11.2. Recuperación o reset de PIN por parte de un tutor

M1 permite que un niño autenticado cambie su propio PIN conociendo el PIN actual.

No se implementa todavía un mecanismo para que un adulto restablezca el PIN de un niño.

Para autorizar esa operación es necesario poder comprobar previamente:

```text
adulto autenticado
        ↓
relación válida con el niño
        ↓
permisos de tutor
        ↓
reset autorizado
```

Estas relaciones pertenecen al dominio `families`.

Por esta razón, el reset de PIN por parte de un tutor queda fuera del alcance de M1.

### 11.3. MFA para cuentas adultas

La autenticación adulta implementada en M1 utiliza:

```text
email + password
```

La arquitectura del MVP contempla incorporar un segundo factor para cuentas adultas.

El flujo previsto conceptualmente es:

```text
email + password
        ↓
MFA
        ↓
emisión de JWT
```

El mecanismo concreto de MFA todavía debe definirse.

Esta decisión no bloquea el cierre técnico de `accounts`, porque la emisión de tokens se encuentra centralizada y permite insertar posteriormente una etapa adicional antes de `issue_auth_tokens()`.

Estado:

```text
PENDIENTE DE DEFINICIÓN
```

### 11.4. Asociación de dispositivos infantiles

La autenticación infantil de M1 se basa en:

```text
alias + PIN
```

El diseño previsto para el producto contempla complementar posteriormente este mecanismo mediante asociación de dispositivo.

Conceptualmente:

```text
alias + PIN + contexto de dispositivo
```

La implementación de dispositivos pertenece al módulo:

```text
devices
```

Por lo tanto, no forma parte de M1.

### 11.5. Rate limiting y throttling

M1 implementa lockout específico sobre credenciales infantiles, pero no incorpora todavía una política general de rate limiting para todos los endpoints públicos.

Antes de una exposición pública deberán definirse límites especialmente para:

```text
registro adulto
login adulto
login infantil
refresh de sesión
otros endpoints públicos sensibles
```

El objetivo será reducir riesgos como:

- fuerza bruta;
- abuso automatizado;
- enumeración;
- spam de registros;
- ataques de denegación de servicio a nivel de aplicación.

Estado:

```text
PENDIENTE DE HARDENING PREVIO A EXPOSICIÓN PÚBLICA
```

### 11.6. HTTPS y cookies `Secure`

La configuración de cookies permite modificar el atributo:

```text
Secure
```

mediante variables de entorno.

Durante desarrollo local y determinados escenarios privados de staging puede ser necesario trabajar sin HTTPS.

Sin embargo, una futura exposición pública deberá utilizar HTTPS y configurar:

```text
AUTH_REFRESH_COOKIE_SECURE=true
```

junto con la configuración correspondiente de CSRF y reverse proxy.

### 11.7. WebSocket authentication

M1 cubre autenticación HTTP mediante JWT.

La autenticación de conexiones WebSocket todavía no fue definida en detalle.

Esta decisión deberá resolverse cuando se implemente mensajería en tiempo real.

Se deberá evitar depender de Access Tokens de larga duración incluidos de forma insegura en query strings.

Estado:

```text
PENDIENTE PARA MESSAGING / REALTIME
```

### 11.8. Relaciones familiares y autorización contextual

Los permisos actuales:

```python
IsAdult
IsChild
```

resuelven autorización basada en el tipo de usuario.

Todavía no existen permisos contextuales como:

```text
"este adulto es tutor de este niño"
"este niño pertenece a esta familia"
"este tutor puede realizar esta acción"
```

Estas reglas dependen de las entidades que serán incorporadas en `families`.

### 11.9. Baja lógica y ciclo de vida avanzado

M1 utiliza:

```text
is_active
```

para habilitar o deshabilitar cuentas sin recurrir a hard deletes.

El modelo definitivo de ciclo de vida podrá requerir posteriormente estados adicionales asociados a:

- desvinculación familiar;
- suspensión;
- eliminación solicitada;
- retención de auditoría;
- políticas de privacidad.

Esos estados no se incorporan en M1 para evitar anticipar reglas todavía no definidas.

### 11.10. Auditoría funcional

El proyecto contempla un módulo independiente:

```text
audit
```

M1 todavía no implementa la auditoría funcional general de eventos de negocio.

Los controles de autenticación y administración implementados en `accounts` quedan preparados para integrarse posteriormente con ese módulo.

### 11.11. Resumen de pendientes

Al finalizar M1, los principales elementos deliberadamente fuera de alcance son:

```text
[ ] creación infantil autorizada por tutor
[ ] reset de PIN por tutor
[ ] MFA adulto
[ ] device binding infantil
[ ] rate limiting general
[ ] HTTPS / cookies Secure para producción
[ ] autenticación WebSocket
[ ] permisos familiares contextuales
[ ] ciclo de vida avanzado de cuentas
[ ] integración con auditoría funcional
```

Estos elementos no representan defectos abiertos de M1, sino dependencias o decisiones correspondientes a etapas posteriores del proyecto.

## 12. Estado de cierre de M1

M1 — Backend Foundation & Accounts se considera funcionalmente completo en desarrollo local una vez finalizada la revisión técnica del módulo `accounts`.

El milestone estableció la base del backend y dejó implementados los mecanismos centrales de identidad, autenticación, sesión y autorización por tipo de usuario.

### 12.1. Estado funcional

Al finalizar el desarrollo local de M1 se encuentran implementadas y validadas las siguientes capacidades:

```text
Backend Foundation
[✅] Django + Django REST Framework
[✅] PostgreSQL
[✅] Redis
[✅] Docker / Docker Compose
[✅] configuración mediante variables de entorno
[✅] healthcheck de Django, PostgreSQL y Redis
[✅] arquitectura de monolito modular

Accounts
[✅] User personalizado con UUID
[✅] usuarios ADULT y CHILD
[✅] alias normalizado y único
[✅] email adulto case-insensitive
[✅] ChildProfile
[✅] ChildCredential
[✅] hashing de PIN
[✅] lockout infantil
[✅] registro adulto
[✅] autenticación adulta
[✅] creación infantil como servicio interno
[✅] autenticación infantil
[✅] cambio de PIN infantil
[✅] JWT Access + Refresh
[✅] rotación de Refresh Token
[✅] blacklist
[✅] sesiones diferenciadas Web / Mobile
[✅] protección CSRF en Web
[✅] CORS restringido
[✅] permisos IsAdult / IsChild
[✅] autenticación obligatoria por defecto
[✅] hardening de Django Admin
```

### 12.2. Revisión técnica final

Antes del cierre del desarrollo local se realizó una revisión específica de:

```text
estructura del módulo
settings
modelos
managers
validators
services
tokens
permissions
serializers
views
URLs
Django Admin
tests
secretos y artefactos de debug
```

Como resultado de esta revisión se incorporaron medidas adicionales de hardening:

- autenticación obligatoria por defecto en Django REST Framework;
- restricción de CORS a rutas `/api/*`;
- mitigación temporal para aliases infantiles inexistentes mediante hash dummy;
- respuesta genérica frente a credenciales infantiles inválidas o bloqueadas;
- bloqueo del cambio de password estándar de Django para cuentas `CHILD`.

### 12.3. Validaciones automatizadas

La suite final del módulo contiene:

```text
191 tests
```

La ejecución completa finalizó correctamente:

```text
Found 191 test(s).
Ran 191 tests.
OK
```

También se verificó:

```text
makemigrations --check --dry-run
→ No changes detected

manage.py check
→ System check identified no issues (0 silenced).

git diff --check
→ sin errores
```

### 12.4. Estado del código fuente

La revisión técnica y el hardening final de M1 fueron versionados en el repositorio Git del proyecto.

El commit utilizado para el despliegue y las validaciones finales de staging fue:

```text
e4dbd1b fix: reforzar seguridad del módulo de cuentas
```

Al momento del despliegue se verificó:

```text
rama: main
HEAD: e4dbd1b
origin/main: e4dbd1b
working tree: clean
```

De esta forma, las pruebas realizadas en staging corresponden al mismo estado del código que había superado previamente la suite automatizada y la revisión técnica local.

### 12.5. Validación final en staging

El cierre operativo de M1 se realizó sobre el entorno de staging desplegado en la VPS del proyecto.

Debido a que la base de datos inicial de staging había sido creada antes de incorporar el `AUTH_USER_MODEL` personalizado, se realizó una recreación controlada de PostgreSQL.

Antes de eliminar el volumen anterior se verificó que no existieran datos funcionales que debieran conservarse y se generó un backup preventivo de la base.

Posteriormente se recreó el volumen de PostgreSQL y se comprobó que la nueva base se encontrara completamente vacía antes de aplicar las migraciones.

Las validaciones realizadas fueron:

```text
[✅] deploy controlado del commit e4dbd1b
[✅] backup preventivo de PostgreSQL anterior
[✅] recreación controlada del volumen PostgreSQL
[✅] PostgreSQL healthy
[✅] Redis healthy
[✅] base nueva inicialmente vacía
[✅] rebuild de la imagen del backend
[✅] aplicación de migraciones desde cero
[✅] accounts.0001_initial aplicada correctamente
[✅] migraciones de token_blacklist aplicadas correctamente
[✅] manage.py check sin errores
```

También se verificó directamente el esquema resultante de PostgreSQL.

Las tablas correspondientes al dominio de cuentas se encontraron correctamente creadas:

```text
accounts_user
accounts_childprofile
accounts_childcredential
token_blacklist_outstandingtoken
token_blacklist_blacklistedtoken
```

Se confirmó además que la tabla estándar:

```text
auth_user
```

no existe en la nueva base de datos.

Django fue consultado directamente para verificar la configuración efectiva del modelo de usuario:

```text
AUTH_USER_MODEL=accounts.User
MODEL=accounts.User
TABLE=accounts_user
```

Esto confirma que staging utiliza correctamente el modelo de usuario personalizado implementado durante M1.

### 12.6. Smoke tests

Una vez desplegado el backend se realizaron smoke tests funcionales contra la API real de staging.

#### Cuentas adultas

Se verificaron satisfactoriamente:

```text
[✅] registro de cuenta adulta → HTTP 201
[✅] login Mobile → HTTP 200
[✅] emisión de Access Token
[✅] emisión de Refresh Token
[✅] rotación de Refresh Token
[✅] Refresh Token anterior rechazado → HTTP 401
[✅] logout → HTTP 204
[✅] Refresh Token posterior al logout rechazado → HTTP 401
```

De esta forma se comprobó el funcionamiento real de:

```text
login
  ↓
Access + Refresh
  ↓
rotación
  ↓
blacklist
  ↓
logout
```

#### Cuentas infantiles

La identidad infantil de prueba fue creada utilizando el servicio interno `register_child()`, ya que la creación pública de menores mediante API se encuentra deliberadamente fuera del alcance de M1.

Se verificó:

```text
[✅] creación de User tipo CHILD
[✅] creación de ChildProfile
[✅] creación de ChildCredential
[✅] password estándar de Django inutilizable
[✅] login infantil Mobile → HTTP 200
[✅] emisión de Access Token
[✅] emisión de Refresh Token
```

También se validaron los permisos asociados al tipo de usuario:

```text
JWT ADULT → cambio de PIN infantil → HTTP 403
JWT CHILD → cambio de PIN infantil → HTTP 204
```

Después del cambio de PIN:

```text
PIN anterior → HTTP 400
PIN nuevo → HTTP 200
failed_attempts=0
locked=False
PIN nuevo válido=True
PIN anterior válido=False
```

Esto confirma que el cambio de PIN, la autorización por rol y el restablecimiento del contador de intentos funcionan correctamente en staging.

#### Sesiones Web y CSRF

También se validó específicamente el flujo Web:

```text
login Web sin CSRF → HTTP 403
login Web con CSRF → HTTP 200
Access Token presente en response body
Refresh Token ausente del response body
Refresh Token almacenado en cookie
cookie HttpOnly=True
Path=/api/v1/accounts/session/
SameSite=Lax
```

Estas pruebas validan el contrato implementado por el backend para sesiones Web.

La integración final desde un navegador real sobre diferentes sitios/orígenes continuará dependiendo de la configuración definitiva de HTTPS y cookies `Secure`, aspecto que permanece fuera del alcance de M1.

### 12.7. Validación de recuperación después de reboot

Como última prueba operativa se realizó un reboot completo de la VPS.

Después del reinicio se comprobó:

```text
[✅] Tailscale iniciado correctamente
[✅] IP privada Tailscale disponible
[✅] heykids-staging.service habilitado
[✅] heykids-staging.service activo
[✅] ExecStart finalizado correctamente
[✅] PostgreSQL recuperado automáticamente
[✅] Redis recuperado automáticamente
[✅] backend recuperado automáticamente
[✅] PostgreSQL healthy
[✅] Redis healthy
[✅] backend healthy
[✅] backend publicado únicamente sobre la IP Tailscale
[✅] PostgreSQL sin puerto publicado al host
[✅] Redis sin puerto publicado al host
[✅] /health/ → HTTP 200
```

La respuesta del healthcheck posterior al reboot fue:

```json
{
  "status": "ok",
  "services": {
    "django": "ok",
    "postgres": "ok",
    "redis": "ok"
  }
}
```

Además se realizó un nuevo login adulto después del reboot:

```text
HTTP 200
Access Token emitido=True
Refresh Token emitido=True
user_type=ADULT
```

Esto permitió comprobar no solo la disponibilidad de los servicios, sino también la persistencia real de PostgreSQL y el correcto funcionamiento de `accounts` después de un reinicio completo de infraestructura.

Finalizadas las pruebas, todos los usuarios y tokens creados exclusivamente para los smoke tests fueron eliminados.

Se verificó:

```text
smoke_users_remaining=0
```

y posteriormente:

```text
healthcheck=ok
django=ok
postgres=ok
redis=ok
```

### 12.8. Criterio de aceptación final

Los criterios definidos para el cierre de M1 quedaron cumplidos:

```text
[✅] código funcional terminado
[✅] revisión técnica terminada
[✅] documentación técnica creada
[✅] suite automatizada completa: 191 tests
[✅] código desplegado en staging
[✅] PostgreSQL recreado de manera controlada
[✅] migraciones aplicadas correctamente
[✅] modelo custom User validado
[✅] smoke tests satisfactorios
[✅] sesiones Adult validadas
[✅] sesiones Child validadas
[✅] permisos por tipo de usuario validados
[✅] protección CSRF Web validada
[✅] reboot de VPS satisfactorio
[✅] servicios recuperados automáticamente
[✅] persistencia de PostgreSQL validada
[✅] healthcheck satisfactorio después del reboot
[✅] datos temporales de smoke eliminados
```

### 12.9. Estado final de M1

A partir de las validaciones funcionales, técnicas y operativas realizadas, el milestone:

```text
M1 — Backend Foundation & Accounts
```

queda formalmente:

```text
CERRADO
```

M1 deja disponible una plataforma base capaz de proporcionar:

```text
identidad
   ↓
autenticación
   ↓
gestión de sesión
   ↓
autorización básica
```

sobre un backend desplegado y una infraestructura de staging reproducible y validada.

Esta base permite que los siguientes módulos del sistema utilicen una identidad y un mecanismo de autenticación establecidos sin tener que volver a resolver estos fundamentos.

El siguiente dominio funcional previsto es `families`. Su diseño e implementación corresponden a un milestone posterior y quedan expresamente fuera del alcance de M1.

