import { apiClient } from '../../../shared/api/apiClient';
import type { ContactApproval, ContactBlock, ContactBlockResolution, PaginatedResponse } from '../types';

// Contrato real bajo /v1/contacts/ (módulo contacts, M3 — mergeado a main).
// approvals/pending/ ya viene filtrado por el backend a las aprobaciones
// donde el tutor autenticado es PRIMARY vigente del hijo — no hace falta
// resolverlo del lado del cliente como en features/family.
const CONTACTS_BASE = '/v1/contacts';

// Los bloqueos vienen paginados de a 20 (page-number). Un hijo con más de
// MAX_BLOCK_PAGES * 20 bloqueos no es un caso realista; se corta ahí.
const MAX_BLOCK_PAGES = 5;

export const contactService = {
  listPendingApprovals: () =>
    apiClient.get<PaginatedResponse<ContactApproval>>(`${CONTACTS_BASE}/approvals/pending/`),

  approveContactRequest: (approvalId: string) =>
    apiClient.post<ContactApproval>(`${CONTACTS_BASE}/approvals/${approvalId}/approve/`),

  rejectContactRequest: (approvalId: string) =>
    apiClient.post<ContactApproval>(`${CONTACTS_BASE}/approvals/${approvalId}/reject/`),

  // Cualquier tutor activo del hijo puede leer; resolver exige ser PRIMARY.
  listChildBlocks: async (childId: string): Promise<ContactBlock[]> => {
    const blocks: ContactBlock[] = [];
    for (let page = 1; page <= MAX_BLOCK_PAGES; page++) {
      const response = await apiClient.get<PaginatedResponse<ContactBlock>>(
        `${CONTACTS_BASE}/children/${childId}/blocks/?page=${page}`,
      );
      blocks.push(...response.results);
      if (!response.next) break;
    }
    return blocks;
  },

  resolveBlock: (blockId: string) =>
    apiClient.post<ContactBlockResolution>(`${CONTACTS_BASE}/blocks/${blockId}/resolve/`),
};
