import { useCallback, useEffect, useRef, useState } from 'react';

import { describeError } from '@/shared/api/describeError';

import { familiesDirectory } from './familiesDirectory';
import type { Child } from './types';

// Hijos del tutor (solo tutelas activas), base de las pantallas que trabajan
// "por hijo". `reload` vuelve a preguntar: una tutela pudo cambiar mientras la
// app estaba en segundo plano.
export function useChildDirectory() {
  const [children, setChildren] = useState<Child[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const isMounted = useRef(true);
  // Solo vale la respuesta del último pedido: una más vieja que llega tarde no
  // pisa a la nueva.
  const lastRequest = useRef(0);

  useEffect(() => {
    isMounted.current = true;
    return () => {
      isMounted.current = false;
    };
  }, []);

  const reload = useCallback(async () => {
    const request = ++lastRequest.current;
    setError(null);
    try {
      const list = await familiesDirectory.listAllChildren();
      if (isMounted.current && request === lastRequest.current) setChildren(list);
    } catch (e) {
      if (isMounted.current && request === lastRequest.current) setError(describeError(e));
    } finally {
      if (isMounted.current && request === lastRequest.current) setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  return { children, isLoading, error, reload };
}
