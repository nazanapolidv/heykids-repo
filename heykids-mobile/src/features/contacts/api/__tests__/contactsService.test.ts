import { ApiError } from '@/shared/api/apiClient';
import { tokenStore } from '@/shared/api/tokenStore';
import { bodyOf, callsTo, fakeResponse, installFetch } from '@/shared/testing/http';

import { contactsService } from '../contactsService';

const REQUEST_DTO = {
  id: 'r1',
  other_alias: 'luna',
  direction: 'SENT',
  status: 'PENDING',
  created_at: '2026-10-01T10:00:00Z',
  updated_at: '2026-10-01T11:00:00Z',
  resolved_at: null,
};

const CONTACT_DTO = {
  id: 'rel1',
  alias: 'luna',
  status: 'ACTIVE',
  communication_enabled: true,
  created_at: '2026-10-02T10:00:00Z',
};

function page<T>(results: T[], extra: Record<string, unknown> = {}) {
  return { count: results.length, next: null, previous: null, results, ...extra };
}

beforeEach(() => {
  tokenStore.set('access');
});

describe('contactsService — descubrimiento', () => {
  it('discoverByAlias manda { alias } y devuelve el perfil tal cual', async () => {
    const profile = { alias: 'luna' };
    const fetchMock = installFetch(() => fakeResponse(200, profile));

    await expect(contactsService.discoverByAlias('luna')).resolves.toEqual(profile);

    const calls = callsTo(fetchMock, '/v1/contacts/discovery/alias/');
    expect(calls).toHaveLength(1);
    expect(calls[0][1]?.method).toBe('POST');
    expect(bodyOf(calls[0])).toEqual({ alias: 'luna' });
  });

  it('generateQr pasa de raw_token/expires_at a rawToken/expiresAt', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, { raw_token: 'tok', expires_at: '2026-10-01T10:05:00Z' }));

    await expect(contactsService.generateQr()).resolves.toEqual({
      rawToken: 'tok',
      expiresAt: '2026-10-01T10:05:00Z',
    });
    expect(callsTo(fetchMock, '/v1/contacts/discovery/qr/')).toHaveLength(1);
  });

  it('resolveQr manda el token como raw_token (snake_case del backend)', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, { alias: 'luna' }));

    await contactsService.resolveQr('tok');

    const calls = callsTo(fetchMock, '/v1/contacts/discovery/qr/resolve/');
    expect(calls).toHaveLength(1);
    expect(bodyOf(calls[0])).toEqual({ raw_token: 'tok' });
  });
});

describe('contactsService — solicitudes', () => {
  const CREATED_DTO = { id: 'r1', target_alias: 'luna', status: 'PENDING', created_at: '2026-10-01T10:00:00Z' };
  const CREATED = { id: 'r1', targetAlias: 'luna', status: 'PENDING', createdAt: '2026-10-01T10:00:00Z' };

  it('requestByAlias manda { alias } y mapea la solicitud creada', async () => {
    const fetchMock = installFetch(() => fakeResponse(201, CREATED_DTO));

    await expect(contactsService.requestByAlias('luna')).resolves.toEqual(CREATED);

    const calls = callsTo(fetchMock, '/v1/contacts/requests/by-alias/');
    expect(calls).toHaveLength(1);
    expect(bodyOf(calls[0])).toEqual({ alias: 'luna' });
  });

  it('requestByQr manda { raw_token } y mapea la solicitud creada', async () => {
    const fetchMock = installFetch(() => fakeResponse(201, CREATED_DTO));

    await expect(contactsService.requestByQr('tok')).resolves.toEqual(CREATED);

    const calls = callsTo(fetchMock, '/v1/contacts/requests/by-qr/');
    expect(calls).toHaveLength(1);
    expect(bodyOf(calls[0])).toEqual({ raw_token: 'tok' });
  });

  it('cancelRequest hace POST al id pedido con cuerpo vacío', async () => {
    const fetchMock = installFetch(() => fakeResponse(204));

    await contactsService.cancelRequest('r-77');

    const calls = callsTo(fetchMock, '/v1/contacts/requests/r-77/cancel/');
    expect(calls).toHaveLength(1);
    expect(calls[0][1]?.method).toBe('POST');
    expect(bodyOf(calls[0])).toEqual({});
  });

  it.each([
    ['listSentRequests', '/v1/contacts/requests/sent/'],
    ['listReceivedRequests', '/v1/contacts/requests/received/'],
  ] as const)('%s pide la página 1 por defecto y mapea el historial', async (method, path) => {
    const fetchMock = installFetch(() => fakeResponse(200, page([REQUEST_DTO])));

    const result = await contactsService[method]();

    expect(callsTo(fetchMock, `${path}?page=1`)).toHaveLength(1);
    expect(result.results).toEqual([
      {
        id: 'r1',
        otherAlias: 'luna',
        direction: 'SENT',
        status: 'PENDING',
        createdAt: '2026-10-01T10:00:00Z',
        updatedAt: '2026-10-01T11:00:00Z',
        resolvedAt: null,
      },
    ]);
  });

  it.each([
    ['listSentRequests', '/v1/contacts/requests/sent/'],
    ['listReceivedRequests', '/v1/contacts/requests/received/'],
  ] as const)('%s pide el número de página que se le da', async (method, path) => {
    const fetchMock = installFetch(() => fakeResponse(200, page([])));

    await contactsService[method](3);

    expect(callsTo(fetchMock, `${path}?page=3`)).toHaveLength(1);
  });

  it('conserva resolved_at cuando la solicitud ya se resolvió', async () => {
    installFetch(() =>
      fakeResponse(200, page([{ ...REQUEST_DTO, status: 'APPROVED', resolved_at: '2026-10-03T09:00:00Z' }])),
    );

    const result = await contactsService.listSentRequests();

    expect(result.results[0].resolvedAt).toBe('2026-10-03T09:00:00Z');
  });
});

