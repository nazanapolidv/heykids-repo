import { apiClient } from '../../../shared/api/apiClient';
import type { GuardianRelationship } from '../../../shared/types/user';

export const familyService = {
  listRelationships: () => apiClient.get<GuardianRelationship[]>('/families/relationships'),

  inviteSecondaryTutor: (childId: string, email: string) =>
    apiClient.post<void>('/families/invite-tutor', { childId, email }),

  revokeRelationship: (relationshipId: string) =>
    apiClient.patch<GuardianRelationship>(`/families/relationships/${relationshipId}`, {
      status: 'REVOKED',
    }),

  createChildProfile: (displayName: string) =>
    apiClient.post<GuardianRelationship>('/families/children', { displayName }),
};
