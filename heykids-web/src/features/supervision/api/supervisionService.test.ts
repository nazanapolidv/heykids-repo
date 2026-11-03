import { describe, expect, it } from 'vitest';
import { jsonResponse, mockFetch } from '../../../test/http';
import { clearReadCache } from '../../../shared/api/readCache';
import { supervisionService } from './supervisionService';

const PAGE = { results: [], next_cursor: null, has_more: false };
const BASE = '/v1/messaging/supervision/children/child-1';

describe('supervisionService', () => {
  it('lista las conversaciones de ESE hijo, con cursor codificado cuando hay', async () => {
    const calls = mockFetch(() => jsonResponse(200, PAGE));

    await supervisionService.listConversations('child-1');
    await supervisionService.listConversations('child-1', 'a b/c=');

    expect(calls[0].url.endsWith(`${BASE}/conversations/`)).toBe(true);
    expect(calls[1].url.endsWith(`${BASE}/conversations/?cursor=a%20b%2Fc%3D`)).toBe(true);
  });

  it('el detalle de una conversación va sin query (el backend rechaza parámetros desconocidos)', async () => {
    const calls = mockFetch(() => jsonResponse(200, {}));

    await supervisionService.getConversation('child-1', 'conv-9');

    expect(calls[0].url.endsWith(`${BASE}/conversations/conv-9/`)).toBe(true);
  });

  it('los mensajes sin opciones piden lo más reciente', async () => {
    const calls = mockFetch(() => jsonResponse(200, PAGE));

    await supervisionService.listMessages('child-1', 'conv-9');

    expect(calls[0].url.endsWith(`${BASE}/conversations/conv-9/messages/`)).toBe(true);
  });

  it('arma before / after / limit', async () => {
    const calls = mockFetch(() => jsonResponse(200, PAGE));

    await supervisionService.listMessages('child-1', 'conv-9', { before: 'c1', limit: 50 });
    await supervisionService.listMessages('child-1', 'conv-9', { after: 'c2' });

    expect(calls[0].url.endsWith('/messages/?before=c1&limit=50')).toBe(true);
    expect(calls[1].url.endsWith('/messages/?after=c2')).toBe(true);
  });

  it('nunca cachea: el contenido es texto descifrado y se vuelve a pedir siempre', async () => {
    clearReadCache();
    const calls = mockFetch(() => jsonResponse(200, PAGE));

    await supervisionService.listMessages('child-1', 'conv-9');
    await supervisionService.listMessages('child-1', 'conv-9');
    await supervisionService.listConversations('child-1');
    await supervisionService.listConversations('child-1');

    expect(calls).toHaveLength(4);
  });
});
