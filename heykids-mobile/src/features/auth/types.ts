// Login infantil: alias + PIN (contrato real de M1, `accounts`).
// Es el mecanismo de auth implementado en Mobile hasta ahora — el login de
// tutor (email + contraseña) todavía está pendiente en este cliente, no es
// una exclusión permanente: Mobile ADULT sigue en el alcance del producto,
// solo que Mobile CHILD se implementó primero (ver memoria project-mobile-scope).

export interface ChildLoginPayload {
  alias: string;
  pin: string;
}

// Shape exacto que devuelve `POST /v1/accounts/children/login/mobile/`.
// `access` se guarda solo en memoria; `refresh` es lo único que persiste
// (en SecureStore) — ver `tokenStore` y `AuthContext`.
export interface ChildAuthResponse {
  access: string;
  refresh: string;
  user: {
    id: string;
    alias: string;
    user_type: 'CHILD';
  };
}

// Shape de `GET /v1/accounts/me/` (M8): la identidad de la sesión vigente. Sirve
// para ADULT y CHILD; acá solo importa que sea CHILD.
export interface SessionIdentityResponse {
  id: string;
  alias: string;
  user_type: 'ADULT' | 'CHILD';
}

// Estado de sesión que expone `AuthContext` a la UI — no incluye el token,
// ese vive únicamente en `tokenStore` (memoria).
export interface ChildSession {
  user: {
    id: string;
    alias: string;
    userType: 'CHILD';
  };
}
