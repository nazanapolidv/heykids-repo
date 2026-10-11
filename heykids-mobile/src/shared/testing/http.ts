// Utilidades para pruebas: un `fetch` falso y respuestas mínimas. Solo se
// importan desde archivos de test.

export function fakeResponse(status: number, body?: unknown, statusText = ''): Response {
  const hasBody = body !== undefined;
  return {
    status,
    ok: status >= 200 && status < 300,
    statusText,
    headers: {
      get: (name: string) => (name.toLowerCase() === 'content-type' && hasBody ? 'application/json' : null),
    },
    json: async () => body,
  } as unknown as Response;
}

export type FetchHandler = (url: string, init: RequestInit) => Response | Promise<Response>;

export function installFetch(handler: FetchHandler): jest.Mock {
  const mock = jest.fn(async (input: RequestInfo | URL, init?: RequestInit) => handler(String(input), init ?? {}));
  global.fetch = mock as unknown as typeof fetch;
  return mock;
}

export type FetchCall = [RequestInfo | URL, RequestInit | undefined];

export function callsTo(mock: jest.Mock, urlFragment: string): FetchCall[] {
  return (mock.mock.calls as FetchCall[]).filter(([url]) => String(url).includes(urlFragment));
}

export function bodyOf(call: FetchCall): unknown {
  const raw = call[1]?.body;
  return typeof raw === 'string' ? JSON.parse(raw) : undefined;
}

export function headerOf(call: FetchCall, name: string): string | undefined {
  return (call[1]?.headers as Record<string, string> | undefined)?.[name];
}
