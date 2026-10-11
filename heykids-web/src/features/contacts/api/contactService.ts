import { apiClient } from '../../../shared/api/apiClient';
import { cachedRead, clearReadCache } from '../../../shared/api/readCache';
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

// El backend limita las lecturas de contactos (60 por minuto por usuario) y
// Resumen y Contactos piden los mismos listados, así que las lecturas pasan por
// una caché corta (shared/api/readCache). Toda escritura la vacía en finally:
// aunque falle (p. ej. 409 porque el estado ya cambió), la próxima lectura tiene
// que ir al servidor.
async function write<T>(request: () => Promise<T>): Promise<T> {
  try {
    return await request();
  } finally {
    clearReadCache();
  }
}

export const contactService = {
  listPendingApprovals: () =>
    cachedRead('contacts:approvals:pending', () =>
      apiClient.get<PaginatedResponse<ContactApproval>>(`${CONTACTS_BASE}/approvals/pending/`),
    ),

  approveContactRequest: (approvalId: string) =>
    write(() => apiClient.post<ContactApproval>(`${CONTACTS_BASE}/approvals/${approvalId}/approve/`)),

  rejectContactRequest: (approvalId: string) =>
    write(() => apiClient.post<ContactApproval>(`${CONTACTS_BASE}/approvals/${approvalId}/reject/`)),

  // Cualquier tutor activo del hijo puede leer; resolver exige ser PRIMARY.
  listChildBlocks: (childId: string) =>
    cachedRead(`contacts:blocks:${childId}`, () =>
      fetchAllPages<ContactBlock>(`${CONTACTS_BASE}/children/${childId}/blocks/`),
    ),

  resolveBlock: (blockId: string) =>
    write(() => apiClient.post<ContactBlockResolution>(`${CONTACTS_BASE}/blocks/${blockId}/resolve/`)),

  listChildRelationships: (childId: string) =>
    cachedRead(`contacts:relationships:${childId}`, () =>
      fetchAllPages<ContactRelationship>(`${CONTACTS_BASE}/children/${childId}/relationships/`),
    ),

  listChildRequests: (childId: string) =>
    cachedRead(`contacts:requests:${childId}`, () =>
      fetchAllPages<ChildContactRequest>(`${CONTACTS_BASE}/children/${childId}/requests/`),
    ),

  // Revocar exige ser PRIMARY de cualquiera de los dos hijos del par; a quien
  // no está autorizado el backend le responde 404, no 403.
  revokeRelationship: (relationshipId: string) =>
    write(() =>
      apiClient.post<ContactRelationshipRevocation>(`${CONTACTS_BASE}/relationships/${relationshipId}/revoke/`),
    ),
};
