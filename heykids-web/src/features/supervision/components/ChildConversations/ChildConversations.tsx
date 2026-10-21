import { useCallback, useEffect, useRef, useState } from 'react';
import { ErrorNotice } from '../../../../shared/components/ErrorNotice';
import { LoadingState } from '../../../../shared/components/LoadingState';
import { supervisionService } from '../../api/supervisionService';
import { NOT_AVAILABLE_MESSAGE, describeSupervisionError, isNotAvailable } from '../../errors';
import type { SupervisedConversation } from '../../types';
import { SupervisedConversationItem } from '../SupervisedConversationItem';
import styles from './ChildConversations.module.scss';

interface ChildConversationsProps {
  childId: string;
  childAlias: string;
}

// El listado no es un snapshot: al pedir la página siguiente se reconcilia por
// id para no duplicar filas si algo cambió entre páginas.
function mergeConversations(current: SupervisedConversation[], incoming: SupervisedConversation[]) {
  const byId = new Map(current.map((conversation) => [conversation.id, conversation]));
  for (const conversation of incoming) byId.set(conversation.id, conversation);
  return Array.from(byId.values());
}

// Conversaciones de UN hijo. Quien lo usa le pone key = id del hijo: así cambiar
// de hijo monta una instancia nueva (sin lista ni cursor del anterior) y la
// respuesta tardía de un hijo anterior no puede llegar a repoblar la pantalla.
export function ChildConversations({ childId, childAlias }: ChildConversationsProps) {
  const [conversations, setConversations] = useState<SupervisedConversation[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [moreError, setMoreError] = useState<string | null>(null);
  const isMounted = useRef(true);

  useEffect(() => {
    isMounted.current = true;
    return () => {
      isMounted.current = false;
    };
  }, []);

  const load = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const page = await supervisionService.listConversations(childId);
      if (!isMounted.current) return;
      setConversations(page.results);
      setNextCursor(page.has_more ? page.next_cursor : null);
    } catch (error) {
      if (!isMounted.current) return;
      // Sin datos viejos: si se perdió el acceso, no queda nada sensible a la vista.
      setConversations([]);
      setNextCursor(null);
      setLoadError(error);
    } finally {
      if (isMounted.current) setIsLoading(false);
    }
  }, [childId]);

  useEffect(() => {
    load();
  }, [load]);

  async function loadMore() {
    if (!nextCursor) return;
    setMoreError(null);
    setIsLoadingMore(true);
    try {
      const page = await supervisionService.listConversations(childId, nextCursor);
      if (!isMounted.current) return;
      setConversations((prev) => mergeConversations(prev, page.results));
      setNextCursor(page.has_more ? page.next_cursor : null);
    } catch (error) {
      if (isMounted.current) setMoreError(describeSupervisionError(error));
    } finally {
      if (isMounted.current) setIsLoadingMore(false);
    }
  }

  if (isLoading) return <LoadingState label="Cargando conversaciones…" />;

  if (loadError) {
    // Flag apagado o sin acceso (el backend no los distingue): no es un fallo
    // transitorio ni hay nada que reintentar.
    if (isNotAvailable(loadError)) {
      return (
        <p className={styles.unavailable} role="status">
          {NOT_AVAILABLE_MESSAGE}
        </p>
      );
    }
    return <ErrorNotice message={describeSupervisionError(loadError)} onRetry={load} />;
  }

  return (
    <>
      {conversations.length === 0 && <p className={styles.status}>@{childAlias} todavía no tiene conversaciones.</p>}

      <div className={styles.list}>
        {conversations.map((conversation) => (
          <SupervisedConversationItem key={conversation.id} childId={childId} conversation={conversation} />
        ))}
      </div>

      {moreError && <ErrorNotice message={moreError} />}
      {nextCursor && (
        <button type="button" className={styles.moreButton} onClick={loadMore} disabled={isLoadingMore}>
          {isLoadingMore ? 'Cargando…' : 'Cargar más conversaciones'}
        </button>
      )}
    </>
  );
}
