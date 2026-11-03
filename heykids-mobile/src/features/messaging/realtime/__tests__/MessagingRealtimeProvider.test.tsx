import React from 'react';
import { AppState, type AppStateStatus } from 'react-native';
import { act, create } from 'react-test-renderer';

import { refreshSession } from '@/shared/api/sessionRefresh';
import { tokenStore } from '@/shared/api/tokenStore';
import { bodyOf, callsTo, fakeResponse, installFetch } from '@/shared/testing/http';

import { MessagingRealtimeProvider, useMessagingRealtime } from '../MessagingRealtimeProvider';

jest.mock('@/shared/api/sessionRefresh', () => ({
  ...jest.requireActual('@/shared/api/sessionRefresh'),
  refreshSession: jest.fn(),
}));

const refreshSessionMock = refreshSession as jest.Mock;

const TICKET_PATH = '/v1/messaging/ws-ticket/';
const WS_URL = 'ws://localhost:8000/ws/v1/messaging/';

// --- WebSocket falso ---------------------------------------------------------

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];

  url: string;
  protocols: string[];
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  onerror: (() => void) | null = null;
  send = jest.fn();
  close = jest.fn();

  constructor(url: string, protocols: string[]) {
    this.url = url;
    this.protocols = protocols;
    FakeWebSocket.instances.push(this);
  }

  // Lo que manda el servidor.
  emit(frame: unknown) {
    this.onmessage?.({ data: typeof frame === 'string' ? frame : JSON.stringify(frame) });
  }

  serverClose(code: number) {
    this.onclose?.({ code });
  }
}

const sockets = () => FakeWebSocket.instances;
const lastSocket = () => FakeWebSocket.instances[FakeWebSocket.instances.length - 1];

const MESSAGE_DTO = {
  id: 'm1',
  conversation_id: 'c1',
  sequence: 7,
  body: 'Hola',
  sent_by_me: false,
  client_message_id: null,
  created_at: '2026-10-11T12:00:00Z',
  cursor: 'cur-7',
};

// --- Armado ------------------------------------------------------------------

type Ctx = ReturnType<typeof useMessagingRealtime>;
let latest: Ctx;
let renderer: ReturnType<typeof create> | null;
let appStateHandler: ((state: AppStateStatus) => void) | null;
let appStateRemove: jest.Mock;
let ticketCounter: number;
let ticketResponder: () => Response;

function Probe() {
  latest = useMessagingRealtime();
  return null;
}

// Deja correr lo pendiente (promesas del ticket) sin mover el reloj.
async function settle() {
  await act(async () => {
    await jest.advanceTimersByTimeAsync(0);
  });
}

async function advance(ms: number) {
  await act(async () => {
    await jest.advanceTimersByTimeAsync(ms);
  });
}

async function mount() {
  await act(async () => {
    renderer = create(
      <MessagingRealtimeProvider>
        <Probe />
      </MessagingRealtimeProvider>
    );
  });
  await settle();
}

async function unmount() {
  await act(async () => {
    renderer?.unmount();
  });
  renderer = null;
}

async function becomeReady() {
  await act(async () => {
    lastSocket().emit({ type: 'connection.ready' });
  });
}

async function serverClose(code: number) {
  await act(async () => {
    lastSocket().serverClose(code);
  });
  await settle();
}

beforeEach(() => {
  jest.useFakeTimers();
  FakeWebSocket.instances = [];
  renderer = null;
  appStateHandler = null;
  appStateRemove = jest.fn();
  ticketCounter = 0;
  ticketResponder = () => fakeResponse(200, { ticket: `T${++ticketCounter}`, expires_in: 60 });

  (global as unknown as { WebSocket: unknown }).WebSocket = FakeWebSocket;
  jest.spyOn(Math, 'random').mockReturnValue(0); // sin jitter: los tiempos son exactos
  jest.spyOn(AppState, 'addEventListener').mockImplementation(((_type: string, handler: (s: AppStateStatus) => void) => {
    appStateHandler = handler;
    return { remove: appStateRemove };
  }) as unknown as typeof AppState.addEventListener);

  tokenStore.set('access');
  refreshSessionMock.mockResolvedValue('refreshed');
  installFetch(() => ticketResponder());
});

afterEach(async () => {
  if (renderer) await unmount();
  jest.restoreAllMocks();
  jest.useRealTimers();
});

// --- Pruebas -----------------------------------------------------------------

