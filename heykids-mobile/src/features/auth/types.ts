// Login de Mobile contra el contrato real de M1 (`accounts`): el chico entra
// con alias + PIN y el tutor con email + contraseña. Cada uno tiene su área de
// rutas propia — `(child)` y `tutor/` — y nunca se mezclan (M8 §7).

export type UserType = 'CHILD' | 'ADULT';

export interface ChildLoginPayload {
  alias: string;
  pin: string;
}

export interface AdultLoginPayload {
  email: string;
  password: string;
}

// Shape exacto que devuelven `POST /v1/accounts/children/login/mobile/` y
// `POST /v1/accounts/adults/login/mobile/`. `access` se guarda solo en memoria;
// `refresh` es lo único que persiste (en SecureStore) — ver `tokenStore` y
// `AuthContext`.
export interface AuthResponse {
  access: string;
  refresh: string;
  user: {
    id: string;
    alias: string;
    user_type: UserType;
  };
}

// Shape de `GET /v1/accounts/me/` (M8): la identidad de la sesión vigente.
export interface SessionIdentityResponse {
  id: string;
  alias: string;
  user_type: UserType;
}

// Estado de sesión que expone `AuthContext` a la UI — no incluye el token,
// ese vive únicamente en `tokenStore` (memoria). `userType` decide a qué área
// de la app se entra.
export interface Session {
  user: {
    id: string;
    alias: string;
    userType: UserType;
  };
}
