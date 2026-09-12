import { apiClient } from '../../../shared/api/apiClient';
import type { ContactApproval, PaginatedResponse } from '../types';

// Contrato real bajo /v1/contacts/ (módulo contacts, M3 — mergeado a main).
// approvals/pending/ ya viene filtrado por el backend a las aprobaciones
// donde el tutor autenticado es PRIMARY vigente del hijo — no hace falta
// resolverlo del lado del cliente como en features/family.
const CONTACTS_BASE = '/v1/contacts';

export const contactService = {
  listPendingApprovals: () =>
    apiClient.get<PaginatedResponse<ContactApproval>>(`${CONTACTS_BASE}/approvals/pending/`),

  approveContactRequest: (approvalId: string) =>
    apiClient.post<ContactApproval>(`${CONTACTS_BASE}/approvals/${approvalId}/approve/`),

  rejectContactRequest: (approvalId: string) =>
    apiClient.post<ContactApproval>(`${CONTACTS_BASE}/approvals/${approvalId}/reject/`),
};
