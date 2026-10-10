import { apiClient } from '../../../shared/api/apiClient';
import type {
  ChildContactRequest,
  ContactApproval,
  ContactBlock,
  ContactBlockResolution,
  ContactRelationship,
  ContactRelationshipRevocation,
  PaginatedResponse,
} from '../types';

// Contrato real bajo /v1/contacts/ (módulo contacts, M3 — mergeado a main).
// approvals/pending/ ya viene filtrado por el backend a las aprobaciones
// donde el tutor autenticado es PRIMARY vigente del hijo — no hace falta
// resolverlo del lado del cliente como en features/family.
const CONTACTS_BASE = '/v1/contacts';

// Los listados por hijo vienen paginados de a 20 (page-number). Un hijo con más
// de MAX_PAGES * 20 elementos no es un caso realista; se corta ahí.
const MAX_PAGES = 5;

async function fetchAllPages<T>(path: string): Promise<T[]> {
  const items: T[] = [];
  for (let page = 1; page <= MAX_PAGES; page++) {
    const response = await apiClient.get<PaginatedResponse<T>>(`${path}?page=${page}`);
    items.push(...response.results);
    if (!response.next) break;
  }
  return items;
}

export const contactService = {
  listPendingApprovals: () =>
    apiClient.get<PaginatedResponse<ContactApproval>>(`${CONTACTS_BASE}/approvals/pending/`),

  approveContactRequest: (approvalId: string) =>
    apiClient.post<ContactApproval>(`${CONTACTS_BASE}/approvals/${approvalId}/approve/`),

  rejectContactRequest: (approvalId: string) =>
    apiClient.post<ContactApproval>(`${CONTACTS_BASE}/approvals/${approvalId}/reject/`),

  // Cualquier tutor activo del hijo puede leer; resolver exige ser PRIMARY.
  listChildBlocks: (childId: string) => fetchAllPages<ContactBlock>(`${CONTACTS_BASE}/children/${childId}/blocks/`),

  resolveBlock: (blockId: string) =>
    apiClient.post<ContactBlockResolution>(`${CONTACTS_BASE}/blocks/${blockId}/resolve/`),

  listChildRelationships: (childId: string) =>
    fetchAllPages<ContactRelationship>(`${CONTACTS_BASE}/children/${childId}/relationships/`),

  listChildRequests: (childId: string) =>
    fetchAllPages<ChildContactRequest>(`${CONTACTS_BASE}/children/${childId}/requests/`),

  // Revocar exige ser PRIMARY de cualquiera de los dos hijos del par; a quien
  // no está autorizado el backend le responde 404, no 403.
  revokeRelationship: (relationshipId: string) =>
    apiClient.post<ContactRelationshipRevocation>(`${CONTACTS_BASE}/relationships/${relationshipId}/revoke/`),
};