describe('conexión', () => {
  it('arranca en "connecting" y todavía no abrió ningún socket hasta tener ticket', async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const fetchMock = installFetch(async () => {
      await gate;
      return ticketResponder();
    });

    await act(async () => {
      renderer = create(
        <MessagingRealtimeProvider>
          <Probe />
        </MessagingRealtimeProvider>
      );
    });

    expect(latest.status).toBe('connecting');
    expect(callsTo(fetchMock, TICKET_PATH)).toHaveLength(1);
    expect(sockets()).toHaveLength(0);

    release();
    await settle();
    expect(sockets()).toHaveLength(1);
  });

  it('pide el ticket por POST y abre el socket con el ticket en el subprotocolo, no en la URL', async () => {
    const fetchMock = installFetch(() => ticketResponder());
    await mount();

    const calls = callsTo(fetchMock, TICKET_PATH);
    expect(calls).toHaveLength(1);
    expect(calls[0][1]?.method).toBe('POST');
    expect(bodyOf(calls[0])).toEqual({});

    expect(sockets()).toHaveLength(1);
    expect(sockets()[0].url).toBe(WS_URL);
    expect(sockets()[0].url).not.toContain('T1');
    expect(sockets()[0].protocols).toEqual(['heykids.v1', 'heykids.ticket.T1']);
  });

  it('"connection.ready" pasa a "live" y avisa a quien escucha onReady', async () => {
    await mount();
    const onReady = jest.fn();
    act(() => {
      latest.onReady(onReady);
    });

    expect(latest.status).toBe('connecting');
    await becomeReady();

    expect(latest.status).toBe('live');
    expect(onReady).toHaveBeenCalledTimes(1);
  });

  it('nunca manda frames: cualquier frame de aplicación cerraría con 4400', async () => {
    await mount();
    await becomeReady();
    await act(async () => {
      lastSocket().emit({ type: 'message.created', data: { message: MESSAGE_DTO } });
    });
    await advance(120000);

    expect(sockets()[0].send).not.toHaveBeenCalled();
  });
});

describe('mensajes en vivo', () => {
  it('"message.created" llega mapeado (camelCase) a todos los suscriptos', async () => {
    await mount();
    const a = jest.fn();
    const b = jest.fn();
    act(() => {
      latest.subscribe(a);
      latest.subscribe(b);
    });
    await becomeReady();

    await act(async () => {
      lastSocket().emit({ type: 'message.created', data: { message: MESSAGE_DTO } });
    });

    const expected = {
      id: 'm1',
      conversationId: 'c1',
      sequence: 7,
      body: 'Hola',
      sentByMe: false,
      clientMessageId: null,
      createdAt: '2026-10-11T12:00:00Z',
      cursor: 'cur-7',
    };
    expect(a).toHaveBeenCalledWith(expected);
    expect(b).toHaveBeenCalledWith(expected);
  });

  it('quien se desuscribe deja de recibir; los demás siguen', async () => {
    await mount();
    const gone = jest.fn();
    const stays = jest.fn();
    let unsubscribe!: () => void;
    act(() => {
      unsubscribe = latest.subscribe(gone);
      latest.subscribe(stays);
    });
    await becomeReady();

    act(() => unsubscribe());
    await act(async () => {
      lastSocket().emit({ type: 'message.created', data: { message: MESSAGE_DTO } });
    });

    expect(gone).not.toHaveBeenCalled();
    expect(stays).toHaveBeenCalledTimes(1);
  });

  it('onReady también se puede cancelar', async () => {
    await mount();
    const listener = jest.fn();
    let off!: () => void;
    act(() => {
      off = latest.onReady(listener);
    });
    act(() => off());

    await becomeReady();

    expect(listener).not.toHaveBeenCalled();
  });

  it.each([
    ['JSON inválido', '{no es json'],
    ['tipo desconocido', { type: 'typing.started', data: {} }],
    ['message.created sin mensaje', { type: 'message.created', data: {} }],
    ['message.created sin data', { type: 'message.created' }],
    ['frame sin tipo', {}],
  ])('ignora un frame con %s: no avisa, no cambia el estado, no tira abajo el socket', async (_label, frame) => {
    await mount();
    const listener = jest.fn();
    const onReady = jest.fn();
    act(() => {
      latest.subscribe(listener);
      latest.onReady(onReady);
    });
    await becomeReady();
    onReady.mockClear();

    await act(async () => {
      lastSocket().emit(frame);
    });

    expect(listener).not.toHaveBeenCalled();
    expect(onReady).not.toHaveBeenCalled();
    expect(latest.status).toBe('live');
    expect(lastSocket().close).not.toHaveBeenCalled();
  });

  it('un error del socket no cambia el estado: el motivo llega en onclose', async () => {
    await mount();
    await becomeReady();

    act(() => lastSocket().onerror?.());

    expect(latest.status).toBe('live');
    expect(sockets()).toHaveLength(1);
  });
});

