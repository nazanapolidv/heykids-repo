import { vi } from 'vitest';

// Apoyo para los tests: respuestas HTTP armadas a mano y un fetch simulado, así
// los servicios y el cliente se prueban de punta a punta sin red.

export function jsonResponse(status: number, body?: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: body === undefined ? {} : { 'content-type': 'application/json' },
  });
}

export interface RecordedCall {
  url: string;
  method: string;
  headers: Record<string, string>;
  body: string | undefined;
  credentials: RequestCredentials | undefined;
}

type Responder = (call: RecordedCall) => Response | Promise<Response>;

// Reemplaza fetch por un simulador que responde con `respond` y registra cada
// llamada. `restoreMocks` (vite.config.ts) lo deshace entre tests.
export function mockFetch(respond: Responder) {
  const calls: RecordedCall[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const call: RecordedCall = {
        url: input,
        method: init.method ?? 'GET',
        headers: (init.headers ?? {}) as Record<string, string>,
        body: init.body as string | undefined,
        credentials: init.credentials,
      };
      calls.push(call);
      return respond(call);
    }),
  );
  return calls;
}
