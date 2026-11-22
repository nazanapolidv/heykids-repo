import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, Navigate, useLocation, useParams } from 'react-router-dom';
import { ArrowLeft, RefreshCw } from 'lucide-react';
import { PageHeader } from '../../shared/components/PageHeader';
import { ErrorNotice } from '../../shared/components/ErrorNotice';
import { LoadingState } from '../../shared/components/LoadingState';
import { MessageBubble } from '../../shared/components/MessageBubble';
import { useChildDirectory } from '../../shared/families/useChildDirectory';
import { supervisionService } from './api/supervisionService';
import { SupervisionNotice } from './components/SupervisionNotice';
import { conversationTypeLabel } from './conversationTypeLabel';
import { describeSupervisionError, isNotAvailable } from './errors';
import type { SupervisedConversation, SupervisedMessage } from './types';
import styles from './SupervisedThreadPage.module.scss';

// Hilo de una conversación del hijo, de solo lectura (R-03). Los mensajes se
// muestran DESCIFRADOS, así que:
// - solo viven en el estado de esta pantalla: sin caché, sin storage, sin logs;
// - no hay polling en segundo plano: se actualiza a pedido ("Actualizar"), para
//   no seguir leyendo contenido sensible mientras nadie mira la pantalla;
// - si se pierde el acceso (tutela revocada) se descarta todo lo mostrado;
// - cada (hijo, conversación) tiene su propio estado (key), así una respuesta
//   tardía de otra conversación no puede llegar a esta.

const MAX_CATCH_UP_PAGES = 5;

function mergeMessages(current: SupervisedMessage[], incoming: SupervisedMessage[]): SupervisedMessage[] {
  const byId = new Map(current.map((message) => [message.id, message]));
  for (const message of incoming) byId.set(message.id, message);
  return Array.from(byId.values()).sort((a, b) => a.sequence - b.sequence);
}

export function SupervisedThreadPage() {
  const { childId, conversationId } = useParams<{ childId: string; conversationId: string }>();
  if (!childId || !conversationId) return <Navigate to="/dashboard/supervision" replace />;

  return <SupervisedThread key={`${childId}:${conversationId}`} childId={childId} conversationId={conversationId} />;
}

interface SupervisedThreadProps {
  childId: string;
  conversationId: string;
}

// Se llega acá desde una alerta (AlertItem) con state.fromAlert.
function cameFromAlert(state: unknown): boolean {
  return typeof state === 'object' && state !== null && (state as { fromAlert?: unknown }).fromAlert === true;
}

