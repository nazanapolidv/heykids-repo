import { apiClient } from '../../../shared/api/apiClient';
import type { AdultConversationSummary, ChatMessage, CursorPage, ListMessagesOptions } from '../types';

// Contrato real bajo /v1/messaging/adult-conversations/ (M4.5 + bandeja
// post-M6). La bandeja lista los chats del tutor; no hay resolve del lado
// adulto: la conversación la crea siempre el hijo.
const ADULT_CONVERSATIONS_BASE = '/v1/messaging/adult-conversations';

export const messagingService = {
  // Más recientes primero, de a 50 con cursor firmado.
  listConversations: (cursor?: string) =>
    apiClient.get<CursorPage<AdultConversationSummary>>(
      `${ADULT_CONVERSATIONS_BASE}/${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ''}`,
    ),

  listMessages: (conversationId: string, options: ListMessagesOptions = {}) => {
    const params = new URLSearchParams();
    if (options.before) params.set('before', options.before);
    if (options.after) params.set('after', options.after);
    if (options.limit) params.set('limit', String(options.limit));
    const query = params.toString();

    return apiClient.get<CursorPage<ChatMessage>>(
      `${ADULT_CONVERSATIONS_BASE}/${conversationId}/messages/${query ? `?${query}` : ''}`,
    );
  },

  // client_message_id hace el envío idempotente: reusar el mismo id para
  // reintentar el mismo texto no duplica el mensaje.
  sendMessage: (conversationId: string, body: string, clientMessageId: string) =>
    apiClient.post<ChatMessage>(`${ADULT_CONVERSATIONS_BASE}/${conversationId}/messages/`, {
      body,
      client_message_id: clientMessageId,
    }),
};
