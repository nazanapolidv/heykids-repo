import { fetchWithTimeout, RequestTimeoutError } from '@/shared/api/fetchWithTimeout';

// fetch que nunca contesta hasta que lo cancelan (como un servidor que
// descarta la conexión en silencio).
function hangingFetch() {
  return jest.fn((_url: string, init?: RequestInit) =>
    new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(new Error('Aborted')));
    }),
  );
}

describe('fetchWithTimeout', () => {
  const originalFetch = global.fetch;

  beforeEach(() => jest.useFakeTimers());
  afterEach(() => {
    jest.useRealTimers();
    global.fetch = originalFetch;
  });

  it('corta la espera y lanza RequestTimeoutError si el servidor no contesta', async () => {
    global.fetch = hangingFetch() as unknown as typeof fetch;
    const pending = fetchWithTimeout('http://x/api', {}, 1000);
    const assertion = expect(pending).rejects.toBeInstanceOf(RequestTimeoutError);
    jest.advanceTimersByTime(1000);
    await assertion;
  });

  it('no corta antes de tiempo', async () => {
    const fetchMock = hangingFetch();
    global.fetch = fetchMock as unknown as typeof fetch;
    let settled = false;
    fetchWithTimeout('http://x/api', {}, 1000).catch(() => {}).finally(() => { settled = true; });
    jest.advanceTimersByTime(999);
    await Promise.resolve();
    expect(settled).toBe(false);
    jest.advanceTimersByTime(1);
  });

  it('devuelve la respuesta si llega a tiempo y le pasa las opciones a fetch', async () => {
    const response = { ok: true } as Response;
    const fetchMock = jest.fn().mockResolvedValue(response);
    global.fetch = fetchMock as unknown as typeof fetch;
    await expect(fetchWithTimeout('http://x/api', { method: 'POST' }, 1000)).resolves.toBe(response);
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: 'POST' });
    expect(fetchMock.mock.calls[0][1].signal).toBeDefined();
  });

  it('un error de red común se propaga tal cual (no es timeout)', async () => {
    const networkError = new TypeError('Network request failed');
    global.fetch = jest.fn().mockRejectedValue(networkError) as unknown as typeof fetch;
    await expect(fetchWithTimeout('http://x/api', {}, 1000)).rejects.toBe(networkError);
  });
});
