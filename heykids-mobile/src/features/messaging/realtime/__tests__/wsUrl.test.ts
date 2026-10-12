// La URL base sale de variables EXPO_PUBLIC_* leídas al importar el módulo,
// por eso cada caso carga el módulo en aislamiento con su propio entorno.

function wsUrlFor(env: { api?: string; ws?: string }): string {
  const previousApi = process.env.EXPO_PUBLIC_API_BASE_URL;
  const previousWs = process.env.EXPO_PUBLIC_WS_BASE_URL;

  if (env.api === undefined) delete process.env.EXPO_PUBLIC_API_BASE_URL;
  else process.env.EXPO_PUBLIC_API_BASE_URL = env.api;
  if (env.ws === undefined) delete process.env.EXPO_PUBLIC_WS_BASE_URL;
  else process.env.EXPO_PUBLIC_WS_BASE_URL = env.ws;

  let result = '';
  jest.isolateModules(() => {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const { getMessagingWsUrl } = require('../wsUrl') as typeof import('../wsUrl');
    result = getMessagingWsUrl();
  });

  if (previousApi === undefined) delete process.env.EXPO_PUBLIC_API_BASE_URL;
  else process.env.EXPO_PUBLIC_API_BASE_URL = previousApi;
  if (previousWs === undefined) delete process.env.EXPO_PUBLIC_WS_BASE_URL;
  else process.env.EXPO_PUBLIC_WS_BASE_URL = previousWs;

  return result;
}

describe('getMessagingWsUrl', () => {
  it('sin configuración usa localhost:8000 y la ruta en la raíz (sin /api)', () => {
    expect(wsUrlFor({})).toBe('ws://localhost:8000/ws/v1/messaging/');
  });

  it('http -> ws y se saca el /api', () => {
    expect(wsUrlFor({ api: 'http://192.168.0.10:8000/api' })).toBe('ws://192.168.0.10:8000/ws/v1/messaging/');
  });

  it('https -> wss', () => {
    expect(wsUrlFor({ api: 'https://api.heykids.app/api' })).toBe('wss://api.heykids.app/ws/v1/messaging/');
  });

  it('tolera una barra final en la URL de la API', () => {
    expect(wsUrlFor({ api: 'https://api.heykids.app/api/' })).toBe('wss://api.heykids.app/ws/v1/messaging/');
  });

  it('EXPO_PUBLIC_WS_BASE_URL tiene prioridad', () => {
    expect(wsUrlFor({ api: 'http://localhost:8000/api', ws: 'ws://localhost:8001' })).toBe(
      'ws://localhost:8001/ws/v1/messaging/'
    );
  });
});
