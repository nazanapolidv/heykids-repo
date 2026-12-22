import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/context/AuthContext';
import { describeError } from '../../shared/api/describeError';
import { ErrorNotice } from '../../shared/components/ErrorNotice';
import { LoadingState } from '../../shared/components/LoadingState';
import { PageHeader } from '../../shared/components/PageHeader';
import { formatDateTime } from '../../shared/format/formatDateTime';
import { childMessagingService } from './api/childMessagingService';
import { ChatRow } from './components/ChatRow';
import { SupervisionNotice } from './components/SupervisionNotice';
import { hasSeenSupervisionNotice, markSupervisionNoticeSeen } from './supervisionNoticeSeen';
import { buildFriendRows, type FriendRow } from './friendRows';
import type { AdultCounterpart, ChatRouteState, ChildContact, ChildConversation } from './types';
import styles from './ChildChatsPage.module.scss';

// Inicio del chico en la Web: con quién puede chatear. Arriba sus tutores
// (M4.5) y abajo sus amigos: los contactos que ya tiene (M3) y los chats que
// ya existen (M4). Las solicitudes por alias están en Contactos.

// Un chico tiene pocos contactos y chats; igual se corta para no pedir sin fin.
const MAX_PAGES = 5;

function activity(lastMessageAt: string | null, fallback: string): string {
  return lastMessageAt ? `Último mensaje ${formatDateTime(lastMessageAt)}` : fallback;
}

async function fetchAllContacts(): Promise<ChildContact[]> {
  const all: ChildContact[] = [];
  for (let page = 1; page <= MAX_PAGES; page++) {
    const result = await childMessagingService.listContacts(page);
    all.push(...result.results);
    if (!result.next) break;
  }
  return all;
}

async function fetchAllConversations(): Promise<ChildConversation[]> {
  const all: ChildConversation[] = [];
  let cursor: string | undefined;
  for (let page = 0; page < MAX_PAGES; page++) {
    const result = await childMessagingService.listConversations(cursor);
    all.push(...result.results);
    if (!result.has_more || !result.next_cursor) break;
    cursor = result.next_cursor;
  }
  return all;
}

export function ChildChatsPage() {
  const { session } = useAuth();
  const childId = session?.id;
  const navigate = useNavigate();
  const [tutors, setTutors] = useState<AdultCounterpart[]>([]);
  const [friends, setFriends] = useState<FriendRow[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [openingKey, setOpeningKey] = useState<string | null>(null);
  const [openError, setOpenError] = useState<string | null>(null);
  const [showNotice, setShowNotice] = useState(() => (childId ? !hasSeenSupervisionNotice(childId) : false));

  const load = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const [tutorsPage, contacts, conversations] = await Promise.all([
        childMessagingService.listAdultCounterparts(),
        fetchAllContacts(),
        fetchAllConversations(),
      ]);
      setTutors(tutorsPage.results);
      setFriends(buildFriendRows(contacts, conversations));
    } catch (error) {
      setLoadError(describeError(error));
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  function dismissNotice() {
    if (childId) markSupervisionNoticeSeen(childId);
    setShowNotice(false);
  }

  function openChat(channel: 'amigo' | 'tutor', conversationId: string, state: ChatRouteState) {
    navigate(`/chico/chat/${channel}/${conversationId}`, { state });
  }

  async function openTutor(tutor: AdultCounterpart) {
    if (openingKey) return;
    setOpenError(null);
    const state = { alias: tutor.alias, communicationEnabled: tutor.communication_enabled };
    if (tutor.conversation_id) {
      openChat('tutor', tutor.conversation_id, state);
      return;
    }
    setOpeningKey(`tutor:${tutor.adult_id}`);
    try {
      const conversation = await childMessagingService.resolveAdultConversation(tutor.adult_id);
      openChat('tutor', conversation.id, state);
    } catch (error) {
      setOpenError(describeError(error));
    } finally {
      setOpeningKey(null);
    }
  }

  async function openFriend(friend: FriendRow) {
    if (openingKey) return;
    setOpenError(null);
    const state = { alias: friend.alias, communicationEnabled: friend.communicationEnabled };
    if (friend.conversationId) {
      openChat('amigo', friend.conversationId, state);
      return;
    }
    if (!friend.relationshipId) return;
    setOpeningKey(`amigo:${friend.alias}`);
    try {
      const conversation = await childMessagingService.resolveConversation(friend.relationshipId);
      openChat('amigo', conversation.id, {
        alias: conversation.counterpart_alias,
        communicationEnabled: conversation.communication_enabled,
      });
    } catch (error) {
      setOpenError(describeError(error));
    } finally {
      setOpeningKey(null);
    }
  }

  function tutorSubtitle(tutor: AdultCounterpart): string {
    if (!tutor.communication_enabled) return 'Por ahora no podés chatear con esta persona';
    return activity(tutor.last_message_at, 'Tocá para escribirle');
  }

  function friendSubtitle(friend: FriendRow): string {
    if (!friend.communicationEnabled) return 'Ya no podés chatear con este contacto';
    return activity(friend.lastMessageAt, 'Todavía no chatearon. ¡Escribile!');
  }

  return (
    <div>
      <PageHeader title="Chats" subtitle={session ? `Hola, @${session.alias}.` : undefined} />

      {showNotice && <SupervisionNotice onDismiss={dismissNotice} />}

      {isLoading && <LoadingState />}
      {loadError && <ErrorNotice message={loadError} onRetry={load} />}
      {openError && <ErrorNotice message={openError} />}

      {!isLoading && !loadError && (
        <>
          <section className={styles.section}>
            <h2 className={styles.sectionTitle}>Mis tutores</h2>
            {tutors.length === 0 ? (
              <p className={styles.empty}>Todavía no tenés tutores para chatear.</p>
            ) : (
              <div className={styles.list}>
                {tutors.map((tutor) => (
                  <ChatRow
                    key={tutor.adult_id}
                    alias={tutor.alias}
                    subtitle={tutorSubtitle(tutor)}
                    onOpen={() => openTutor(tutor)}
                    disabled={!tutor.communication_enabled && !tutor.conversation_id}
                    isOpening={openingKey === `tutor:${tutor.adult_id}`}
                  />
                ))}
              </div>
            )}
          </section>

          <section className={styles.section}>
            <h2 className={styles.sectionTitle}>Mis amigos</h2>
            {friends.length === 0 ? (
              <p className={styles.empty}>
                Todavía no tenés amigos agregados. <Link to="/chico/contactos">Buscá un amigo por alias</Link>.
              </p>
            ) : (
              <div className={styles.list}>
                {friends.map((friend) => (
                  <ChatRow
                    key={friend.alias}
                    alias={friend.alias}
                    subtitle={friendSubtitle(friend)}
                    onOpen={() => openFriend(friend)}
                    disabled={!friend.conversationId && !friend.communicationEnabled}
                    isOpening={openingKey === `amigo:${friend.alias}`}
                  />
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
