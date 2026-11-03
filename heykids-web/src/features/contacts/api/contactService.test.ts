import { beforeEach, describe, expect, it } from 'vitest';
import { jsonResponse, mockFetch } from '../../../test/http';
import { clearReadCache } from '../../../shared/api/readCache';
import { contactService } from './contactService';

function page(results: unknown[], next: string | null = null) {
  return { count: results.length, next, previous: null, results };
}

beforeEach(() => {
  clearReadCache();
});

describe('contactService', () => {
  describe('lecturas', () => {
    it('recorre las páginas por número hasta que no hay `next`', async () => {
      const calls = mockFetch((call) => {
        if (call.url.endsWith('?page=1')) return jsonResponse(200, page([{ id: 'b1' }], 'next'));
        if (call.url.endsWith('?page=2')) return jsonResponse(200, page([{ id: 'b2' }], null));
        return jsonResponse(500);
      });

      const blocks = await contactService.listChildBlocks('child-1');

      expect(blocks.map((b) => (b as unknown as { id: string }).id)).toEqual(['b1', 'b2']);
      expect(calls).toHaveLength(2);
      expect(calls[0].url.endsWith('/v1/contacts/children/child-1/blocks/?page=1')).toBe(true);
    });

    it('corta en 5 páginas aunque el backend siga diciendo que hay más', async () => {
      const calls = mockFetch(() => jsonResponse(200, page([{ id: 'x' }], 'siempre-hay-mas')));

      await contactService.listChildRelationships('child-1');

      expect(calls).toHaveLength(5);
    });

    it('una segunda lectura igual sale de la caché y no vuelve a pedir', async () => {
      const calls = mockFetch(() => jsonResponse(200, page([])));

      await contactService.listChildBlocks('child-1');
      await contactService.listChildBlocks('child-1');
      await contactService.listPendingApprovals();
      await contactService.listPendingApprovals();

      expect(calls).toHaveLength(2);
    });

    it('la caché es por hijo y por tipo de listado', async () => {
      const calls = mockFetch(() => jsonResponse(200, page([])));

      await contactService.listChildBlocks('child-1');
      await contactService.listChildBlocks('child-2');
      await contactService.listChildRequests('child-1');
      await contactService.listChildRelationships('child-1');

      expect(calls).toHaveLength(4);
    });
  });

  describe('escrituras', () => {
    it.each([
      ['approveContactRequest', 'ap-1', '/v1/contacts/approvals/ap-1/approve/'],
      ['rejectContactRequest', 'ap-1', '/v1/contacts/approvals/ap-1/reject/'],
      ['resolveBlock', 'bl-1', '/v1/contacts/blocks/bl-1/resolve/'],
      ['revokeRelationship', 'rel-1', '/v1/contacts/relationships/rel-1/revoke/'],
    ] as const)('%s hace POST a su endpoint', async (method, id, path) => {
      const calls = mockFetch(() => jsonResponse(200, {}));

      await contactService[method](id);

      expect(calls[0].method).toBe('POST');
      expect(calls[0].url.endsWith(path)).toBe(true);
    });

    it('después de escribir, la próxima lectura va al servidor y ve el cambio', async () => {
      let pending = [{ id: 'ap-1' }];
      const calls = mockFetch((call) =>
        call.method === 'POST' ? jsonResponse(200, {}) : jsonResponse(200, page(pending)),
      );

      const before = await contactService.listPendingApprovals();
      pending = [];
      await contactService.approveContactRequest('ap-1');
      const after = await contactService.listPendingApprovals();

      expect(before.results).toHaveLength(1);
      expect(after.results).toHaveLength(0);
      expect(calls.filter((c) => c.method === 'GET')).toHaveLength(2);
    });

    it('aunque la escritura falle (409: el estado ya cambió), la caché se vacía igual', async () => {
      const calls = mockFetch((call) =>
        call.method === 'POST' ? jsonResponse(409, { detail: 'Ya resuelta.' }) : jsonResponse(200, page([])),
      );

      await contactService.listPendingApprovals();
      await expect(contactService.approveContactRequest('ap-1')).rejects.toMatchObject({ status: 409 });
      await contactService.listPendingApprovals();

      expect(calls.filter((c) => c.method === 'GET')).toHaveLength(2);
    });
  });
});
