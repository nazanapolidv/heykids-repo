import { apiClient } from '@/shared/api/apiClient';
import type { ChildLoginPayload, ChildSession } from '../types';

export const authService = {
  login: (payload: ChildLoginPayload) => apiClient.post<ChildSession>('/auth/child/login', payload),

  logout: () => apiClient.post<void>('/auth/logout'),

  getSession: () => apiClient.get<ChildSession>('/auth/session'),
};
