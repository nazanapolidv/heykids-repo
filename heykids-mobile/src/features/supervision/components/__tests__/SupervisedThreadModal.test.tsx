import React from 'react';
import { AppState, type AppStateStatus } from 'react-native';
import { act, create, type ReactTestRenderer } from 'react-test-renderer';

import { tokenStore } from '@/shared/api/tokenStore';
import { callsTo, fakeResponse, installFetch } from '@/shared/testing/http';

import type { SupervisedConversation } from '../../types';
import { PrivacyCover } from '../PrivacyCover';
import { SupervisedThreadModal } from '../SupervisedThreadModal';

jest.mock('@/shared/components/ui/icon-symbol', () => ({ IconSymbol: () => null }));
jest.mock('@/shared/components/Wordmark', () => ({ Wordmark: () => null }));
jest.mock('@/shared/hooks/use-theme-color', () => ({ useThemeColor: () => '#000000' }));

const SUMMARY: SupervisedConversation = {
  id: 'c1',
  conversationType: 'CHILD_CHILD',
  counterpartAlias: 'amiga1',
  createdAt: '2026-11-01T10:00:00Z',
  lastMessageAt: '2026-11-02T10:00:00Z',
};

const DETAIL = {
  id: 'c1',
  conversation_type: 'CHILD_CHILD',
  counterpart_alias: 'amiga1',
  created_at: '2026-11-01T10:00:00Z',
  last_message_at: '2026-11-02T10:00:00Z',
};

function message(sequence: number, senderId: string, body: string) {
  return {
    id: `m${sequence}`,
    conversation_id: 'c1',
    sequence,
    sender_id: senderId,
    body,
    created_at: '2026-11-02T10:00:00Z',
    cursor: `cur-${sequence}`,
  };
}

// El primer render de Modal en jest-expo es lento.
jest.setTimeout(20000);

const NOT_FOUND = { error: { code: 'resource_not_found', detail: 'Recurso no encontrado.' } };

let appStateListener: ((state: AppStateStatus) => void) | null = null;

beforeEach(() => {
  tokenStore.set('access');
  appStateListener = null;
  jest.spyOn(AppState, 'addEventListener').mockImplementation((_type, listener) => {
    appStateListener = listener as (state: AppStateStatus) => void;
    return { remove: () => undefined } as ReturnType<typeof AppState.addEventListener>;
  });
});

afterEach(() => {
  jest.restoreAllMocks();
});

function allText(renderer: ReactTestRenderer): string {
  return renderer.root
    .findAll((node) => (node.type as unknown) === 'Text')
    .map((node) => node.children.filter((child) => typeof child === 'string').join(''))
    .join(' | ');
}

async function mountThread({ fromAlert = false } = {}) {
  let renderer!: ReactTestRenderer;
  await act(async () => {
    renderer = create(
      <SupervisedThreadModal
        childId="kid1"
        childAlias="kid1"
        conversation={SUMMARY}
        onClose={() => undefined}
        fromAlert={fromAlert}
      />
    );
  });
  return renderer;
}

function pressByText(renderer: ReactTestRenderer, label: string) {
  const textNode = renderer.root.find(
    (node) => (node.type as unknown) === 'Text' && node.children.includes(label)
  );
  let node = textNode.parent;
  while (node && typeof node.props.onPress !== 'function') node = node.parent;
  if (!node) throw new Error(`Sin botón para "${label}"`);
  return node.props.onPress();
}

