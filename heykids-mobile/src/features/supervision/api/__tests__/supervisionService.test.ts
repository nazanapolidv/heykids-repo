import { ApiError } from '@/shared/api/apiClient';
import { tokenStore } from '@/shared/api/tokenStore';
import { callsTo, fakeResponse, installFetch } from '@/shared/testing/http';

import {
  FEATURE_DISABLED_MESSAGE,
  NOT_AVAILABLE_MESSAGE,
  describeSupervisionError,
  isFeatureDisabled,
  isNotAvailable,
} from '../../errors';
import { conversationTypeLabel } from '../../conversationTypeLabel';
import { supervisionService } from '../supervisionService';

const BASE = '/v1/messaging/supervision/children';

const CONVERSATION_DTO = {
  id: 'c1',
  conversation_type: 'CHILD_CHILD',
  counterpart_alias: 'amiga1',
  created_at: '2026-11-01T10:00:00Z',
  last_message_at: '2026-11-02T10:00:00Z',
};

const MESSAGE_DTO = {
  id: 'm1',
  conversation_id: 'c1',
  sequence: 7,
  sender_id: 'kid1',
  body: 'hola',
  created_at: '2026-11-02T10:00:00Z',
  cursor: 'cur-7',
};

beforeEach(() => {
  tokenStore.set('access');
});

describe('supervisionService', () => {
  it('lista conversaciones del hijo pedido y mapea a camelCase', async () => {
    const fetchMock = installFetch(() =>
      fakeResponse(200, { results: [CONVERSATION_DTO], next_cursor: 'next', has_more: true })
    );

    const page = await supervisionService.listConversations('kid1');

    expect(String(fetchMock.mock.calls[0][0])).toMatch(new RegExp(`${BASE}/kid1/conversations/$`));
    expect(fetchMock.mock.calls[0][1]?.method).toBe('GET');
    expect(page).toEqual({
      results: [
        {
          id: 'c1',
          conversationType: 'CHILD_CHILD',
          counterpartAlias: 'amiga1',
          createdAt: '2026-11-01T10:00:00Z',
          lastMessageAt: '2026-11-02T10:00:00Z',
        },
      ],
      nextCursor: 'next',
      hasMore: true,
    });
  });

  it('la página siguiente manda el cursor tal cual, codificado', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, { results: [], next_cursor: null, has_more: false }));

    await supervisionService.listConversations('kid1', 'a+b/c=');

    expect(String(fetchMock.mock.calls[0][0])).toContain(`${BASE}/kid1/conversations/?cursor=a%2Bb%2Fc%3D`);
  });

  it('el detalle va sin query (el backend rechaza parámetros desconocidos)', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, CONVERSATION_DTO));

    const detail = await supervisionService.getConversation('kid1', 'c1');

    expect(String(fetchMock.mock.calls[0][0])).toMatch(new RegExp(`${BASE}/kid1/conversations/c1/$`));
    expect(detail.counterpartAlias).toBe('amiga1');
  });

  it('mensajes: sin opciones pide lo más reciente; con before/after/limit los manda', async () => {
    const fetchMock = installFetch(() =>
      fakeResponse(200, { results: [MESSAGE_DTO], next_cursor: null, has_more: false })
    );

    const page = await supervisionService.listMessages('kid1', 'c1');
    await supervisionService.listMessages('kid1', 'c1', { before: 'cur-1', limit: 20 });
    await supervisionService.listMessages('kid1', 'c1', { after: 'cur-7' });

    const urls = callsTo(fetchMock, '/messages/').map(([url]) => String(url));
    expect(urls[0]).toMatch(/\/conversations\/c1\/messages\/$/);
    expect(urls[1]).toContain('/messages/?before=cur-1&limit=20');
    expect(urls[2]).toContain('/messages/?after=cur-7');
    expect(page.results[0]).toEqual({
      id: 'm1',
      conversationId: 'c1',
      sequence: 7,
      senderId: 'kid1',
      body: 'hola',
      createdAt: '2026-11-02T10:00:00Z',
      cursor: 'cur-7',
    });
  });
});

describe('errores de supervisión (adenda M8.4)', () => {
  const disabled = new ApiError(403, 'x', { error: { code: 'feature_disabled', detail: 'x' } });
  const notFound = new ApiError(404, 'x', { error: { code: 'resource_not_found', detail: 'x' } });
  const notAdult = new ApiError(403, 'x', { error: { code: 'role_not_allowed', detail: 'x' } });
  const server = new ApiError(500, 'Error del servidor.', {});

  it('403 feature_disabled = función apagada, con su propio mensaje', () => {
    expect(isFeatureDisabled(disabled)).toBe(true);
    expect(describeSupervisionError(disabled)).toBe(FEATURE_DISABLED_MESSAGE);
  });

  it('404 y otros 403 = "no disponible", sin adivinar si fue revocación o inexistencia', () => {
    expect(isNotAvailable(notFound)).toBe(true);
    expect(isNotAvailable(notAdult)).toBe(true);
    expect(isFeatureDisabled(notFound)).toBe(false);
    expect(describeSupervisionError(notFound)).toBe(NOT_AVAILABLE_MESSAGE);
  });

  it('5xx o sin red no es "no disponible": se muestra el error y se puede reintentar', () => {
    expect(isNotAvailable(server)).toBe(false);
    expect(describeSupervisionError(server)).toBe('Error del servidor.');
    expect(describeSupervisionError(new TypeError('Network request failed'))).toBe(
      'No pudimos conectar. Probá de nuevo.'
    );
  });
});

describe('conversationTypeLabel', () => {
  it('traduce los dos tipos que serializa el backend y no rompe con uno nuevo', () => {
    expect(conversationTypeLabel('CHILD_CHILD')).toBe('Con otro chico o chica');
    expect(conversationTypeLabel('CHILD_ADULT')).toBe('Con un adulto');
    expect(conversationTypeLabel('CHILD_GROUP')).toBe('Conversación');
  });
});
