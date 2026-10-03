import { apiClient } from '../api/apiClient';
import type { Child, Family, GuardianRelationship } from './types';

// Lecturas de /v1/families/ compartidas entre features (ver types.ts). Las
// escrituras (crear, invitar, revocar...) siguen en features/family.
const FAMILIES_BASE = '/v1/families';

export const familiesDirectory = {
  listFamilies: () => apiClient.get<Family[]>(`${FAMILIES_BASE}/`),

  listChildren: (familyId: string) => apiClient.get<Child[]>(`${FAMILIES_BASE}/${familyId}/children/`),

  listGuardians: (familyId: string, childId: string) =>
    apiClient.get<GuardianRelationship[]>(`${FAMILIES_BASE}/${familyId}/children/${childId}/guardians/`),
};
