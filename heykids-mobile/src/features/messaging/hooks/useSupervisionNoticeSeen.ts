import { useCallback, useEffect, useState } from 'react';

import { secureStorage } from '@/shared/storage/secureStorage';

// Recuerda, por chico y por dispositivo, si ya vio el aviso de supervisión
// (R-03). La primera vez se muestra en Chats; después queda fijo en Perfil.
// Si no se puede leer lo guardado, se vuelve a mostrar: es preferible repetir
// el aviso a que el chico nunca lo vea.

const keyFor = (userId: string) => `heykids_supervision_notice_seen_${userId}`;

export function useSupervisionNoticeSeen(userId: string | undefined) {
  // null = todavía no se sabe (no se muestra nada para que no parpadee).
  const [seen, setSeen] = useState<boolean | null>(null);

  useEffect(() => {
    if (!userId) {
      setSeen(null);
      return;
    }
    let cancelled = false;
    secureStorage
      .getItem(keyFor(userId))
      .then((value) => {
        if (!cancelled) setSeen(value === '1');
      })
      .catch(() => {
        if (!cancelled) setSeen(false);
      });
    return () => {
      cancelled = true;
    };
  }, [userId]);

  const markSeen = useCallback(() => {
    setSeen(true);
    if (userId) secureStorage.setItem(keyFor(userId), '1').catch(() => {});
  }, [userId]);

  return { shouldShow: seen === false, markSeen };
}
