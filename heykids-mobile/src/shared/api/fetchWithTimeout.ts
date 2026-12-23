// fetch con tiempo máximo de espera. Sin esto, si el servidor no contesta
// (caído, o una red que descarta la conexión en silencio, como la lista de IPs
// autorizadas de producción) la app queda esperando lo que decida el sistema
// operativo —en Android, más de un minuto— y la pantalla parece colgada.

export const REQUEST_TIMEOUT_MS = 15_000;

export class RequestTimeoutError extends Error {
  constructor() {
    super('El servidor tardó demasiado en responder.');
    this.name = 'RequestTimeoutError';
  }
}

export async function fetchWithTimeout(
  url: string,
  init: RequestInit = {},
  timeoutMs: number = REQUEST_TIMEOUT_MS,
): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } catch (error) {
    // Para quien llama es lo mismo que no tener red: no es un ApiError, así
    // que las pantallas muestran su aviso de "No pudimos conectar".
    if (controller.signal.aborted) throw new RequestTimeoutError();
    throw error;
  } finally {
    clearTimeout(timer);
  }
}
