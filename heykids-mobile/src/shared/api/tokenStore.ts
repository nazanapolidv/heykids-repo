// Contrato de sesión M1: el Access Token vive únicamente en memoria (nunca
// se persiste) y se descarta al cerrar la app. El Refresh Token es lo único
// que se guarda en disco (SecureStore, ver `features/auth/context/AuthContext`).
// Es un módulo plano (no un hook) para que `apiClient` pueda leerlo de forma
// síncrona sin depender de React.

let accessToken: string | null = null;

export const tokenStore = {
  get: (): string | null => accessToken,
  set: (token: string | null): void => {
    accessToken = token;
  },
};
