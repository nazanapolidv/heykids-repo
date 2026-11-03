import { useCallback, useEffect, useRef, useState } from 'react';
import { adultsService } from '../api/adultsService';
import type { AdultRelationship, AdultRequest } from '../types';

// Adultos autorizados de UN hijo: sus autorizaciones y el historial de
// solicitudes. Quien lo usa le pone key = id del hijo, así cambiar de hijo monta
// un estado nuevo y la respuesta tardía de otro hijo no puede llegar acá.
export function useChildAdults(childId: string) {
  const [relationships, setRelationships] = useState<AdultRelationship[]>([]);
  const [requests, setRequests] = useState<AdultRequest[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const isMounted = useRef(true);
  const latestLoad = useRef(0);

  useEffect(() => {
    isMounted.current = true;
    return () => {
      isMounted.current = false;
    };
  }, []);

  // silent: recarga sin spinner (después de una acción). Si falla, no queda nada
  // viejo en pantalla: los botones dependen del estado real.
  const load = useCallback(
    async (silent = false) => {
      const thisLoad = ++latestLoad.current;
      if (!silent) setIsLoading(true);
      setError(null);
      try {
        const [loadedRelationships, loadedRequests] = await Promise.all([
          adultsService.listChildRelationships(childId),
          adultsService.listChildRequests(childId),
        ]);
        if (!isMounted.current || thisLoad !== latestLoad.current) return;
        setRelationships(loadedRelationships);
        setRequests(loadedRequests);
      } catch (e) {
        if (!isMounted.current || thisLoad !== latestLoad.current) return;
        setRelationships([]);
        setRequests([]);
        setError(e);
      } finally {
        if (isMounted.current && thisLoad === latestLoad.current) setIsLoading(false);
      }
    },
    [childId],
  );

  useEffect(() => {
    load();
  }, [load]);

  return { relationships, requests, isLoading, error, reload: load };
}
