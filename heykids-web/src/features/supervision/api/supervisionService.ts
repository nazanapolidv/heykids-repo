import { apiClient } from '../../../shared/api/apiClient';
import type { CursorPage, ListMessagesOptions, SupervisedConversation, SupervisedMessage } from '../types';

// Todas las rutas exigen tutela PRIMARY o SECONDARY vigente sobre ESE hijo y
// responden con Cache-Control: no-store. Detrás del flag
// M45_SUPERVISION_API_ENABLED: apagado, todo devuelve 404 (ver errors.ts).
// A propósito NO pasan por cachedRead: lo que se lee es contenido descifrado.
const SUPERVISION_BASE = '/v1/messaging/supervision/children';

export const supervisionService = {
  // Más recientes primero. Un cursor es válido solo para el hijo con el que se
  // obtuvo: al cambiar de hijo se empieza de cero.
  listConversations: (childId: string, cursor?: string) =>
    apiClient.get<CursorPage<SupervisedConversation>>(
      `${SUPERVISION_BASE}/${childId}/conversations/${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ''}`,
    ),

  // Sin query: el backend rechaza parámetros desconocidos con 400.
  getConversation: (childId: string, conversationId: string) =>
    apiClient.get<SupervisedConversation>(`${SUPERVISION_BASE}/${childId}/conversations/${conversationId}/`),

  // Sin opciones devuelve lo más reciente (de más viejo a más nuevo dentro de
  // la página). `before` y `after` son excluyentes.
  listMessages: (childId: string, conversationId: string, options: ListMessagesOptions = {}) => {
    const params = new URLSearchParams();
    if (options.before) params.set('before', options.before);
    if (options.after) params.set('after', options.after);
    if (options.limit) params.set('limit', String(options.limit));
    const query = params.toString();

    return apiClient.get<CursorPage<SupervisedMessage>>(
      `${SUPERVISION_BASE}/${childId}/conversations/${conversationId}/messages/${query ? `?${query}` : ''}`,
    );
  },
};
