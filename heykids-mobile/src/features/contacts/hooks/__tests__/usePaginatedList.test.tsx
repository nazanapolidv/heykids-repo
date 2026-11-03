import React from 'react';
import { act, create } from 'react-test-renderer';

import { ApiError } from '@/shared/api/apiClient';
import type { PaginatedResponse } from '../../types';
import { usePaginatedList } from '../usePaginatedList';

type Item = { id: number };
type ListValue = ReturnType<typeof usePaginatedList<Item>>;
type Fetcher = (page: number) => Promise<PaginatedResponse<Item>>;

function pageOf(ids: number[], hasNext: boolean): PaginatedResponse<Item> {
  return {
    count: ids.length,
    next: hasNext ? 'http://x/?page=n' : null,
    previous: null,
    results: ids.map((id) => ({ id })),
  };
}

// Promesa que se resuelve/rechaza a mano, para controlar el orden de las respuestas.
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

let latest: ListValue;

async function mount(fetchPage: Fetcher) {
  function Probe() {
    latest = usePaginatedList<Item>(fetchPage);
    return null;
  }
  let renderer!: ReturnType<typeof create>;
  await act(async () => {
    renderer = create(<Probe />);
  });
  return renderer;
}

const ids = () => latest.items.map((item) => item.id);

describe('usePaginatedList — carga inicial', () => {
  it('arranca cargando, sin items ni error', async () => {
    const pending = deferred<PaginatedResponse<Item>>();
    await mount(() => pending.promise);

    expect(latest.isLoading).toBe(true);
    expect(latest.items).toEqual([]);
    expect(latest.error).toBeNull();
    expect(latest.hasMore).toBe(false);
  });

  it('pide la página 1 y muestra sus resultados', async () => {
    const fetchPage = jest.fn<ReturnType<Fetcher>, Parameters<Fetcher>>(async () => pageOf([1, 2], false));
    await mount(fetchPage);

    expect(fetchPage).toHaveBeenCalledTimes(1);
    expect(fetchPage).toHaveBeenCalledWith(1);
    expect(latest.isLoading).toBe(false);
    expect(ids()).toEqual([1, 2]);
  });

  it('hasMore sale de `next`: con next hay más, sin next no', async () => {
    await mount(async () => pageOf([1], true));
    expect(latest.hasMore).toBe(true);

    await mount(async () => pageOf([1], false));
    expect(latest.hasMore).toBe(false);
  });

  it('una lista vacía no es un error', async () => {
    await mount(async () => pageOf([], false));

    expect(latest.items).toEqual([]);
    expect(latest.error).toBeNull();
    expect(latest.isLoading).toBe(false);
  });
});

describe('usePaginatedList — errores de la carga inicial', () => {
  it('un ApiError muestra el mensaje del backend', async () => {
    await mount(async () => {
      throw new ApiError(403, 'No tenés permiso.');
    });

    expect(latest.error).toBe('No tenés permiso.');
    expect(latest.isLoading).toBe(false);
    expect(latest.items).toEqual([]);
  });

  it('cualquier otro fallo (red) muestra un mensaje genérico, no el texto técnico', async () => {
    await mount(async () => {
      throw new TypeError('Network request failed');
    });

    expect(latest.error).toBe('No pudimos conectar. Probá de nuevo.');
  });
});