describe('SupervisedThreadModal', () => {
  it('muestra el hilo descifrado, con quién escribió cada mensaje', async () => {
    installFetch((url) =>
      url.includes('/messages/')
        ? fakeResponse(200, {
            results: [message(1, 'kid1', 'hola'), message(2, 'other', 'todo bien?')],
            next_cursor: null,
            has_more: false,
          })
        : fakeResponse(200, DETAIL)
    );

    const renderer = await mountThread();
    const text = allText(renderer);

    expect(text).toContain('hola');
    expect(text).toContain('todo bien?');
    expect(text).toContain('@kid1');
    expect(text).toContain('Chat con @amiga1');
    expect(text).toContain('Solo lectura');
  });

  it('abierto desde una alerta avisa que un mensaje bloqueado no aparece en el historial', async () => {
    installFetch((url) =>
      url.includes('/messages/')
        ? fakeResponse(200, { results: [message(1, 'kid1', 'hola')], next_cursor: null, has_more: false })
        : fakeResponse(200, DETAIL)
    );

    const fromAlert = allText(await mountThread({ fromAlert: true }));
    expect(fromAlert).toContain('Si el mensaje que la originó fue bloqueado, no aparece');
    expect(fromAlert).toContain('hola');

    const fromList = allText(await mountThread());
    expect(fromList).not.toContain('Si el mensaje que la originó fue bloqueado');
  });

  it('si al actualizar se perdió el acceso (404), descarta TODO lo mostrado', async () => {
    let revoked = false;
    installFetch((url) => {
      if (revoked) return fakeResponse(404, NOT_FOUND);
      return url.includes('/messages/')
        ? fakeResponse(200, { results: [message(1, 'kid1', 'secreto')], next_cursor: null, has_more: false })
        : fakeResponse(200, DETAIL);
    });

    const renderer = await mountThread();
    expect(allText(renderer)).toContain('secreto');

    revoked = true;
    await act(async () => {
      await pressByText(renderer, 'Actualizar');
    });

    const text = allText(renderer);
    expect(text).not.toContain('secreto');
    expect(text).toContain('ya no tenés acceso');
  });

  it('al perder el acceso avisa a la pantalla para que revalide; un fallo de red no', async () => {
    let respond: 'ok' | 'down' | 'revoked' = 'ok';
    installFetch((url) => {
      if (respond === 'down') throw new TypeError('Network request failed');
      if (respond === 'revoked') return fakeResponse(404, NOT_FOUND);
      return url.includes('/messages/')
        ? fakeResponse(200, { results: [message(1, 'kid1', 'hola')], next_cursor: null, has_more: false })
        : fakeResponse(200, DETAIL);
    });
    const onAccessLost = jest.fn();
    let renderer!: ReactTestRenderer;
    await act(async () => {
      renderer = create(
        <SupervisedThreadModal
          childId="kid1"
          childAlias="kid1"
          conversation={SUMMARY}
          onClose={() => undefined}
          onAccessLost={onAccessLost}
        />
      );
    });

    respond = 'down';
    await act(async () => {
      await pressByText(renderer, 'Actualizar');
    });
    expect(onAccessLost).not.toHaveBeenCalled();
    expect(allText(renderer)).toContain('hola');

    respond = 'revoked';
    await act(async () => {
      await pressByText(renderer, 'Actualizar');
    });
    expect(onAccessLost).toHaveBeenCalledTimes(1);
  });

  it('actualizar pide solo lo posterior al último mensaje visto', async () => {
    const fetchMock = installFetch((url) =>
      url.includes('/messages/')
        ? fakeResponse(200, {
            results: url.includes('after=') ? [message(3, 'other', 'nuevo')] : [message(2, 'kid1', 'viejo')],
            next_cursor: null,
            has_more: false,
          })
        : fakeResponse(200, DETAIL)
    );

    const renderer = await mountThread();
    await act(async () => {
      await pressByText(renderer, 'Actualizar');
    });

    const messageCalls = callsTo(fetchMock, '/messages/').map(([url]) => String(url));
    expect(messageCalls[1]).toContain('after=cur-2');
    expect(allText(renderer)).toContain('nuevo');
  });

  it('fuera de primer plano tapa el contenido y al volver revalida con el servidor', async () => {
    const fetchMock = installFetch((url) =>
      url.includes('/messages/')
        ? fakeResponse(200, { results: [message(1, 'kid1', 'hola')], next_cursor: null, has_more: false })
        : fakeResponse(200, DETAIL)
    );

    const renderer = await mountThread();
    expect(renderer.root.findAllByType(PrivacyCover)).toHaveLength(0);

    await act(async () => {
      appStateListener?.('inactive');
    });
    expect(renderer.root.findAllByType(PrivacyCover)).toHaveLength(1);

    const before = callsTo(fetchMock, '/messages/').length;
    await act(async () => {
      appStateListener?.('active');
    });
    expect(renderer.root.findAllByType(PrivacyCover)).toHaveLength(0);
    expect(callsTo(fetchMock, '/messages/').length).toBe(before + 1);
  });

  it('cerrado no pide nada', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, {}));
    await act(async () => {
      create(<SupervisedThreadModal childId="kid1" childAlias="kid1" conversation={null} onClose={() => undefined} />);
    });

    expect(fetchMock).not.toHaveBeenCalled();
  });
});
