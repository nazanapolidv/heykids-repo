import { apiClient } from '../../../shared/api/apiClient';
import { clearReadCache } from '../../../shared/api/readCache';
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

// Transferir la tutela PRIMARY, salir de una Family o archivarla cambia qué
// puede ver y hacer el tutor en Contactos y Supervisión (que dependen de ser
// PRIMARY o de pertenecer a la Family). Por eso, igual que las escrituras de
// contactos, vacían la caché de lecturas — aunque fallen, por si el estado ya
// cambió del lado del servidor.
async function structuralWrite<T>(request: () => Promise<T>): Promise<T> {
  try {
    return await request();
  } finally {
    clearReadCache();
  }
}

export const familyService = {
  createFamily: (payload: CreateFamilyPayload) => apiClient.post<Family>(`${FAMILIES_BASE}/`, payload),

  createChild: (familyId: string, payload: CreateChildPayload) =>
    apiClient.post<Child>(`${FAMILIES_BASE}/${familyId}/children/`, payload),

  revokeGuardian: (familyId: string, childId: string, relationshipId: string) =>
    apiClient.post<GuardianRelationship>(
      `${FAMILIES_BASE}/${familyId}/children/${childId}/guardians/${relationshipId}/revoke/`,
    ),

  // Solo el PRIMARY actual del hijo, hacia uno de sus SECONDARY activos. Los dos
  // cambian de rol a la vez: el que transfiere queda como SECONDARY. Devuelve la
  // relación del nuevo PRIMARY. 403 si quien llama no es el PRIMARY; 409 si el
  // destino no es elegible o la Family no está activa.
  transferPrimary: (familyId: string, childId: string, relationshipId: string) =>
    structuralWrite(() =>
      apiClient.post<GuardianRelationship>(`${FAMILIES_BASE}/${familyId}/children/${childId}/transfer-primary/`, {
        relationship_id: relationshipId,
      }),
    ),

  // Cualquier adulto con membresía activa. Solo es posible si la Family no tiene
  // hijos activos ni invitaciones pendientes (409 si no). Una Family archivada
  // deja de aparecer en el listado.
  archiveFamily: (familyId: string) =>
    structuralWrite(() => apiClient.post<Family>(`${FAMILIES_BASE}/${familyId}/archive/`)),

  // Responde 204. 409 si el tutor es PRIMARY de algún hijo (tiene que transferir
  // antes), si es el último adulto, o si su salida dejaría a un hijo sin dos
  // tutores adultos distintos con un PRIMARY. Al salir se revocan sus tutelas
  // SECONDARY.
  leaveFamily: (familyId: string) =>
    structuralWrite(() => apiClient.post<void>(`${FAMILIES_BASE}/${familyId}/leave/`)),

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