describe('usePaginatedList — loadMore', () => {
  it('pide la página siguiente y la agrega al final, sin tocar lo que ya había', async () => {
    const fetchPage = jest.fn<ReturnType<Fetcher>, Parameters<Fetcher>>(async (page) =>
      page === 1 ? pageOf([1, 2], true) : pageOf([3, 4], false),
    );
    await mount(fetchPage);

    await act(async () => {
      await latest.loadMore();
    });

    expect(fetchPage).toHaveBeenNthCalledWith(2, 2);
    expect(ids()).toEqual([1, 2, 3, 4]);
    expect(latest.hasMore).toBe(false);
  });

  it('recorre varias páginas en orden: 2, luego 3', async () => {
    const fetchPage = jest.fn<ReturnType<Fetcher>, Parameters<Fetcher>>(async (page) =>
      pageOf([page * 10], page < 3),
    );
    await mount(fetchPage);

    await act(async () => {
      await latest.loadMore();
    });
    await act(async () => {
      await latest.loadMore();
    });

    expect(fetchPage.mock.calls.map(([page]) => page)).toEqual([1, 2, 3]);
    expect(ids()).toEqual([10, 20, 30]);
    expect(latest.hasMore).toBe(false);
  });

  it('sin más páginas no llama a la red', async () => {
    const fetchPage = jest.fn<ReturnType<Fetcher>, Parameters<Fetcher>>(async () => pageOf([1], false));
    await mount(fetchPage);

    await act(async () => {
      await latest.loadMore();
    });

    expect(fetchPage).toHaveBeenCalledTimes(1);
    expect(ids()).toEqual([1]);
  });

  it('marca isLoadingMore mientras espera y lo baja al terminar', async () => {
    const second = deferred<PaginatedResponse<Item>>();
    await mount((page) => (page === 1 ? Promise.resolve(pageOf([1], true)) : second.promise));

    let pending!: Promise<void>;
    await act(async () => {
      pending = latest.loadMore();
    });
    expect(latest.isLoadingMore).toBe(true);
    expect(latest.isLoading).toBe(false);

    await act(async () => {
      second.resolve(pageOf([2], false));
      await pending;
    });
    expect(latest.isLoadingMore).toBe(false);
    expect(ids()).toEqual([1, 2]);
  });

  it('con un pedido en curso, otro loadMore (p. ej. onEndReached repetido) no repite la página', async () => {
    const second = deferred<PaginatedResponse<Item>>();
    const fetchPage = jest.fn<ReturnType<Fetcher>, Parameters<Fetcher>>((page) =>
      page === 1 ? Promise.resolve(pageOf([1], true)) : second.promise,
    );
    await mount(fetchPage);

    let first!: Promise<void>;
    await act(async () => {
      first = latest.loadMore();
    });
    // Ya hay un pedido en vuelo y la pantalla se re-renderizó con isLoadingMore=true.
    await act(async () => {
      await latest.loadMore();
    });

    expect(fetchPage.mock.calls.filter(([page]) => page === 2)).toHaveLength(1);

    await act(async () => {
      second.resolve(pageOf([2], false));
      await first;
    });
    expect(ids()).toEqual([1, 2]);
  });

  it('dos loadMore en el MISMO instante (antes de re-renderizar) no duplican la página', async () => {
    const second = deferred<PaginatedResponse<Item>>();
    const fetchPage = jest.fn<ReturnType<Fetcher>, Parameters<Fetcher>>((page) =>
      page === 1 ? Promise.resolve(pageOf([1], true)) : second.promise,
    );
    await mount(fetchPage);

    let both!: Promise<unknown>;
    await act(async () => {
      both = Promise.all([latest.loadMore(), latest.loadMore()]);
    });
    await act(async () => {
      second.resolve(pageOf([2], false));
      await both;
    });

    expect(fetchPage.mock.calls.filter(([page]) => page === 2)).toHaveLength(1);
    expect(ids()).toEqual([1, 2]);
  });

  it('si falla traer más, lo que ya se veía sigue ahí y no aparece un error', async () => {
    const fetchPage = jest.fn<ReturnType<Fetcher>, Parameters<Fetcher>>(async (page) => {
      if (page === 1) return pageOf([1, 2], true);
      throw new ApiError(500, 'boom');
    });
    await mount(fetchPage);

    await act(async () => {
      await latest.loadMore();
    });

    expect(ids()).toEqual([1, 2]);
    expect(latest.error).toBeNull();
    expect(latest.isLoadingMore).toBe(false);
  });

  it('tras un fallo se puede reintentar la MISMA página', async () => {
    let failNext = true;
    const fetchPage = jest.fn<ReturnType<Fetcher>, Parameters<Fetcher>>(async (page) => {
      if (page === 1) return pageOf([1], true);
      if (failNext) {
        failNext = false;
        throw new ApiError(500, 'boom');
      }
      return pageOf([2], false);
    });
    await mount(fetchPage);

    await act(async () => {
      await latest.loadMore();
    });
    expect(latest.hasMore).toBe(true);

    await act(async () => {
      await latest.loadMore();
    });

    expect(fetchPage.mock.calls.map(([page]) => page)).toEqual([1, 2, 2]);
    expect(ids()).toEqual([1, 2]);
  });
});

describe('usePaginatedList — reload', () => {
  it('vuelve a la página 1 y reemplaza la lista (no la agrega)', async () => {
    let version = 'a';
    const fetchPage = jest.fn<ReturnType<Fetcher>, Parameters<Fetcher>>(async (page) => {
      if (version === 'a') return page === 1 ? pageOf([1, 2], true) : pageOf([3], false);
      return pageOf([9], false);
    });
    await mount(fetchPage);
    await act(async () => {
      await latest.loadMore();
    });
    expect(ids()).toEqual([1, 2, 3]);

    version = 'b';
    await act(async () => {
      await latest.reload();
    });

    expect(ids()).toEqual([9]);
    expect(latest.hasMore).toBe(false);
  });

  it('después de recargar, loadMore pide la página 2 (no sigue desde donde estaba)', async () => {
    const fetchPage = jest.fn<ReturnType<Fetcher>, Parameters<Fetcher>>(async (page) =>
      pageOf([page * 10], page < 5),
    );
    await mount(fetchPage);
    await act(async () => {
      await latest.loadMore();
    });
    await act(async () => {
      await latest.loadMore();
    });
    expect(fetchPage.mock.calls.map(([page]) => page)).toEqual([1, 2, 3]);

    await act(async () => {
      await latest.reload();
    });
    await act(async () => {
      await latest.loadMore();
    });

    expect(fetchPage.mock.calls.map(([page]) => page)).toEqual([1, 2, 3, 1, 2]);
    expect(ids()).toEqual([10, 20]);
  });

  it('un error limpia el anterior al reintentar y se recupera', async () => {
    let fail = true;
    await mount(async () => {
      if (fail) throw new ApiError(500, 'boom');
      return pageOf([1], false);
    });
    expect(latest.error).toBe('boom');

    fail = false;
    await act(async () => {
      await latest.reload();
    });

    expect(latest.error).toBeNull();
    expect(ids()).toEqual([1]);
    expect(latest.isLoading).toBe(false);
  });

  it('mientras recarga, isLoading vuelve a true', async () => {
    const second = deferred<PaginatedResponse<Item>>();
    let calls = 0;
    await mount(() => (++calls === 1 ? Promise.resolve(pageOf([1], false)) : second.promise));

    let pending!: Promise<void>;
    await act(async () => {
      pending = latest.reload();
    });
    expect(latest.isLoading).toBe(true);

    await act(async () => {
      second.resolve(pageOf([2], false));
      await pending;
    });
    expect(latest.isLoading).toBe(false);
    expect(ids()).toEqual([2]);
  });
});
