import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../../shared/api/apiClient';
import { adultsService } from '../api/adultsService';
import type { AdultInvitation, AdultRelationship, AdultRequest } from '../types';
import { useAdultInvitations } from './useAdultInvitations';
import { useChildAdults } from './useChildAdults';

vi.mock('../api/adultsService', () => ({
  adultsService: { listChildRelationships: vi.fn(), listChildRequests: vi.fn(), listInvitations: vi.fn() },
}));

const service = vi.mocked(adultsService);

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const rel = (id: string): AdultRelationship => ({
  id,
  child_id: 'c',
  adult_id: 'a',
  adult_alias: id,
  source_request_id: 's',
  status: 'ACTIVE',
  created_at: '',
  revoked_at: null,
});
const req = (id: string): AdultRequest => ({
  id,
  family_id: 'f',
  child_id: 'c',
  adult_id: 'a',
  adult_alias: id,
  relationship_id: null,
  operation: 'ADD',
  status: 'PENDING',
  adult_decision: 'PENDING',
  created_at: '',
  resolved_at: null,
});
const inv = (id: string): AdultInvitation => ({
  id,
  child_id: 'c',
  child_alias: id,
  status: 'PENDING',
  adult_decision: 'PENDING',
  created_at: '',
});

beforeEach(() => {
  service.listChildRelationships.mockResolvedValue([]);
  service.listChildRequests.mockResolvedValue([]);
  service.listInvitations.mockResolvedValue([]);
});

describe('useChildAdults', () => {
  it('arranca cargando y trae autorizaciones y solicitudes del hijo', async () => {
    service.listChildRelationships.mockResolvedValue([rel('r1')]);
    service.listChildRequests.mockResolvedValue([req('q1')]);

    const { result } = renderHook(() => useChildAdults('c1'));
    expect(result.current.isLoading).toBe(true);
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(service.listChildRelationships).toHaveBeenCalledWith('c1');
    expect(service.listChildRequests).toHaveBeenCalledWith('c1');
    expect(result.current.relationships.map((r) => r.id)).toEqual(['r1']);
    expect(result.current.requests.map((r) => r.id)).toEqual(['q1']);
    expect(result.current.error).toBeNull();
  });

  it('si falla cualquiera de las dos lecturas muestra el error y no deja datos', async () => {
    service.listChildRelationships.mockResolvedValue([rel('r1')]);
    service.listChildRequests.mockRejectedValue(new ApiError(404, 'x'));

    const { result } = renderHook(() => useChildAdults('c1'));
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.error).toBeInstanceOf(ApiError);
    expect(result.current.relationships).toEqual([]);
    expect(result.current.requests).toEqual([]);
  });

  it('si una recarga falla después de haber cargado, no deja los datos viejos a la vista', async () => {
    service.listChildRelationships.mockResolvedValueOnce([rel('r1')]);
    service.listChildRequests.mockResolvedValueOnce([req('q1')]);
    const { result } = renderHook(() => useChildAdults('c1'));
    await waitFor(() => expect(result.current.relationships).toHaveLength(1));

    service.listChildRelationships.mockRejectedValue(new ApiError(404, 'x'));
    await act(async () => {
      await result.current.reload(true);
    });

    expect(result.current.relationships).toEqual([]);
    expect(result.current.requests).toEqual([]);
    expect(result.current.error).toBeInstanceOf(ApiError);
  });

  it('una recarga silenciosa no vuelve a mostrar el spinner', async () => {
    const { result } = renderHook(() => useChildAdults('c1'));
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    const slow = deferred<AdultRelationship[]>();
    service.listChildRelationships.mockReturnValue(slow.promise);

    let reloading!: Promise<void>;
    act(() => {
      reloading = result.current.reload(true);
    });
    expect(result.current.isLoading).toBe(false);

    await act(async () => {
      slow.resolve([rel('nuevo')]);
      await reloading;
    });
    expect(result.current.relationships.map((r) => r.id)).toEqual(['nuevo']);
  });

  it('una recarga normal sí muestra el spinner', async () => {
    const { result } = renderHook(() => useChildAdults('c1'));
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    const slow = deferred<AdultRelationship[]>();
    service.listChildRelationships.mockReturnValue(slow.promise);

    let reloading!: Promise<void>;
    act(() => {
      reloading = result.current.reload();
    });
    expect(result.current.isLoading).toBe(true);

    await act(async () => {
      slow.resolve([]);
      await reloading;
    });
    expect(result.current.isLoading).toBe(false);
  });

  it('una respuesta vieja que llega tarde no pisa a la más nueva', async () => {
    const first = deferred<AdultRelationship[]>();
    const second = deferred<AdultRelationship[]>();
    service.listChildRelationships.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);

    const { result } = renderHook(() => useChildAdults('c1'));
    let reloading!: Promise<void>;
    act(() => {
      reloading = result.current.reload(true);
    });

    await act(async () => {
      second.resolve([rel('nueva')]);
      await reloading;
    });
    await act(async () => {
      first.resolve([rel('vieja')]);
    });

    expect(result.current.relationships.map((r) => r.id)).toEqual(['nueva']);
    expect(result.current.isLoading).toBe(false);
  });

  it('un error de una carga vieja tardía no tapa los datos de la nueva', async () => {
    const first = deferred<AdultRelationship[]>();
    service.listChildRelationships.mockReturnValueOnce(first.promise).mockResolvedValueOnce([rel('nueva')]);

    const { result } = renderHook(() => useChildAdults('c1'));
    await act(async () => {
      await result.current.reload(true);
    });
    await act(async () => {
      first.reject(new ApiError(500, 'tarde'));
    });

    expect(result.current.error).toBeNull();
    expect(result.current.relationships.map((r) => r.id)).toEqual(['nueva']);
  });

  it('al cambiar de hijo pide el nuevo y descarta la respuesta tardía del anterior', async () => {
    const slowOld = deferred<AdultRelationship[]>();
    service.listChildRelationships.mockImplementation((childId) =>
      childId === 'viejo' ? slowOld.promise : Promise.resolve([rel('del-nuevo')]),
    );

    const { result, rerender } = renderHook(({ id }) => useChildAdults(id), { initialProps: { id: 'viejo' } });
    rerender({ id: 'nuevo' });
    await waitFor(() => expect(result.current.relationships.map((r) => r.id)).toEqual(['del-nuevo']));
    await act(async () => {
      slowOld.resolve([rel('del-viejo')]);
    });

    expect(result.current.relationships.map((r) => r.id)).toEqual(['del-nuevo']);
  });

  it('si se desmonta antes de responder no rompe', async () => {
    const slow = deferred<AdultRelationship[]>();
    service.listChildRelationships.mockReturnValue(slow.promise);
    const { unmount } = renderHook(() => useChildAdults('c1'));

    unmount();

    await act(async () => {
      slow.resolve([rel('x')]);
    });
  });
});

