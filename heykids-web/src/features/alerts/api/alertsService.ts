import { apiClient } from '../../../shared/api/apiClient';
import type { Alert } from '../types';

export const alertsService = {
  listForChild: (childId: string) => apiClient.get<Alert[]>(`/alerts?childId=${childId}`),

  markSeen: (alertId: string) => apiClient.patch<Alert>(`/alerts/${alertId}`, { status: 'SEEN' }),

  resolve: (alertId: string) => apiClient.patch<Alert>(`/alerts/${alertId}`, { status: 'RESOLVED' }),
};
