import { describe, expect, it } from 'vitest';
import { jsonResponse, mockFetch } from '../../../test/http';
import { adultsService } from './adultsService';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function page(results: unknown[], next: string | null = null) {
  return { count: results.length, next, previous: null, results };
}

const OK = { id: 'r1', status: 'PENDING', operation: 'ADD', replayed: false };

describe('adultsService — lecturas', () => {
  it('recorre las páginas por número hasta que no hay `next`', async () => {
    const calls = mockFetch((call) => {
      if (call.url.endsWith('?page=1')) return jsonResponse(200, page([{ id: 'a' }], 'next'));
      if (call.url.endsWith('?page=2')) return jsonResponse(200, page([{ id: 'b' }], null));
      return jsonResponse(500);
    });

    const result = await adultsService.listChildRelationships('child-1');

    expect(result.map((item) => item.id)).toEqual(['a', 'b']);
    expect(calls.map((call) => call.url.split('/v1')[1])).toEqual([
      '/contacts/adult/children/child-1/relationships/?page=1',
      '/contacts/adult/children/child-1/relationships/?page=2',
    ]);
  });

  it('corta en 5 páginas aunque el backend siga diciendo que hay más', async () => {
    const calls = mockFetch(() => jsonResponse(200, page([{ id: 'x' }], 'siempre-hay-mas')));

    await adultsService.listChildRequests('child-1');

    expect(calls).toHaveLength(5);
  });

  it('cada lectura va al servidor: no hay caché que muestre una lista vieja', async () => {
    const calls = mockFetch(() => jsonResponse(200, page([])));

    await adultsService.listChildRequests('child-1');
    await adultsService.listChildRequests('child-1');
    await adultsService.listInvitations();
    await adultsService.listInvitations();

    expect(calls).toHaveLength(4);
  });

  it('pide solicitudes, autorizaciones e invitaciones a sus rutas', async () => {
    const calls = mockFetch(() => jsonResponse(200, page([])));

    await adultsService.listChildRequests('c1');
    await adultsService.listChildRelationships('c1');
    await adultsService.listInvitations();

    expect(calls.map((call) => call.url.split('/contacts/adult')[1])).toEqual([
      '/children/c1/requests/?page=1',
      '/children/c1/relationships/?page=1',
      '/invitations/?page=1',
    ]);
  });

  it('un error en la segunda página no devuelve una lista parcial', async () => {
    mockFetch((call) =>
      call.url.endsWith('?page=1') ? jsonResponse(200, page([{ id: 'a' }], 'next')) : jsonResponse(429, { detail: 'x' }),
    );

    await expect(adultsService.listChildRelationships('c1')).rejects.toMatchObject({ status: 429 });
  });
});

describe('adultsService — escrituras', () => {
  it('requestAuthorization manda familia, hijo y adulto con un operation_id UUID', async () => {
    const calls = mockFetch(() => jsonResponse(201, OK));

    const result = await adultsService.requestAuthorization({ familyId: 'f1', childId: 'c1', adultId: 'a1' });

    expect(result).toEqual(OK);
    expect(calls[0].method).toBe('POST');
    expect(calls[0].url.endsWith('/v1/contacts/adult/requests/')).toBe(true);
    const body = JSON.parse(calls[0].body!);
    expect(body).toMatchObject({ family_id: 'f1', child_id: 'c1', adult_id: 'a1' });
    expect(body.operation_id).toMatch(UUID);
    expect(Object.keys(body).sort()).toEqual(['adult_id', 'child_id', 'family_id', 'operation_id']);
  });

  it('cada intento lleva un operation_id distinto', async () => {
    const calls = mockFetch(() => jsonResponse(201, OK));

    await adultsService.requestAuthorization({ familyId: 'f', childId: 'c', adultId: 'a' });
    await adultsService.requestAuthorization({ familyId: 'f', childId: 'c', adultId: 'a' });

    const [first, second] = calls.map((call) => JSON.parse(call.body!).operation_id);
    expect(first).not.toBe(second);
  });

  it.each([
    ['decideAsGuardian', 'req-1', 'APPROVED', '/requests/req-1/guardian-decision/'],
    ['decideAsGuardian', 'req-2', 'REJECTED', '/requests/req-2/guardian-decision/'],
    ['decideIntervention', 'req-3', 'APPROVED', '/requests/req-3/intervention-decision/'],
    ['decideIntervention', 'req-4', 'REJECTED', '/requests/req-4/intervention-decision/'],
  ] as const)('%s manda la decisión %s a la ruta correcta', async (method, requestId, decision, suffix) => {
    const calls = mockFetch(() => jsonResponse(200, OK));

    await adultsService[method](requestId, decision);

    expect(calls[0].url.endsWith(`/v1/contacts/adult${suffix}`)).toBe(true);
    const body = JSON.parse(calls[0].body!);
    expect(body.decision).toBe(decision);
    expect(body.operation_id).toMatch(UUID);
  });

  it.each(['ACCEPTED', 'REJECTED'] as const)('decideInvitation manda la respuesta %s', async (answer) => {
    const calls = mockFetch(() => jsonResponse(200, OK));

    await adultsService.decideInvitation('req-1', answer);

    expect(calls[0].url.endsWith('/v1/contacts/adult/requests/req-1/invitation-decision/')).toBe(true);
    expect(JSON.parse(calls[0].body!)).toMatchObject({ decision: answer });
  });

  it.each(['suspend', 'revoke', 'reactivate'] as const)('intervene %s apunta a la acción de la autorización', async (action) => {
    const calls = mockFetch(() => jsonResponse(201, OK));

    await adultsService.intervene('rel-9', action);

    expect(calls[0].url.endsWith(`/v1/contacts/adult/relationships/rel-9/${action}/`)).toBe(true);
    expect(Object.keys(JSON.parse(calls[0].body!))).toEqual(['operation_id']);
  });

  it('los errores del backend salen como ApiError con su status', async () => {
    mockFetch(() => jsonResponse(409, { detail: 'La operación no es compatible con el estado actual.' }));

    await expect(adultsService.decideAsGuardian('r', 'APPROVED')).rejects.toMatchObject({
      status: 409,
      message: 'La operación no es compatible con el estado actual.',
    });
  });
});
