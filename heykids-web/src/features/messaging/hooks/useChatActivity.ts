import { useEffect, useState } from 'react';
import { useAuth } from '../../auth/context/AuthContext';
import { messagingService } from '../api/messagingService';
import { baselineSeen, hasNewActivity, loadSeen, subscribeChatSeen } from '../chatSeen';
import type { AdultConversationSummary } from '../types';

// Indicador de "hay chats con actividad nueva" para el menú (RF-06). Consulta
// la bandeja cada tanto mientras la pestaña está visible y la compara con lo
// que el tutor ya vio en este navegador (ver chatSeen.ts).
//
// Es solo un indicador: si la consulta falla (red, sesión vencida) no muestra
// errores, simplemente no cambia.

const POLL_INTERVAL_MS = 30_000;

export function useChatActivity(): { hasNew: boolean } {
  const { session } = useAuth();
  const userId = session?.id;
  const [conversations, setConversations] = useState<AdultConversationSummary[]>([]);
  // Cambia cuando el tutor marca algo como visto, para recalcular al instante.
  const [seenVersion, setSeenVersion] = useState(0);

  useEffect(() => subscribeChatSeen(() => setSeenVersion((version) => version + 1)), []);

  useEffect(() => {
    if (!userId) return;

    let cancelled = false;

    async function refresh() {
      if (document.hidden) return;
      try {
        const page = await messagingService.listConversations();
        if (cancelled) return;
        baselineSeen(userId!, page.results);
        setConversations(page.results);
      } catch {
        // Indicador silencioso: ver comentario del archivo.
      }
    }

    function handleVisibility() {
      if (!document.hidden) refresh();
    }

    refresh();
    const timer = setInterval(refresh, POLL_INTERVAL_MS);
    document.addEventListener('visibilitychange', handleVisibility);

    return () => {
      cancelled = true;
      clearInterval(timer);
      document.removeEventListener('visibilitychange', handleVisibility);
    };
  }, [userId]);

  // seenVersion se lee para que el componente se vuelva a renderizar.
  void seenVersion;
  const seen = userId ? loadSeen(userId) : null;

  return { hasNew: conversations.some((conversation) => hasNewActivity(conversation, seen)) };
}
