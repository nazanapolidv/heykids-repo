import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { PageHeader } from '../../shared/components/PageHeader';
import { ApiError } from '../../shared/api/apiClient';
import { useAuth } from '../auth/context/AuthContext';
import { markSeen } from './chatSeen';
import { describeError } from '../../shared/api/describeError';
import { ErrorNotice } from '../../shared/components/ErrorNotice';
import { LoadingState } from '../../shared/components/LoadingState';
import { messagingService } from './api/messagingService';
import { MessageBubble } from '../../shared/components/MessageBubble';
import { MessageComposer } from '../../shared/components/MessageComposer';
import type { ChatMessage } from './types';
import styles from './ChatThreadPage.module.scss';

// Chat de un adulto con un menor autorizado (conversación CHILD_ADULT) por REST + polling,
// sin WebSocket todavía. Solo lee historial y responde: la conversación la
// crea siempre el hijo (decisión confirmada, ver types.ts). Se llega desde la
// bandeja (ChatPage), que pasa el alias del hijo por el estado del router;
// si se abre la URL directo, el título cae a "Conversación".

const POLL_INTERVAL_MS = 5000;
const MAX_CATCH_UP_PAGES = 5;

function mergeMessages(current: ChatMessage[], incoming: ChatMessage[]): ChatMessage[] {
  const byId = new Map(current.map((message) => [message.id, message]));
  for (const message of incoming) byId.set(message.id, message);
  return Array.from(byId.values()).sort((a, b) => a.sequence - b.sequence);
}

export function ChatThreadPage() {
  const { conversationId } = useParams<{ conversationId: string }>();
  const { session } = useAuth();
  const location = useLocation();
  const childAlias = (location.state as { childAlias?: string } | null)?.childAlias;
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [olderCursor, setOlderCursor] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingOlder, setIsLoadingOlder] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const lastCursorRef = useRef<string | null>(null);
  const pendingSendRef = useRef<{ id: string; body: string } | null>(null);

  const lastMessage = messages[messages.length - 1];
  const lastMessageId = lastMessage?.id;

  useEffect(() => {
    lastCursorRef.current = lastMessage?.cursor ?? null;
  }, [lastMessage]);

  // Mientras el hilo está abierto, todo lo que llega cuenta como visto: así el
  // indicador "Nuevo" del menú y de la bandeja solo marca lo que no se leyó.
  const userId = session?.id;
  useEffect(() => {
    if (userId && conversationId && lastMessage) markSeen(userId, conversationId, lastMessage.created_at);
  }, [userId, conversationId, lastMessage]);

  useEffect(() => {
    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [lastMessageId, isLoading]);

  useEffect(() => {
    if (!conversationId) return;

    let cancelled = false;
    setIsLoading(true);
    setLoadError(null);
    setMessages([]);
    setOlderCursor(null);

    messagingService
      .listMessages(conversationId)
      .then((page) => {
        if (cancelled) return;
        setMessages(page.results);
        setOlderCursor(page.has_more ? page.next_cursor : null);
      })
      .catch((error) => {
        if (!cancelled) setLoadError(describeError(error));
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [conversationId]);

  useEffect(() => {
    if (!conversationId || isLoading || loadError) return;

    let cancelled = false;

    async function pollOnce() {
      if (document.hidden) return;
      try {
        let cursor = lastCursorRef.current;
        for (let page = 0; page < MAX_CATCH_UP_PAGES; page++) {
          const result = await messagingService.listMessages(conversationId!, cursor ? { after: cursor } : {});
          if (cancelled || result.results.length === 0) return;
          setMessages((prev) => mergeMessages(prev, result.results));
          cursor = result.results[result.results.length - 1].cursor;
          if (!result.has_more) return;
        }
      } catch (error) {
        // Un fallo transitorio se ignora; si se perdió el acceso a la
        // conversación (tutela revocada), se corta el polling y se avisa.
        if (!cancelled && error instanceof ApiError && (error.status === 403 || error.status === 404)) {
          setLoadError(describeError(error));
        }
      }
    }

    const timer = setInterval(pollOnce, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [conversationId, isLoading, loadError]);

  async function loadOlder() {
    if (!conversationId || !olderCursor) return;
    setHistoryError(null);
    setIsLoadingOlder(true);
    try {
      const page = await messagingService.listMessages(conversationId, { before: olderCursor });
      setMessages((prev) => mergeMessages(prev, page.results));
      setOlderCursor(page.has_more ? page.next_cursor : null);
    } catch (error) {
      setHistoryError(describeError(error));
    } finally {
      setIsLoadingOlder(false);
    }
  }

  // El mismo texto reintentado reusa su client_message_id (idempotente); un
  // texto distinto necesita un id nuevo o el backend responde 409.
  async function handleSend(body: string): Promise<boolean> {
    if (!conversationId) return false;
    setSendError(null);

    const clientMessageId = pendingSendRef.current?.body === body ? pendingSendRef.current.id : crypto.randomUUID();
    pendingSendRef.current = { id: clientMessageId, body };

    try {
      const sent = await messagingService.sendMessage(conversationId, body, clientMessageId);
      setMessages((prev) => mergeMessages(prev, [sent]));
      pendingSendRef.current = null;
      return true;
    } catch (error) {
      setSendError(describeError(error));
      return false;
    }
  }

  return (
    <div>
      <PageHeader
        title={childAlias ? `@${childAlias}` : 'Conversación'}
        subtitle="Chat con tu hijo/a. Los mensajes nuevos se actualizan solos."
      />

      <Link to="/dashboard/chat" className={styles.back}>
        <ArrowLeft size={14} /> Volver
      </Link>

      {isLoading && <LoadingState />}
      {loadError && <ErrorNotice message={loadError} />}

      {!isLoading && !loadError && (
        <div className={styles.thread}>
          <div className={styles.messages} ref={listRef}>
            {olderCursor && (
              <button type="button" className={styles.olderButton} onClick={loadOlder} disabled={isLoadingOlder}>
                {isLoadingOlder ? 'Cargando…' : 'Cargar mensajes anteriores'}
              </button>
            )}
            {historyError && <ErrorNotice message={historyError} />}
            {messages.length === 0 && <p className={styles.empty}>Todavía no hay mensajes en esta conversación.</p>}
            {messages.map((message) => (
              <MessageBubble
                key={message.id}
                body={message.body}
                sentByMe={message.sent_by_me}
                createdAt={message.created_at}
              />
            ))}
          </div>
          <MessageComposer onSend={handleSend} error={sendError} />
        </div>
      )}
    </div>
  );
}
