import { useEffect, useRef, useState } from 'react';
import { Link, Navigate, useLocation, useParams } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { ApiError } from '../../shared/api/apiClient';
import { describeError } from '../../shared/api/describeError';
import { ErrorNotice } from '../../shared/components/ErrorNotice';
import { LoadingState } from '../../shared/components/LoadingState';
import { MessageBubble } from '../../shared/components/MessageBubble';
import { MessageComposer } from '../../shared/components/MessageComposer';
import { PageHeader } from '../../shared/components/PageHeader';
import { childMessagingService } from './api/childMessagingService';
import { describeSendError, type SendErrorView } from './sendError';
import type { ChatChannel, ChatMessage, ChatRouteState } from './types';
import styles from './ChildChatThreadPage.module.scss';

// Conversación del chico con un amigo (CHILD↔CHILD) o con un tutor
// (CHILD↔tutor), por REST + polling como el chat del tutor en la Web. El
// backend revalida en cada envío que la comunicación siga habilitada y pasa
// cada mensaje entre chicos por Moderation.

const POLL_INTERVAL_MS = 5000;
const MAX_CATCH_UP_PAGES = 5;

const CHANNEL_BY_SEGMENT: Record<string, ChatChannel> = { amigo: 'child', tutor: 'adult' };

function mergeMessages(current: ChatMessage[], incoming: ChatMessage[]): ChatMessage[] {
  const byId = new Map(current.map((message) => [message.id, message]));
  for (const message of incoming) byId.set(message.id, message);
  return Array.from(byId.values()).sort((a, b) => a.sequence - b.sequence);
}

// Alias y estado del chat cuando no llegan desde la lista (URL directa o recarga).
async function fetchChatInfo(channel: ChatChannel, conversationId: string): Promise<ChatRouteState | null> {
  if (channel === 'child') {
    const conversation = await childMessagingService.getConversation(conversationId);
    return { alias: conversation.counterpart_alias, communicationEnabled: conversation.communication_enabled };
  }
  const tutors = await childMessagingService.listAdultCounterparts();
  const tutor = tutors.results.find((t) => t.conversation_id === conversationId);
  return tutor ? { alias: tutor.alias, communicationEnabled: tutor.communication_enabled } : null;
}

// Se remonta al cambiar de chat, para no arrastrar el título ni los mensajes
// del anterior.
export function ChildChatThreadPage() {
  const { conversationId } = useParams<{ conversationId: string }>();
  return <ChildChatThread key={conversationId} />;
}

function ChildChatThread() {
  const { channel: channelSegment, conversationId } = useParams<{ channel: string; conversationId: string }>();
  const channel = channelSegment ? CHANNEL_BY_SEGMENT[channelSegment] : undefined;
  const location = useLocation();
  const routeState = location.state as ChatRouteState | null;

  const [info, setInfo] = useState<ChatRouteState | null>(routeState);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [olderCursor, setOlderCursor] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingOlder, setIsLoadingOlder] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [sendError, setSendError] = useState<SendErrorView | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const lastCursorRef = useRef<string | null>(null);
  const pendingSendRef = useRef<{ id: string; body: string } | null>(null);

  const lastMessage = messages[messages.length - 1];
  const lastMessageId = lastMessage?.id;

  useEffect(() => {
    lastCursorRef.current = lastMessage?.cursor ?? null;
  }, [lastMessage]);

  useEffect(() => {
    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [lastMessageId, isLoading]);

  // Si no vino desde la lista, se averigua con quién es el chat. Si falla, el
  // chat igual funciona: solo cambia el título.
  useEffect(() => {
    if (routeState || !channel || !conversationId) return;
    let cancelled = false;
    fetchChatInfo(channel, conversationId)
      .then((found) => {
        if (!cancelled && found) setInfo(found);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [routeState, channel, conversationId]);

  useEffect(() => {
    if (!channel || !conversationId) return;

    let cancelled = false;
    setIsLoading(true);
    setLoadError(null);
    setMessages([]);
    setOlderCursor(null);

    childMessagingService
      .listMessages(channel, conversationId)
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
  }, [channel, conversationId]);

  useEffect(() => {
    if (!channel || !conversationId || isLoading || loadError) return;

    let cancelled = false;

    async function pollOnce() {
      if (document.hidden) return;
      try {
        let cursor = lastCursorRef.current;
        for (let page = 0; page < MAX_CATCH_UP_PAGES; page++) {
          const result = await childMessagingService.listMessages(channel!, conversationId!, cursor ? { after: cursor } : {});
          if (cancelled || result.results.length === 0) return;
          setMessages((prev) => mergeMessages(prev, result.results));
          cursor = result.results[result.results.length - 1].cursor;
          if (!result.has_more) return;
        }
      } catch (error) {
        // Un fallo transitorio se ignora; si se perdió el acceso al chat, se
        // corta el polling y se avisa.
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
  }, [channel, conversationId, isLoading, loadError]);

  if (!channel || !conversationId) return <Navigate to="/chico" replace />;

  async function loadOlder() {
    if (!olderCursor) return;
    setHistoryError(null);
    setIsLoadingOlder(true);
    try {
      const page = await childMessagingService.listMessages(channel!, conversationId!, { before: olderCursor });
      setMessages((prev) => mergeMessages(prev, page.results));
      setOlderCursor(page.has_more ? page.next_cursor : null);
    } catch (error) {
      setHistoryError(describeError(error));
    } finally {
      setIsLoadingOlder(false);
    }
  }

  // Reintentar el mismo texto (falló la red, o lo bloqueó Moderation y el chico
  // vuelve a enviar) reusa el id: es el mismo intento, no otro. Si cada envío
  // estrenara id, reenviar dos veces un mensaje bloqueado contaría como
  // reincidencia (docs/m5-moderation.md §15.2). Un texto distinto lleva id nuevo.
  async function handleSend(draft: string): Promise<boolean> {
    const body = draft.trim();
    if (!body) return false;
    setSendError(null);

    const clientMessageId = pendingSendRef.current?.body === body ? pendingSendRef.current.id : crypto.randomUUID();
    pendingSendRef.current = { id: clientMessageId, body };

    try {
      const sent = await childMessagingService.sendMessage(channel!, conversationId!, body, clientMessageId);
      setMessages((prev) => mergeMessages(prev, [sent]));
      pendingSendRef.current = null;
      return true;
    } catch (error) {
      setSendError(describeSendError(error, channel!));
      return false;
    }
  }

  const canWrite = info?.communicationEnabled ?? true;
  const subtitle = channel === 'adult' ? 'Chat con tu tutor.' : 'Chat con tu amigo/a.';

  return (
    <div>
      <PageHeader title={info ? `@${info.alias}` : 'Conversación'} subtitle={subtitle} />

      <Link to="/chico" className={styles.back}>
        <ArrowLeft size={14} /> Volver a mis chats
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
            {messages.length === 0 && <p className={styles.empty}>Todavía no hay mensajes. ¡Escribí el primero!</p>}
            {messages.map((message) => (
              <MessageBubble
                key={message.id}
                body={message.body}
                sentByMe={message.sent_by_me}
                createdAt={message.created_at}
              />
            ))}
          </div>
          {canWrite ? (
            <MessageComposer onSend={handleSend} error={sendError?.message ?? null} hint={sendError?.hint} />
          ) : (
            <p className={styles.disabled}>Ya no podés escribir en este chat.</p>
          )}
        </div>
      )}
    </div>
  );
}
