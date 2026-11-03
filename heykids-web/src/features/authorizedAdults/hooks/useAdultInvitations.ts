import { useCallback, useEffect, useRef, useState } from 'react';
import { adultsService } from '../api/adultsService';
import type { AdultInvitation } from '../types';

// Invitaciones pendientes de respuesta del adulto autenticado. Además de la
// lista sirve de sonda de disponibilidad: si M45_ADULT_ADMIN_API_ENABLED está
// apagado, esta lectura (que no depende de ningún hijo) ya devuelve 404.
export function useAdultInvitations() {
  const [invitations, setInvitations] = useState<AdultInvitation[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const isMounted = useRef(true);
  // Solo vale la última carga pedida: una respuesta anterior que llega tarde no pisa a la nueva.
  const latestLoad = useRef(0);

  useEffect(() => {
    isMounted.current = true;
    return () => {
      isMounted.current = false;
    };
  }, []);

  // silent: recarga sin spinner (después de responder una invitación).
  const load = useCallback(async (silent = false) => {
    const thisLoad = ++latestLoad.current;
    if (!silent) setIsLoading(true);
    setError(null);
    try {
      const result = await adultsService.listInvitations();
      if (!isMounted.current || thisLoad !== latestLoad.current) return;
      setInvitations(result);
    } catch (e) {
      if (!isMounted.current || thisLoad !== latestLoad.current) return;
      setInvitations([]);
      setError(e);
    } finally {
      if (isMounted.current && thisLoad === latestLoad.current) setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return { invitations, isLoading, error, reload: load };
}
