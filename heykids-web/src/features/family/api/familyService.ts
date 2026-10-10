import { apiClient } from '../../../shared/api/apiClient';
import type { Child, Family, GuardianRelationship } from '../../../shared/families/types';
import type {
  CreateChildPayload,
  CreateFamilyPayload,
  GuardianInvitation,
  InviteGuardianPayload,
} from '../types';

// Escrituras y flujos de invitación de /v1/families/ (módulo families, M2 —
// mergeado a main). Las lecturas compartidas (listar families, hijos y tutores)
// están en shared/families/familiesDirectory porque contacts también las usa.
// No existe un endpoint "family actual del tutor": FamilyPage resuelve la
// Family activa listando y, si no hay ninguna, creando una la primera vez.
const FAMILIES_BASE = '/v1/families';

export const familyService = {
  createFamily: (payload: CreateFamilyPayload) => apiClient.post<Family>(`${FAMILIES_BASE}/`, payload),

  createChild: (familyId: string, payload: CreateChildPayload) =>
    apiClient.post<Child>(`${FAMILIES_BASE}/${familyId}/children/`, payload),

  revokeGuardian: (familyId: string, childId: string, relationshipId: string) =>
    apiClient.post<GuardianRelationship>(
      `${FAMILIES_BASE}/${familyId}/children/${childId}/guardians/${relationshipId}/revoke/`,
    ),

  // Solo el PRIMARY actual del hijo puede ver/crear estas invitaciones — el
  // backend devuelve 403 si se llama sin serlo (ver ChildGuardians).
  listChildInvitations: (familyId: string, childId: string) =>
    apiClient.get<GuardianInvitation[]>(`${FAMILIES_BASE}/${familyId}/children/${childId}/guardian-invitations/`),

  inviteGuardian: (familyId: string, childId: string, payload: InviteGuardianPayload) =>
    apiClient.post<GuardianInvitation>(
      `${FAMILIES_BASE}/${familyId}/children/${childId}/guardian-invitations/`,
      payload,
    ),

  cancelInvitation: (invitationId: string) =>
    apiClient.post<GuardianInvitation>(`${FAMILIES_BASE}/guardian-invitations/${invitationId}/cancel/`),

  listReceivedInvitations: () => apiClient.get<GuardianInvitation[]>(`${FAMILIES_BASE}/guardian-invitations/`),

  acceptInvitation: (invitationId: string) =>
    apiClient.post<GuardianRelationship>(`${FAMILIES_BASE}/guardian-invitations/${invitationId}/accept/`),

  rejectInvitation: (invitationId: string) =>
    apiClient.post<GuardianInvitation>(`${FAMILIES_BASE}/guardian-invitations/${invitationId}/reject/`),
};
