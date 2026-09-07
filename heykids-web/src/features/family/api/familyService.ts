import { apiClient } from '../../../shared/api/apiClient';
import type { Child, CreateChildPayload, CreateFamilyPayload, Family } from '../types';

// Contrato real bajo /v1/families/ (módulo families, M2 — mergeado a main).
// No existe un endpoint "family actual del tutor": FamilyPage resuelve la
// Family activa listando y, si no hay ninguna, creando una la primera vez.
const FAMILIES_BASE = '/v1/families';

export const familyService = {
  listFamilies: () => apiClient.get<Family[]>(`${FAMILIES_BASE}/`),

  createFamily: (payload: CreateFamilyPayload) => apiClient.post<Family>(`${FAMILIES_BASE}/`, payload),

  listChildren: (familyId: string) => apiClient.get<Child[]>(`${FAMILIES_BASE}/${familyId}/children/`),

  createChild: (familyId: string, payload: CreateChildPayload) =>
    apiClient.post<Child>(`${FAMILIES_BASE}/${familyId}/children/`, payload),
};
