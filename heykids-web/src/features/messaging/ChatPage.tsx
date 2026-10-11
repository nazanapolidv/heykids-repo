import { useCallback, useEffect, useState } from 'react';
import { PageHeader } from '../../shared/components/PageHeader';
import { ApiError } from '../../shared/api/apiClient';
import { messagingService } from './api/messagingService';
import { ConversationItem } from './components/ConversationItem';
import type { AdultConversationSummary } from './types';
import styles from './ChatPage.module.scss';

// Bandeja de chats del tutor con sus hijos (RF-06), contra
// GET /v1/messaging/adult-conversations/. El backend solo incluye las
// conversaciones que el tutor puede leer hoy (autorización vigente, sea
// PRIMARY o SECONDARY). No hay forma de iniciar un chat desde acá: la
// conversación la crea siempre el hijo.
//
// Paginado por cursor firmado (de a 50, más recientes primero). El listado
// no es un snapshot: al pedir la página siguiente se reconcilia por
// conversation_id para no duplicar filas si algo cambió entre páginas.

function describeError(error: unknown): string {
  return error instanceof ApiError ? error.message : 'No pudimos conectar con el servidor.';
}

function mergeConversations(
  current: AdultConversationSummary[],
  incoming: AdultConversationSummary[],
): AdultConversationSummary[] {
  const byId = new Map(current.map((conversation) => [conversation.conversation_id, conversation]));
  for (const conversation of incoming) byId.set(conversation.conversation_id, conversation);
  return Array.from(byId.values());
}

export function ChatPage() {
  const [conversations, setConversations] = useState<AdultConversationSummary[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [moreError, setMoreError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const page = await messagingService.listConversations();
      setConversations(page.results);
      setNextCursor(page.has_more ? page.next_cursor : null);
    } catch (error) {
      setLoadError(describeError(error));
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function loadMore() {
    if (!nextCursor) return;
    setMoreError(null);
    setIsLoadingMore(true);
    try {
      const page = await messagingService.listConversations(nextCursor);
      setConversations((prev) => mergeConversations(prev, page.results));
      setNextCursor(page.has_more ? page.next_cursor : null);
    } catch (error) {
      setMoreError(describeError(error));
    } finally {
      setIsLoadingMore(false);
    }
  }

  return (
    <div>
      <PageHeader title="Chat" subtitle="Conversaciones con tus hijos." />

      {isLoading && <p className={styles.status}>Cargando...</p>}
      {loadError && (
        <div className={styles.errorRow}>
          <p className={styles.error}>{loadError}</p>
          <button type="button" className={styles.retryButton} onClick={load}>
            Reintentar
          </button>
        </div>
      )}

      {!isLoading && !loadError && (
        <>
          {conversations.length === 0 && (
            <p className={styles.status}>
              Todavía no tenés conversaciones. Los chats con tus hijos aparecen acá cuando ellos los inician.
            </p>
          )}

          <div className={styles.list}>
            {conversations.map((conversation) => (
              <ConversationItem key={conversation.conversation_id} conversation={conversation} />
            ))}
          </div>

          {moreError && <p className={styles.error}>{moreError}</p>}
          {nextCursor && (
            <button type="button" className={styles.moreButton} onClick={loadMore} disabled={isLoadingMore}>
              {isLoadingMore ? 'Cargando…' : 'Cargar más conversaciones'}
            </button>
          )}
        </>
      )}
    </div>
  );
}
