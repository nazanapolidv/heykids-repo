// El Access Token vive en memoria, nunca en localStorage ni en una cookie
// legible por JS (ver docs/m1-backend-foundation-accounts.md §7.6/9.10). Es un
// módulo plano (no un hook) para que apiClient y sessionRefresh lo lean y lo
// cambien de forma síncrona, sin depender de React ni importarse entre sí.
//
// Para entrar o salir de una sesión usá setAccessToken (apiClient), que además
// vacía la caché de lecturas. Esto, a secas, es para renovar el MISMO acceso.

let accessToken: string | null = null;

export const tokenStore = {
  get: (): string | null => accessToken,
  set: (token: string | null): void => {
    accessToken = token;
  },
};
