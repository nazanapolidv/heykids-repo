import { describe, expect, it } from 'vitest';
import { jsonResponse, mockFetch } from '../../../test/http';
import { messagingService } from './messagingService';

const PAGE = { results: [], next_cursor: null, has_more: false };
const BASE = '/v1/messaging/adult-conversations';

describe('messagingService', () => {
  it('la bandeja pide la primera página y luego la siguiente con el cursor codificado', async () => {
    const calls = mockFetch(() => jsonResponse(200, PAGE));

    await messagingService.listConversations();
    await messagingService.listConversations('abc+/=');

    expect(calls[0].url.endsWith(`${BASE}/`)).toBe(true);
    expect(calls[1].url.endsWith(`${BASE}/?cursor=abc%2B%2F%3D`)).toBe(true);
  });

  it('los mensajes aceptan before, after y limit', async () => {
    const calls = mockFetch(() => jsonResponse(200, PAGE));

    await messagingService.listMessages('conv-1');
    await messagingService.listMessages('conv-1', { before: 'x', limit: 20 });
    await messagingService.listMessages('conv-1', { after: 'y' });

    expect(calls[0].url.endsWith(`${BASE}/conv-1/messages/`)).toBe(true);
    expect(calls[1].url.endsWith('/messages/?before=x&limit=20')).toBe(true);
    expect(calls[2].url.endsWith('/messages/?after=y')).toBe(true);
  });

  it('el envío manda el texto con su client_message_id (idempotencia)', async () => {
    const calls = mockFetch(() => jsonResponse(201, {}));

    await messagingService.sendMessage('conv-1', 'hola', 'id-1');

    expect(calls[0].method).toBe('POST');
    expect(calls[0].url.endsWith(`${BASE}/conv-1/messages/`)).toBe(true);
    expect(JSON.parse(calls[0].body!)).toEqual({ body: 'hola', client_message_id: 'id-1' });
  });
});
