import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../auth/context/AuthContext';
import { baselineSeen, hasNewActivity, loadSeen, subscribeChatSeen } from './chatSeen';
import { PageHeader } from '../../shared/components/PageHeader';
import { describeError } from '../../shared/api/describeError';
import { ErrorNotice } from '../../shared/components/ErrorNotice';
import { LoadingState } from '../../shared/components/LoadingState';
import { messagingService } from './api/messagingService';
import { ConversationItem } from './components/ConversationItem';
import type { AdultConversationSummary } from './types';
import styles from './ChatPage.module.scss';

// Bandeja de chats de un adulto con menores para los que tiene tutela o una
// autorización de contacto vigente, contra
// GET /v1/messaging/adult-conversations/. El backend solo incluye las
// conversaciones que el adulto puede leer hoy. No hay forma de iniciar un chat desde acá: la
// conversación la crea siempre el hijo.
//
// Paginado por cursor firmado (de a 50, más recientes primero). El listado
// no es un snapshot: al pedir la página siguiente se reconcilia por
// conversation_id para no duplicar filas si algo cambió entre páginas.

function mergeConversations(
  current: AdultConversationSummary[],
  incoming: AdultConversationSummary[],
): AdultConversationSummary[] {
  const byId = new Map(current.map((conversation) => [conversation.conversation_id, conversation]));
  for (const conversation of incoming) byId.set(conversation.conversation_id, conversation);
  return Array.from(byId.values());
}

export function ChatPage() {
  const { session } = useAuth();
  const userId = session?.id;
  // Cambia cuando el tutor marca algo como visto, para recalcular los "Nuevo".
  const [seenVersion, setSeenVersion] = useState(0);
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
      if (userId) baselineSeen(userId, page.results);
      setConversations(page.results);
      setNextCursor(page.has_more ? page.next_cursor : null);
    } catch (error) {
      setLoadError(describeError(error));
    } finally {
      setIsLoading(false);
    }
  }, [userId]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => subscribeChatSeen(() => setSeenVersion((version) => version + 1)), []);

  // seenVersion se lee para que la lista se vuelva a renderizar.
  void seenVersion;
  const seen = userId ? loadSeen(userId) : null;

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
      <PageHeader title="Chat" subtitle="Conversaciones con chicos y chicas con quienes podés comunicarte." />

      {isLoading && <LoadingState />}
      {loadError && <ErrorNotice message={loadError} onRetry={load} />}

      {!isLoading && !loadError && (
        <>
          {conversations.length === 0 && (
            <p className={styles.status}>
              Todavía no tenés conversaciones. Aparecen acá cuando el chico o la chica inicia el chat.
              {' '}Si querés registrar a un hijo, podés hacerlo desde <Link to="/dashboard/family">Familia</Link>.
            </p>
          )}

          <div className={styles.list}>
            {conversations.map((conversation) => (
              <ConversationItem
                key={conversation.conversation_id}
                conversation={conversation}
                hasNewActivity={hasNewActivity(conversation, seen)}
              />
            ))}
          </div>

          {moreError && <ErrorNotice message={moreError} />}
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
