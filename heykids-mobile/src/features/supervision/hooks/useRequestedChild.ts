import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';

import type { Child } from '@/shared/families/types';

// Supervisión se puede abrir desde una alerta con ?childId=…&conversationId=…
// Cuando ya cargaron los hijos, avisa a la pantalla qué hijo (y qué
// conversación) se pidió y limpia los parámetros, para que volver a la pestaña
// no repita la apertura. Si ese hijo ya no está a cargo del tutor, no elige
// otro en silencio: devuelve `notFound` para que la pantalla lo diga.
export function useRequestedChild(
  children: Child[],
  isLoading: boolean,
  onRequest: (childId: string, conversationId: string | null) => void
) {
  const { childId, conversationId } = useLocalSearchParams<{ childId?: string; conversationId?: string }>();
  const router = useRouter();
  const [notFound, setNotFound] = useState(false);

  useEffect(() => {
    if (!childId || isLoading) return;
    const found = children.some((child) => child.id === childId);
    if (found) onRequest(childId, conversationId || null);
    setNotFound(!found);
    router.setParams({ childId: undefined, conversationId: undefined });
  }, [childId, conversationId, isLoading, children, onRequest, router]);

  const clearNotFound = useCallback(() => setNotFound(false), []);
  return { notFound, clearNotFound };
}
