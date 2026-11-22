import { apiClient } from '@/shared/api/apiClient';

import type { AlertPage, AlertSummary } from '../types';

// Contrato real bajo /v1/alerts/ (M7). Solo tutores con permiso vigente sobre
// cada alerta; las respuestas llevan Cache-Control: no-store. No hay "resolver"
// ni cambios de estado: lo único que se puede hacer es leer.
const ALERTS_BASE = '/v1/alerts';

interface AlertDTO {
  alert_id: string;
  subject_child_id: string;
  conversation_id: string;
  event_at: string;
  granted_at: string;
  read_at: string | null;
}

interface AlertPageDTO {
  results: AlertDTO[];
  next_offset: number | null;
}

function mapAlert(dto: AlertDTO): AlertSummary {
  return {
    alertId: dto.alert_id,
    subjectChildId: dto.subject_child_id,
    conversationId: dto.conversation_id,
    eventAt: dto.event_at,
    grantedAt: dto.granted_at,
    readAt: dto.read_at,
  };
}

interface ListOptions {
  // 1 a 50 (el backend usa 20 si no se indica).
  limit?: number;
  offset?: number;
}

export const alertsService = {
  // Más recientes primero. Las alertas que el tutor ya no puede ver (por
  // ejemplo, tras perder la tutela) no aparecen ni cuentan para el offset.
  list: async ({ limit, offset }: ListOptions = {}): Promise<AlertPage> => {
    const params = new URLSearchParams();
    if (limit !== undefined) params.set('limit', String(limit));
    if (offset) params.set('offset', String(offset));
    const query = params.toString();
    const dto = await apiClient.get<AlertPageDTO>(`${ALERTS_BASE}/${query ? `?${query}` : ''}`);
    return { results: dto.results.map(mapAlert), nextOffset: dto.next_offset };
  },

  // Idempotente: marcar una alerta ya leída devuelve la misma lectura. El body
  // va vacío a propósito (el backend rechaza cualquier parámetro).
  markRead: async (alertId: string): Promise<AlertSummary> =>
    mapAlert(await apiClient.post<AlertDTO>(`${ALERTS_BASE}/${alertId}/read/`, {})),
};