describe('reconexión según el código de cierre', () => {
  it('corte de red (1006): queda "offline" y reconecta al segundo con un ticket NUEVO', async () => {
    const fetchMock = installFetch(() => ticketResponder());
    await mount();
    await becomeReady();

    await serverClose(1006);
    expect(latest.status).toBe('offline');

    await advance(999);
    expect(sockets()).toHaveLength(1);
    await advance(1);
    expect(sockets()).toHaveLength(2);
    expect(callsTo(fetchMock, TICKET_PATH)).toHaveLength(2);
    expect(sockets()[1].protocols).toEqual(['heykids.v1', 'heykids.ticket.T2']);
  });

  it('si reconecta y el servidor confirma, vuelve a "live"', async () => {
    await mount();
    await becomeReady();
    await serverClose(1006);
    await advance(1000);
    expect(latest.status).toBe('connecting');

    await becomeReady();

    expect(latest.status).toBe('live');
  });

  it('fallos seguidos espacian más los intentos: 1 s, 2 s, 4 s, 8 s', async () => {
    await mount();

    for (const [index, delay] of [1000, 2000, 4000, 8000].entries()) {
      await serverClose(1006);
      await advance(delay - 1);
      expect(sockets()).toHaveLength(index + 1);
      await advance(1);
      expect(sockets()).toHaveLength(index + 2);
    }
  });

  it('con un connection.ready la espera vuelve a empezar desde 1 s', async () => {
    await mount();
    await serverClose(1006);
    await advance(1000);
    await serverClose(1006);
    await advance(2000);
    expect(sockets()).toHaveLength(3);

    await becomeReady();
    await serverClose(1006);

    await advance(999);
    expect(sockets()).toHaveLength(3);
    await advance(1);
    expect(sockets()).toHaveLength(4);
  });

  it('la espera normal topa en 15 s y, tras 6 fallos seguidos, sube a 60 s', async () => {
    await mount();

    for (const delay of [1000, 2000, 4000, 8000, 15000, 15000]) {
      await serverClose(1006);
      await advance(delay);
    }
    expect(sockets()).toHaveLength(7);

    await serverClose(1006);
    await advance(59999);
    expect(sockets()).toHaveLength(7);
    await advance(1);
    expect(sockets()).toHaveLength(8);
  });

  it('4403 (no autorizado): no reconecta nunca', async () => {
    await mount();
    await becomeReady();

    await serverClose(4403);
    await advance(10 * 60 * 1000);

    expect(latest.status).toBe('offline');
    expect(sockets()).toHaveLength(1);
  });

  describe('4401 (access vencido o ticket inválido)', () => {
    it('renueva la sesión y reconecta a los 300 ms', async () => {
      await mount();
      await becomeReady();

      await serverClose(4401);
      expect(refreshSessionMock).toHaveBeenCalledTimes(1);

      await advance(299);
      expect(sockets()).toHaveLength(1);
      await advance(1);
      expect(sockets()).toHaveLength(2);
    });

    it('si la sesión ya no es válida, no reconecta (la app vuelve al login)', async () => {
      refreshSessionMock.mockResolvedValue('invalid');
      await mount();
      await becomeReady();

      await serverClose(4401);
      await advance(10 * 60 * 1000);

      expect(refreshSessionMock).toHaveBeenCalledTimes(1);
      expect(sockets()).toHaveLength(1);
    });

    it('si no se pudo renovar por falta de red, reintenta con la espera normal', async () => {
      refreshSessionMock.mockResolvedValue('unavailable');
      await mount();
      await becomeReady();

      await serverClose(4401);
      await advance(999);
      expect(sockets()).toHaveLength(1);
      await advance(1);
      expect(sockets()).toHaveLength(2);
    });

    it('si se desmonta mientras renueva, no reconecta después', async () => {
      let finishRefresh!: (outcome: string) => void;
      refreshSessionMock.mockReturnValue(
        new Promise((resolve) => {
          finishRefresh = resolve;
        })
      );
      await mount();
      await becomeReady();
      await serverClose(4401);

      await unmount();
      await act(async () => {
        finishRefresh('refreshed');
      });
      await advance(10000);

      expect(sockets()).toHaveLength(1);
    });
  });

  it('4429 (límite de frecuencia): espera 15 s', async () => {
    await mount();
    await becomeReady();

    await serverClose(4429);
    await advance(14999);
    expect(sockets()).toHaveLength(1);
    await advance(1);
    expect(sockets()).toHaveLength(2);
  });

  it.each([1009, 4400])('%i (error de protocolo, un bug nuestro): espera 30 s', async (code) => {
    await mount();
    await becomeReady();

    await serverClose(code);
    await advance(29999);
    expect(sockets()).toHaveLength(1);
    await advance(1);
    expect(sockets()).toHaveLength(2);
  });

  it.each([1011, 1013])('%i (servidor reiniciando/saturado): reconecta con la espera normal', async (code) => {
    await mount();
    await becomeReady();

    await serverClose(code);
    await advance(1000);

    expect(sockets()).toHaveLength(2);
  });
});