function SupervisedThread({ childId, conversationId }: SupervisedThreadProps) {
  const fromAlert = cameFromAlert(useLocation().state);
  const { children } = useChildDirectory();
  const childAlias = children.find((child) => child.id === childId)?.alias ?? null;

  const [conversation, setConversation] = useState<SupervisedConversation | null>(null);
  const [messages, setMessages] = useState<SupervisedMessage[]>([]);
  const [olderCursor, setOlderCursor] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingOlder, setIsLoadingOlder] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  const isMounted = useRef(true);
  const listRef = useRef<HTMLDivElement>(null);
  const lastCursorRef = useRef<string | null>(null);

  useEffect(() => {
    isMounted.current = true;
    return () => {
      isMounted.current = false;
    };
  }, []);

  const lastMessage = messages[messages.length - 1];
  const lastMessageId = lastMessage?.id;

  useEffect(() => {
    lastCursorRef.current = lastMessage?.cursor ?? null;
  }, [lastMessage]);

  useEffect(() => {
    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [lastMessageId, isLoading]);

  // Perdió el acceso (o la función se apagó): no puede quedar contenido a la vista.
  const dropContent = useCallback((error: unknown) => {
    setConversation(null);
    setMessages([]);
    setOlderCursor(null);
    setLoadError(error);
  }, []);

  const load = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const [detail, page] = await Promise.all([
        supervisionService.getConversation(childId, conversationId),
        supervisionService.listMessages(childId, conversationId),
      ]);
      if (!isMounted.current) return;
      setConversation(detail);
      setMessages(page.results);
      setOlderCursor(page.has_more ? page.next_cursor : null);
    } catch (error) {
      if (isMounted.current) dropContent(error);
    } finally {
      if (isMounted.current) setIsLoading(false);
    }
  }, [childId, conversationId, dropContent]);

  useEffect(() => {
    load();
  }, [load]);

  async function loadOlder() {
    if (!olderCursor) return;
    setHistoryError(null);
    setIsLoadingOlder(true);
    try {
      const page = await supervisionService.listMessages(childId, conversationId, { before: olderCursor });
      if (!isMounted.current) return;
      setMessages((prev) => mergeMessages(prev, page.results));
      setOlderCursor(page.has_more ? page.next_cursor : null);
    } catch (error) {
      if (!isMounted.current) return;
      if (isNotAvailable(error)) dropContent(error);
      else setHistoryError(describeSupervisionError(error));
    } finally {
      if (isMounted.current) setIsLoadingOlder(false);
    }
  }

  // Trae lo que llegó después del último mensaje que se ve (hasta N páginas).
  async function refresh() {
    setRefreshError(null);
    setIsRefreshing(true);
    try {
      let cursor = lastCursorRef.current;
      for (let i = 0; i < MAX_CATCH_UP_PAGES; i++) {
        const result = await supervisionService.listMessages(childId, conversationId, cursor ? { after: cursor } : {});
        if (!isMounted.current) return;
        if (result.results.length === 0) break;
        setMessages((prev) => mergeMessages(prev, result.results));
        cursor = result.results[result.results.length - 1].cursor;
        if (!result.has_more) break;
      }
    } catch (error) {
      if (!isMounted.current) return;
      if (isNotAvailable(error)) dropContent(error);
      else setRefreshError(describeSupervisionError(error));
    } finally {
      if (isMounted.current) setIsRefreshing(false);
    }
  }

  const counterpartAlias = conversation?.counterpart_alias ?? null;
  const childLabel = childAlias ? `@${childAlias}` : 'tu hijo/a';

  return (
    <div>
      <PageHeader
        title={counterpartAlias ? `@${counterpartAlias}` : 'Conversación'}
        subtitle={
          conversation
            ? `${conversationTypeLabel(conversation.conversation_type)} · de ${childLabel}. Solo lectura.`
            : 'Conversación supervisada. Solo lectura.'
        }
      />

      <Link to={fromAlert ? '/dashboard/alerts' : `/dashboard/supervision/${childId}`} className={styles.back}>
        <ArrowLeft size={14} /> {fromAlert ? 'Volver a Alertas' : 'Volver'}
      </Link>

      <SupervisionNotice />

      {/* M8.8: si la alerta salió de un envío bloqueado, ese mensaje no está en el historial. */}
      {fromAlert && (
        <p className={styles.alertNote} role="note">
          Esta es la conversación donde se registró la alerta. Si el mensaje que la originó fue bloqueado, no aparece
          en el historial.
        </p>
      )}

      {isLoading && <LoadingState />}

      {!isLoading && loadError !== null && isNotAvailable(loadError) && (
        <p className={styles.unavailable} role="status">
          {describeSupervisionError(loadError)}
        </p>
      )}
      {!isLoading && loadError !== null && !isNotAvailable(loadError) && (
        <ErrorNotice message={describeSupervisionError(loadError)} onRetry={load} />
      )}

      {!isLoading && loadError === null && (
        <div className={styles.thread}>
          <div className={styles.messages} ref={listRef}>
            {olderCursor && (
              <button type="button" className={styles.olderButton} onClick={loadOlder} disabled={isLoadingOlder}>
                {isLoadingOlder ? 'Cargando…' : 'Cargar mensajes anteriores'}
              </button>
            )}
            {historyError && <ErrorNotice message={historyError} />}
            {messages.length === 0 && <p className={styles.empty}>Todavía no hay mensajes en esta conversación.</p>}
            {messages.map((message) => {
              const fromChild = message.sender_id === childId;
              return (
                <MessageBubble
                  key={message.id}
                  body={message.body}
                  sentByMe={fromChild}
                  createdAt={message.created_at}
                  senderLabel={fromChild ? childLabel : `@${counterpartAlias ?? 'contacto'}`}
                />
              );
            })}
          </div>

          <div className={styles.toolbar}>
            <button type="button" className={styles.refreshButton} onClick={refresh} disabled={isRefreshing}>
              <RefreshCw size={14} /> {isRefreshing ? 'Actualizando…' : 'Actualizar'}
            </button>
            <span className={styles.hint}>No se actualiza solo: tocá para ver mensajes nuevos.</span>
          </div>
          {refreshError && <ErrorNotice message={refreshError} />}
        </div>
      )}
    </div>
  );
}
