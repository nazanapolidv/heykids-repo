import { useCallback, useEffect, useRef, useState } from 'react';

import { ApiError } from '@/shared/api/apiClient';
import type { PaginatedResponse } from '../types';

interface UsePaginatedListResult<T> {
  items: T[];
  isLoading: boolean;
  isLoadingMore: boolean;
  hasMore: boolean;
  error: string | null;
  reload: () => Promise<void>;
  loadMore: () => Promise<void>;
}

// Envuelve la paginación fija de DRF (page_size=20, {count,next,previous,results})
// que comparten los listados de Contactos. Alcanza con pedir la página
// siguiente por número — no hace falta parsear la URL absoluta de `next`.
export function usePaginatedList<T>(fetchPage: (page: number) => Promise<PaginatedResponse<T>>): UsePaginatedListResult<T> {
  const [items, setItems] = useState<T[]>([]);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isLoadingMoreRef = useRef(false);

  const reload = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const response = await fetchPage(1);
      setItems(response.results);
      setPage(1);
      setHasMore(response.next !== null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.');
    } finally {
      setIsLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  async function loadMore() {
    // `isLoadingMore` es estado: dos llamadas antes del siguiente render lo ven
    // en false las dos. La guarda real es la ref.
    if (!hasMore || isLoadingMoreRef.current) return;
    isLoadingMoreRef.current = true;
    setIsLoadingMore(true);
    try {
      const nextPage = page + 1;
      const response = await fetchPage(nextPage);
      setItems((prev) => [...prev, ...response.results]);
      setPage(nextPage);
      setHasMore(response.next !== null);
    } catch {
      // Un fallo trayendo "más" no debe tirar abajo lo que ya se ve.
    } finally {
      isLoadingMoreRef.current = false;
      setIsLoadingMore(false);
    }
  }

  return { items, isLoading, isLoadingMore, hasMore, error, reload, loadMore };
}
