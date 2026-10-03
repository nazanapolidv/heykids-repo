import { apiClient } from '../../../shared/api/apiClient';
import type { ChatMessage, CursorPage, ListMessagesOptions } from '../types';

// Contrato real bajo /v1/messaging/adult-conversations/ (M4.5). El tutor
// necesita el conversation_id: hoy el backend no expone un listado ni un
// resolve del lado adulto (ver project-m5-roadmap-status).
const ADULT_CONVERSATIONS_BASE = '/v1/messaging/adult-conversations';

export const messagingService = {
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
