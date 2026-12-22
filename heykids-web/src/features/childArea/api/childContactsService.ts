import { apiClient } from '../../../shared/api/apiClient';
import type { PageNumberPage } from '../types';

export type RequestStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'CANCELLED';

export interface ContactRequest {
  id: string;
  other_alias: string;
  direction: 'SENT' | 'RECEIVED';
  status: RequestStatus;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export const childContactsService = {
  discover: (alias: string) =>
    apiClient.post<{ alias: string }>('/v1/contacts/discovery/alias/', { alias }),
  requestByAlias: (alias: string) =>
    apiClient.post<{ id: string; target_alias: string; status: RequestStatus; created_at: string }>(
      '/v1/contacts/requests/by-alias/', { alias },
    ),
  sent: (page: number) =>
    apiClient.get<PageNumberPage<ContactRequest>>(`/v1/contacts/requests/sent/?page=${page}`),
  received: (page: number) =>
    apiClient.get<PageNumberPage<ContactRequest>>(`/v1/contacts/requests/received/?page=${page}`),
};
