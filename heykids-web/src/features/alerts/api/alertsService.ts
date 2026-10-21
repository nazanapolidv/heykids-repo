import { apiClient } from '../../../shared/api/apiClient';
import type { AlertPage, AlertSummary } from '../types';

// Contrato real bajo /v1/alerts/ (M7). Solo tutores con permiso vigente sobre
// cada alerta; las respuestas llevan Cache-Control: no-store. No existen
// PATCH de estado ni "resolver": lo único que se puede hacer es leer.
const ALERTS_BASE = '/v1/alerts';

interface ListOptions {
  // 1 a 50 (el backend usa 20 si no se indica).
  limit?: number;
  offset?: number;
}

export const alertsService = {
  // Más recientes primero. Alertas que el tutor ya no puede ver (por ejemplo
  // tras perder la tutela) no aparecen ni cuentan para el offset.
  list: ({ limit, offset }: ListOptions = {}) => {
    const params = new URLSearchParams();
    if (limit !== undefined) params.set('limit', String(limit));
    if (offset) params.set('offset', String(offset));
    const query = params.toString();

    return apiClient.get<AlertPage>(`${ALERTS_BASE}/${query ? `?${query}` : ''}`);
  },

  // Idempotente: marcar una alerta ya leída devuelve la misma lectura. El body
  // va vacío a propósito (el backend rechaza cualquier parámetro).
  markRead: (alertId: string) => apiClient.post<AlertSummary>(`${ALERTS_BASE}/${alertId}/read/`, {}),
};
