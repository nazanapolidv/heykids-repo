import { apiClient } from '../../../shared/api/apiClient';
import type {
  AdultCounterpart,
  ChatChannel,
  ChatMessage,
  ChildContact,
  ChildConversation,
  CursorPage,
  ListMessagesOptions,
  PageNumberPage,
} from '../types';

// Endpoints del lado del chico (todos IsChild en el backend). Son los mismos
// que usa la app Mobile: docs/m4-messaging.md y docs/m4.5-family-messaging-
// dual-guardianship.md. El cifrado es transparente: acá viaja texto plano.

const MESSAGES_BASE: Record<ChatChannel, string> = {
  child: '/v1/messaging/conversations',
  adult: '/v1/messaging/adult-conversations',
};

function withCursor(path: string, cursor?: string): string {
  return cursor ? `${path}?cursor=${encodeURIComponent(cursor)}` : path;
}

export const childMessagingService = {
  listConversations: (cursor?: string) =>
    apiClient.get<CursorPage<ChildConversation>>(withCursor('/v1/messaging/conversations/', cursor)),

  getConversation: (conversationId: string) =>
    apiClient.get<ChildConversation>(`/v1/messaging/conversations/${conversationId}/`),

  // Abre (o crea) el chat con un contacto. Si ya existe devuelve el mismo.
  resolveConversation: (relationshipId: string) =>
    apiClient.post<ChildConversation>('/v1/messaging/conversations/resolve/', { relationship_id: relationshipId }),

  listAdultCounterparts: (cursor?: string) =>
    apiClient.get<CursorPage<AdultCounterpart>>(withCursor('/v1/messaging/adult-counterparts/', cursor)),

  // Abre (o crea) el chat con un tutor; el adult_id sale de listAdultCounterparts.
  resolveAdultConversation: (adultId: string) =>
    apiClient.post<{ id: string; conversation_type: string; created_at: string }>(
      '/v1/messaging/adult-conversations/resolve/',
      { adult_id: adultId },
    ),

  listContacts: (page = 1) => apiClient.get<PageNumberPage<ChildContact>>(`/v1/contacts/?page=${page}`),

  listMessages: (channel: ChatChannel, conversationId: string, options: ListMessagesOptions = {}) => {
    const params = new URLSearchParams();
    if (options.before) params.set('before', options.before);
    if (options.after) params.set('after', options.after);
    if (options.limit) params.set('limit', String(options.limit));
    const query = params.toString();

    return apiClient.get<CursorPage<ChatMessage>>(
      `${MESSAGES_BASE[channel]}/${conversationId}/messages/${query ? `?${query}` : ''}`,
    );
  },

  // client_message_id hace el envío idempotente: el mismo id con el mismo
  // texto es un reintento, no un mensaje nuevo (ver ChildChatThreadPage).
  sendMessage: (channel: ChatChannel, conversationId: string, body: string, clientMessageId: string) =>
    apiClient.post<ChatMessage>(`${MESSAGES_BASE[channel]}/${conversationId}/messages/`, {
      body,
      client_message_id: clientMessageId,
    }),
};