describe('contactsService — contactos', () => {
  it('listContacts pide la página 1 por defecto y mapea communication_enabled', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, page([CONTACT_DTO])));

    const result = await contactsService.listContacts();

    expect(callsTo(fetchMock, '/v1/contacts/?page=1')).toHaveLength(1);
    expect(result.results).toEqual([
      { id: 'rel1', alias: 'luna', status: 'ACTIVE', communicationEnabled: true, createdAt: '2026-10-02T10:00:00Z' },
    ]);
  });

  it('un contacto con la comunicación apagada no se muestra como habilitado', async () => {
    installFetch(() => fakeResponse(200, page([{ ...CONTACT_DTO, communication_enabled: false }])));

    const result = await contactsService.listContacts();

    expect(result.results[0].communicationEnabled).toBe(false);
  });

  it('listContacts pide el número de página que se le da', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, page([])));

    await contactsService.listContacts(4);

    expect(callsTo(fetchMock, '/v1/contacts/?page=4')).toHaveLength(1);
  });

  it('conserva count / next / previous de la paginación', async () => {
    installFetch(() =>
      fakeResponse(200, { count: 45, next: 'http://x/api/v1/contacts/?page=3', previous: 'http://x/api/v1/contacts/', results: [CONTACT_DTO] }),
    );

    const result = await contactsService.listContacts(2);

    expect(result.count).toBe(45);
    expect(result.next).toBe('http://x/api/v1/contacts/?page=3');
    expect(result.previous).toBe('http://x/api/v1/contacts/');
  });

  it('mapea cada elemento de la página, no solo el primero', async () => {
    installFetch(() => fakeResponse(200, page([CONTACT_DTO, { ...CONTACT_DTO, id: 'rel2', alias: 'sol' }])));

    const result = await contactsService.listContacts();

    expect(result.results.map((c) => [c.id, c.alias])).toEqual([
      ['rel1', 'luna'],
      ['rel2', 'sol'],
    ]);
  });
});

describe('contactsService — bloqueo', () => {
  it('blockContact manda { reason } a la relación y mapea la respuesta', async () => {
    const fetchMock = installFetch(() =>
      fakeResponse(201, {
        id: 'b1',
        relationship_id: 'rel1',
        blocked_alias: 'luna',
        reason: 'DO_NOT_KNOW_PERSON',
        status: 'ACTIVE',
        created_at: '2026-10-04T10:00:00Z',
      }),
    );

    const result = await contactsService.blockContact('rel1', 'DO_NOT_KNOW_PERSON');

    const calls = callsTo(fetchMock, '/v1/contacts/relationships/rel1/block/');
    expect(calls).toHaveLength(1);
    expect(calls[0][1]?.method).toBe('POST');
    expect(bodyOf(calls[0])).toEqual({ reason: 'DO_NOT_KNOW_PERSON' });
    expect(result).toEqual({
      id: 'b1',
      relationshipId: 'rel1',
      blockedAlias: 'luna',
      reason: 'DO_NOT_KNOW_PERSON',
      status: 'ACTIVE',
      createdAt: '2026-10-04T10:00:00Z',
    });
  });
});

describe('contactsService — errores', () => {
  it('un error del backend sale como ApiError con su status, sin mapearse', async () => {
    installFetch(() => fakeResponse(404, { detail: 'No existe ese alias.' }));

    const error = await contactsService.requestByAlias('nadie').catch((e) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(404);
    expect(error.message).toBe('No existe ese alias.');
  });

  it('un error en un listado no devuelve una página parcial', async () => {
    installFetch(() => fakeResponse(500, { detail: 'boom' }));

    await expect(contactsService.listContacts()).rejects.toMatchObject({ status: 500 });
  });
});
