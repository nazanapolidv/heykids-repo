import { beforeEach, describe, expect, it } from 'vitest';
import { jsonResponse, mockFetch } from '../../../test/http';
import { cachedRead, clearReadCache } from '../../../shared/api/readCache';
import { familyService } from './familyService';

const BASE = '/v1/families/fam-1';

// Deja algo en la caché de lecturas y devuelve cuántas veces se leyó de verdad.
async function primeCache() {
  let loads = 0;
  const read = () => cachedRead('contacts:blocks:c1', async () => ++loads);
  await read();
  return { read, loads: () => loads };
}

beforeEach(() => {
  clearReadCache();
});

describe('familyService — gestión estructural', () => {
  it('transferPrimary manda el relationship_id del SECONDARY al endpoint del hijo', async () => {
    const calls = mockFetch(() => jsonResponse(200, { id: 'rel-2', role: 'PRIMARY' }));

    const result = await familyService.transferPrimary('fam-1', 'child-1', 'rel-2');

    expect(calls[0].method).toBe('POST');
    expect(calls[0].url.endsWith(`${BASE}/children/child-1/transfer-primary/`)).toBe(true);
    expect(JSON.parse(calls[0].body!)).toEqual({ relationship_id: 'rel-2' });
    expect(result).toMatchObject({ id: 'rel-2', role: 'PRIMARY' });
  });

  it('archiveFamily hace POST a archive/ y devuelve la Family', async () => {
    const calls = mockFetch(() => jsonResponse(200, { id: 'fam-1', status: 'ARCHIVED' }));

    const result = await familyService.archiveFamily('fam-1');

    expect(calls[0].method).toBe('POST');
    expect(calls[0].url.endsWith(`${BASE}/archive/`)).toBe(true);
    expect(result).toMatchObject({ status: 'ARCHIVED' });
  });

  it('leaveFamily hace POST a leave/ y acepta la respuesta 204 sin cuerpo', async () => {
    const calls = mockFetch(() => jsonResponse(204));

    await expect(familyService.leaveFamily('fam-1')).resolves.toBeUndefined();

    expect(calls[0].method).toBe('POST');
    expect(calls[0].url.endsWith(`${BASE}/leave/`)).toBe(true);
  });

  it.each([
    ['transferPrimary', () => familyService.transferPrimary('fam-1', 'child-1', 'rel-2')],
    ['archiveFamily', () => familyService.archiveFamily('fam-1')],
    ['leaveFamily', () => familyService.leaveFamily('fam-1')],
  ])('%s vacía la caché de lecturas: lo que ve el tutor en Contactos puede haber cambiado', async (_name, run) => {
    mockFetch(() => jsonResponse(200, {}));
    const cache = await primeCache();

    await run();
    await cache.read();

    expect(cache.loads()).toBe(2);
  });

  it.each([
    ['transferPrimary', () => familyService.transferPrimary('fam-1', 'child-1', 'rel-2')],
    ['archiveFamily', () => familyService.archiveFamily('fam-1')],
    ['leaveFamily', () => familyService.leaveFamily('fam-1')],
  ])('%s vacía la caché aunque falle (409), y relanza el error con el mensaje del backend', async (_name, run) => {
    mockFetch(() => jsonResponse(409, { detail: 'La familia no se encuentra activa.' }));
    const cache = await primeCache();

    await expect(run()).rejects.toMatchObject({ status: 409, message: 'La familia no se encuentra activa.' });
    await cache.read();

    expect(cache.loads()).toBe(2);
  });
});