describe('fallos al pedir el ticket', () => {
  it('un error del servidor deja "offline" y reintenta con la espera normal', async () => {
    ticketResponder = () => fakeResponse(500, { detail: 'boom' });
    await mount();

    expect(latest.status).toBe('offline');
    expect(sockets()).toHaveLength(0);

    ticketResponder = () => fakeResponse(200, { ticket: 'T-ok', expires_in: 60 });
    await advance(999);
    expect(sockets()).toHaveLength(0);
    await advance(1);

    expect(sockets()).toHaveLength(1);
    expect(sockets()[0].protocols).toEqual(['heykids.v1', 'heykids.ticket.T-ok']);
  });

  it('429 (demasiados tickets) espera 15 s', async () => {
    ticketResponder = () => fakeResponse(429, { detail: 'throttled' });
    await mount();

    ticketResponder = () => fakeResponse(200, { ticket: 'T-ok', expires_in: 60 });
    await advance(14999);
    expect(sockets()).toHaveLength(0);
    await advance(1);
    expect(sockets()).toHaveLength(1);
  });

  it('sin red (fetch rechaza): también reintenta, no se queda trabado', async () => {
    const fetchMock = jest.fn().mockRejectedValue(new TypeError('Network request failed'));
    global.fetch = fetchMock as unknown as typeof fetch;
    await mount();
    expect(latest.status).toBe('offline');

    await advance(1000);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('los fallos de ticket también espacian cada vez más (1 s, luego 2 s)', async () => {
    ticketResponder = () => fakeResponse(500, { detail: 'boom' });
    const fetchMock = installFetch(() => ticketResponder());
    await mount();

    await advance(1000);
    expect(callsTo(fetchMock, TICKET_PATH)).toHaveLength(2);
    await advance(1999);
    expect(callsTo(fetchMock, TICKET_PATH)).toHaveLength(2);
    await advance(1);
    expect(callsTo(fetchMock, TICKET_PATH)).toHaveLength(3);
  });
});

describe('una sola conexión', () => {
  it('con el socket abierto no se abre otro', async () => {
    await mount();
    await becomeReady();

    await advance(60000);

    expect(sockets()).toHaveLength(1);
  });

  it('mientras llega el ticket, volver a primer plano no dispara un segundo pedido', async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const fetchMock = installFetch(async () => {
      await gate;
      return ticketResponder();
    });
    await act(async () => {
      renderer = create(
        <MessagingRealtimeProvider>
          <Probe />
        </MessagingRealtimeProvider>
      );
    });

    await act(async () => {
      appStateHandler?.('active');
    });
    await advance(0);
    release();
    await settle();

    expect(callsTo(fetchMock, TICKET_PATH)).toHaveLength(1);
    expect(sockets()).toHaveLength(1);
  });
});

describe('app en primer / segundo plano', () => {
  it('al volver a primer plano con el socket abierto, avisa para reconciliar por REST y no reconecta', async () => {
    await mount();
    await becomeReady();
    const onReady = jest.fn();
    act(() => {
      latest.onReady(onReady);
    });

    await act(async () => {
      appStateHandler?.('active');
    });

    expect(onReady).toHaveBeenCalledTimes(1);
    expect(sockets()).toHaveLength(1);
  });

  it('al volver a primer plano sin socket, reconecta ya, sin esperar el backoff', async () => {
    await mount();
    await serverClose(1006);
    // Hay un reintento de 1 s pendiente, pero todavía no pasó.
    expect(sockets()).toHaveLength(1);

    await act(async () => {
      appStateHandler?.('active');
    });
    await advance(0);

    expect(sockets()).toHaveLength(2);
  });

  it('volver a primer plano reinicia la espera: tras otro corte vuelve a ser de 1 s', async () => {
    await mount();
    for (const delay of [1000, 2000, 4000]) {
      await serverClose(1006);
      await advance(delay);
    }
    expect(sockets()).toHaveLength(4);
    await serverClose(1006);

    await act(async () => {
      appStateHandler?.('active');
    });
    await advance(0);
    expect(sockets()).toHaveLength(5);

    await serverClose(1006);
    await advance(1000);
    expect(sockets()).toHaveLength(6);
  });

  it.each<AppStateStatus>(['background', 'inactive'])('pasar a "%s" no hace nada', async (state) => {
    await mount();
    await becomeReady();
    const onReady = jest.fn();
    act(() => {
      latest.onReady(onReady);
    });

    await act(async () => {
      appStateHandler?.(state);
    });

    expect(onReady).not.toHaveBeenCalled();
    expect(lastSocket().close).not.toHaveBeenCalled();
    expect(sockets()).toHaveLength(1);
  });

  it('tras un 4403 (sin reintento automático), volver a primer plano prueba de nuevo: el servidor decide', async () => {
    await mount();
    await becomeReady();
    await serverClose(4403);
    expect(sockets()).toHaveLength(1);

    await act(async () => {
      appStateHandler?.('active');
    });
    await advance(0);

    expect(sockets()).toHaveLength(2);
  });
});

describe('desmontaje (logout o cierre de la app)', () => {
  it('cierra el socket abierto y deja de escuchar el estado de la app', async () => {
    await mount();
    await becomeReady();
    const socket = lastSocket();

    await unmount();

    expect(socket.close).toHaveBeenCalledTimes(1);
    expect(appStateRemove).toHaveBeenCalledTimes(1);
  });

  it('después de desmontar, un cierre tardío del servidor no reconecta', async () => {
    await mount();
    await becomeReady();
    const socket = lastSocket();
    await unmount();

    await act(async () => {
      socket.serverClose(1006);
    });
    await advance(10 * 60 * 1000);

    expect(sockets()).toHaveLength(1);
  });

  it('con un reintento ya programado, desmontar lo cancela', async () => {
    await mount();
    await serverClose(1006);

    await unmount();
    await advance(10 * 60 * 1000);

    expect(sockets()).toHaveLength(1);
  });

  it('si se desmonta mientras llega el ticket, no abre ningún socket', async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    installFetch(async () => {
      await gate;
      return ticketResponder();
    });
    await act(async () => {
      renderer = create(
        <MessagingRealtimeProvider>
          <Probe />
        </MessagingRealtimeProvider>
      );
    });

    await unmount();
    release();
    await settle();

    expect(sockets()).toHaveLength(0);
  });

  it('si el ticket falla después de desmontar, no programa reintentos', async () => {
    let fail!: () => void;
    const gate = new Promise<void>((resolve) => {
      fail = resolve;
    });
    const fetchMock = installFetch(async () => {
      await gate;
      return fakeResponse(500, { detail: 'boom' });
    });
    await act(async () => {
      renderer = create(
        <MessagingRealtimeProvider>
          <Probe />
        </MessagingRealtimeProvider>
      );
    });

    await unmount();
    fail();
    await settle();
    await advance(10 * 60 * 1000);

    expect(callsTo(fetchMock, TICKET_PATH)).toHaveLength(1);
  });
});

describe('sin provider', () => {
  it('la app sigue andando por polling: estado "offline" y suscripciones inertes', () => {
    let value!: Ctx;
    function Alone() {
      value = useMessagingRealtime();
      return null;
    }
    act(() => {
      create(<Alone />);
    });

    expect(value.status).toBe('offline');
    expect(() => value.subscribe(jest.fn())()).not.toThrow();
    expect(() => value.onReady(jest.fn())()).not.toThrow();
  });
});
