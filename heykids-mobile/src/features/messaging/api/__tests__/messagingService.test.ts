import { tokenStore } from '@/shared/api/tokenStore';
import { bodyOf, callsTo, fakeResponse, installFetch } from '@/shared/testing/http';

import { mapMessage, messagingService } from '../messagingService';

const MESSAGE_DTO = {
  id: 'm1',
  conversation_id: 'c1',
  sequence: 3,
  body: 'Hola',
  sent_by_me: true,
  client_message_id: 'cm1',
  created_at: '2026-10-11T12:00:00Z',
  cursor: 'cursor-3',
};

function pageOf(results: unknown[], extra: Record<string, unknown> = {}) {
  return { results, next_cursor: null, has_more: false, ...extra };
}

beforeEach(() => {
  tokenStore.set('access');
});

describe('mapMessage', () => {
  it('pasa de snake_case a camelCase sin perder campos', () => {
    expect(mapMessage(MESSAGE_DTO)).toEqual({
      id: 'm1',
      conversationId: 'c1',
      sequence: 3,
      body: 'Hola',
      sentByMe: true,
      clientMessageId: 'cm1',
      createdAt: '2026-10-11T12:00:00Z',
      cursor: 'cursor-3',
    });
  });

  it('client_message_id null (mensaje ajeno) se conserva como null', () => {
    expect(mapMessage({ ...MESSAGE_DTO, sent_by_me: false, client_message_id: null }).clientMessageId).toBeNull();
  });
});

describe('listMessages — ruta según el canal', () => {
  it('por defecto usa /conversations/ (CHILD↔CHILD)', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, pageOf([MESSAGE_DTO])));

    await messagingService.listMessages('c1');

    expect(callsTo(fetchMock, '/v1/messaging/conversations/c1/messages/')).toHaveLength(1);
  });

  it("channel 'adult' usa /adult-conversations/ (CHILD↔tutor)", async () => {
    const fetchMock = installFetch(() => fakeResponse(200, pageOf([])));

    await messagingService.listMessages('c9', { channel: 'adult' });

    expect(callsTo(fetchMock, '/v1/messaging/adult-conversations/c9/messages/')).toHaveLength(1);
  });

  it('arma la query con before / after / limit', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, pageOf([])));

    await messagingService.listMessages('c1', { after: 'cur-a', limit: 50 });
    await messagingService.listMessages('c1', { before: 'cur-b' });

    const urls = (fetchMock.mock.calls as [string][]).map(([u]) => u);
    expect(urls[0]).toContain('?after=cur-a&limit=50');
    expect(urls[1]).toContain('?before=cur-b');
  });

  it('devuelve la página mapeada con su cursor de paginación', async () => {
    installFetch(() => fakeResponse(200, pageOf([MESSAGE_DTO], { next_cursor: 'sig', has_more: true })));

    const page = await messagingService.listMessages('c1');

    expect(page.results[0].conversationId).toBe('c1');
    expect(page.nextCursor).toBe('sig');
    expect(page.hasMore).toBe(true);
  });
});

describe('sendMessage', () => {
  it('manda body + client_message_id y devuelve el mensaje mapeado', async () => {
    const fetchMock = installFetch(() => fakeResponse(201, MESSAGE_DTO));

    const sent = await messagingService.sendMessage('c1', 'Hola', 'id-del-intento');

    const [call] = callsTo(fetchMock, '/v1/messaging/conversations/c1/messages/');
    const body = bodyOf(call) as { body: string; client_message_id: string };
    expect(body.body).toBe('Hola');
    expect(body.client_message_id).toBe('id-del-intento');
    expect(sent.sequence).toBe(3);
  });

  it('no inventa un id propio: reenviar con el mismo id manda el mismo id (replay)', async () => {
    const fetchMock = installFetch(() => fakeResponse(201, MESSAGE_DTO));

    await messagingService.sendMessage('c1', 'uno', 'mismo-id');
    await messagingService.sendMessage('c1', 'uno', 'mismo-id');

    const ids = (fetchMock.mock.calls as [string, RequestInit][]).map(([, init]) => JSON.parse(init.body as string).client_message_id);
    expect(ids).toEqual(['mismo-id', 'mismo-id']);
  });

  it("channel 'adult' publica en /adult-conversations/", async () => {
    const fetchMock = installFetch(() => fakeResponse(201, MESSAGE_DTO));

    await messagingService.sendMessage('c9', 'Hola mamá', 'id-1', 'adult');

    expect(callsTo(fetchMock, '/v1/messaging/adult-conversations/c9/messages/')).toHaveLength(1);
  });
});

describe('tutores (M4.5)', () => {
  const COUNTERPART_DTO = {
    adult_id: 'a1',
    alias: 'parent1',
    conversation_id: null,
    communication_enabled: true,
    last_message_at: null,
  };

  it('listAdultCounterparts mapea el contrato real', async () => {
    installFetch(() => fakeResponse(200, pageOf([COUNTERPART_DTO])));

    const page = await messagingService.listAdultCounterparts();

    expect(page.results).toEqual([
      { adultId: 'a1', alias: 'parent1', conversationId: null, communicationEnabled: true, lastMessageAt: null },
    ]);
  });

  it('listAdultCounterparts codifica el cursor en la URL', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, pageOf([])));

    await messagingService.listAdultCounterparts('a b+c=');

    const [[url]] = fetchMock.mock.calls as [string][];
    expect(url).toContain('/v1/messaging/adult-counterparts/?cursor=a%20b%2Bc%3D');
  });

  it('resolveAdultConversation manda adult_id y devuelve id/createdAt', async () => {
    const fetchMock = installFetch(() =>
      fakeResponse(201, { id: 'conv-1', conversation_type: 'CHILD_ADULT', created_at: '2026-10-11T12:00:00Z' })
    );

    const result = await messagingService.resolveAdultConversation('a1');

    const [call] = callsTo(fetchMock, '/v1/messaging/adult-conversations/resolve/');
    expect(bodyOf(call)).toEqual({ adult_id: 'a1' });
    expect(result).toEqual({ id: 'conv-1', createdAt: '2026-10-11T12:00:00Z' });
  });
});

describe('issueWsTicket', () => {
  it('pide el ticket y devuelve ticket + expiresIn', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, { ticket: 'tk', expires_in: 60 }));

    await expect(messagingService.issueWsTicket()).resolves.toEqual({ ticket: 'tk', expiresIn: 60 });
    expect(callsTo(fetchMock, '/v1/messaging/ws-ticket/')[0][1]?.method).toBe('POST');
  });
});
