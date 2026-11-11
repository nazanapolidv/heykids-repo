import { apiClient } from '@/shared/api/apiClient';

import type { Child, Family } from './types';

// Contrato real (M2, M8 §2): los dos responden un array directo, sin paginar,
// y el backend ya filtra a las tutelas ACTIVAS del adulto autenticado.
const FAMILIES_BASE = '/v1/families';

interface FamilyDTO {
  id: string;
  name: string;
}

interface ChildDTO {
  id: string;
  alias: string;
}

export const familiesDirectory = {
  listFamilies: async (): Promise<Family[]> => {
    const data = await apiClient.get<FamilyDTO[]>(`${FAMILIES_BASE}/`);
    return data.map(({ id, name }) => ({ id, name }));
  },

  listChildren: async (familyId: string): Promise<Child[]> => {
    const data = await apiClient.get<ChildDTO[]>(`${FAMILIES_BASE}/${familyId}/children/`);
    return data.map(({ id, alias }) => ({ id, alias }));
  },

  // Hijos del tutor de todas sus familias. Un hijo no se repite aunque
  // aparezca en más de una lista.
  listAllChildren: async (): Promise<Child[]> => {
    const families = await familiesDirectory.listFamilies();
    const byFamily = await Promise.all(families.map((family) => familiesDirectory.listChildren(family.id)));
    const byId = new Map<string, Child>();
    for (const child of byFamily.flat()) byId.set(child.id, child);
    return Array.from(byId.values());
  },
};