describe('useAdultInvitations', () => {
  it('trae las invitaciones del adulto', async () => {
    service.listInvitations.mockResolvedValue([inv('i1'), inv('i2')]);

    const { result } = renderHook(() => useAdultInvitations());
    expect(result.current.isLoading).toBe(true);
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.invitations.map((i) => i.id)).toEqual(['i1', 'i2']);
    expect(result.current.error).toBeNull();
  });

  it('un error deja la lista vacía y lo expone (el 404 sirve de sonda de disponibilidad)', async () => {
    service.listInvitations.mockRejectedValue(new ApiError(404, 'x'));

    const { result } = renderHook(() => useAdultInvitations());
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.invitations).toEqual([]);
    expect((result.current.error as ApiError).status).toBe(404);
  });

  it('si una recarga falla después de haber cargado, vacía la lista y expone el error', async () => {
    service.listInvitations.mockResolvedValueOnce([inv('i1')]);
    const { result } = renderHook(() => useAdultInvitations());
    await waitFor(() => expect(result.current.invitations).toHaveLength(1));

    service.listInvitations.mockRejectedValue(new ApiError(404, 'x'));
    await act(async () => {
      await result.current.reload(true);
    });

    expect(result.current.invitations).toEqual([]);
    expect((result.current.error as ApiError).status).toBe(404);
  });

  it('la recarga silenciosa no muestra el spinner y la normal sí', async () => {
    const { result } = renderHook(() => useAdultInvitations());
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    const slow = deferred<AdultInvitation[]>();
    service.listInvitations.mockReturnValue(slow.promise);

    let silent!: Promise<void>;
    act(() => {
      silent = result.current.reload(true);
    });
    expect(result.current.isLoading).toBe(false);
    await act(async () => {
      slow.resolve([]);
      await silent;
    });

    const slow2 = deferred<AdultInvitation[]>();
    service.listInvitations.mockReturnValue(slow2.promise);
    let normal!: Promise<void>;
    act(() => {
      normal = result.current.reload();
    });
    expect(result.current.isLoading).toBe(true);
    await act(async () => {
      slow2.resolve([]);
      await normal;
    });
  });

  it('una respuesta vieja que llega tarde no pisa a la nueva', async () => {
    const first = deferred<AdultInvitation[]>();
    service.listInvitations.mockReturnValueOnce(first.promise).mockResolvedValueOnce([inv('nueva')]);

    const { result } = renderHook(() => useAdultInvitations());
    await act(async () => {
      await result.current.reload(true);
    });
    await act(async () => {
      first.resolve([inv('vieja')]);
    });

    expect(result.current.invitations.map((i) => i.id)).toEqual(['nueva']);
  });
});
