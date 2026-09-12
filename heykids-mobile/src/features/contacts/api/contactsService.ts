import { apiClient } from '@/shared/api/apiClient';
import type {
  Contact,
  ContactBlockCreated,
  ContactBlockReason,
  ContactPublicProfile,
  ContactRequestCreated,
  ContactRequestHistoryItem,
  DiscoveryToken,
  PaginatedResponse,
} from '../types';

// Base real: /api/v1/contacts/ (ya incluida en API_BASE_URL + /v1 acá abajo).
// Todos estos endpoints son IsChild — los de aprobación/revocación/
// desbloqueo son IsAdult y no viven en Mobile todavía.

// --- Wire DTOs (snake_case exacto del backend) -----------------------------

interface DiscoveryTokenDTO {
  raw_token: string;
  expires_at: string;
}

interface ContactRequestCreatedDTO {
  id: string;
  target_alias: string;
  status: ContactRequestCreated['status'];
  created_at: string;
}

interface ContactRequestHistoryItemDTO {
  id: string;
  other_alias: string;
  direction: ContactRequestHistoryItem['direction'];
  status: ContactRequestHistoryItem['status'];
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

interface ContactDTO {
  id: string;
  alias: string;
  status: Contact['status'];
  communication_enabled: boolean;
  created_at: string;
}

interface ContactBlockCreatedDTO {
  id: string;
  relationship_id: string;
  blocked_alias: string;
  reason: ContactBlockReason;
  status: ContactBlockCreated['status'];
  created_at: string;
}

function mapRequestCreated(dto: ContactRequestCreatedDTO): ContactRequestCreated {
  return { id: dto.id, targetAlias: dto.target_alias, status: dto.status, createdAt: dto.created_at };
}

function mapRequestHistoryItem(dto: ContactRequestHistoryItemDTO): ContactRequestHistoryItem {
  return {
    id: dto.id,
    otherAlias: dto.other_alias,
    direction: dto.direction,
    status: dto.status,
    createdAt: dto.created_at,
    updatedAt: dto.updated_at,
    resolvedAt: dto.resolved_at,
  };
}

function mapContact(dto: ContactDTO): Contact {
  return {
    id: dto.id,
    alias: dto.alias,
    status: dto.status,
    communicationEnabled: dto.communication_enabled,
    createdAt: dto.created_at,
  };
}

function mapPaginated<Dto, T>(dto: PaginatedResponse<Dto>, mapItem: (item: Dto) => T): PaginatedResponse<T> {
  return { count: dto.count, next: dto.next, previous: dto.previous, results: dto.results.map(mapItem) };
}

export const contactsService = {
  discoverByAlias: (alias: string) =>
    apiClient.post<ContactPublicProfile>('/v1/contacts/discovery/alias/', { alias }),

  generateQr: () =>
    apiClient
      .post<DiscoveryTokenDTO>('/v1/contacts/discovery/qr/', {})
      .then((dto): DiscoveryToken => ({ rawToken: dto.raw_token, expiresAt: dto.expires_at })),

  resolveQr: (rawToken: string) =>
    apiClient.post<ContactPublicProfile>('/v1/contacts/discovery/qr/resolve/', { raw_token: rawToken }),

  requestByAlias: (alias: string) =>
    apiClient
      .post<ContactRequestCreatedDTO>('/v1/contacts/requests/by-alias/', { alias })
      .then(mapRequestCreated),

  requestByQr: (rawToken: string) =>
    apiClient
      .post<ContactRequestCreatedDTO>('/v1/contacts/requests/by-qr/', { raw_token: rawToken })
      .then(mapRequestCreated),

  listSentRequests: (page = 1) =>
    apiClient
      .get<PaginatedResponse<ContactRequestHistoryItemDTO>>(`/v1/contacts/requests/sent/?page=${page}`)
      .then((dto) => mapPaginated(dto, mapRequestHistoryItem)),

  listReceivedRequests: (page = 1) =>
    apiClient
      .get<PaginatedResponse<ContactRequestHistoryItemDTO>>(`/v1/contacts/requests/received/?page=${page}`)
      .then((dto) => mapPaginated(dto, mapRequestHistoryItem)),

  cancelRequest: (requestId: string) =>
    apiClient.post<void>(`/v1/contacts/requests/${requestId}/cancel/`, {}),

  listContacts: (page = 1) =>
    apiClient
      .get<PaginatedResponse<ContactDTO>>(`/v1/contacts/?page=${page}`)
      .then((dto) => mapPaginated(dto, mapContact)),

  blockContact: (relationshipId: string, reason: ContactBlockReason) =>
    apiClient
      .post<ContactBlockCreatedDTO>(`/v1/contacts/relationships/${relationshipId}/block/`, { reason })
      .then(
        (dto): ContactBlockCreated => ({
          id: dto.id,
          relationshipId: dto.relationship_id,
          blockedAlias: dto.blocked_alias,
          reason: dto.reason,
          status: dto.status,
          createdAt: dto.created_at,
        }),
      ),
};
