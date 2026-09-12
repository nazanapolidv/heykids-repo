// Tipos alineados byte a byte con el backend real de `contacts` (M3,
// mergeado y cerrado 2026-09-11) — ver heykids-backend/modules/contacts/
// api/{serializers,views}.py. Ya no es MOCK.

// Representación mínima de un CHILD antes de existir una relación
// (discovery por alias/QR). No expone avatar, UUID ni ningún otro dato.
export interface ContactPublicProfile {
  alias: string;
}

export interface DiscoveryToken {
  rawToken: string;
  expiresAt: string;
}

export type ContactRequestStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'CANCELLED';

// Respuesta al crear una solicitud (by-alias / by-qr).
export interface ContactRequestCreated {
  id: string;
  targetAlias: string;
  status: ContactRequestStatus;
  createdAt: string;
}

export type ContactRequestDirection = 'SENT' | 'RECEIVED';

// Item de /requests/sent/ y /requests/received/.
export interface ContactRequestHistoryItem {
  id: string;
  otherAlias: string;
  direction: ContactRequestDirection;
  status: ContactRequestStatus;
  createdAt: string;
  updatedAt: string;
  resolvedAt: string | null;
}

export type ContactStatus = 'ACTIVE' | 'REVOKED';

// Item de GET /contacts/. `communicationEnabled` ya viene calculado por el
// backend (false si hay un bloqueo activo de cualquiera de los dos lados) —
// nunca revela de qué lado vino el bloqueo.
export interface Contact {
  id: string;
  alias: string;
  status: ContactStatus;
  communicationEnabled: boolean;
  createdAt: string;
}

export type ContactBlockReason =
  | 'NOT_SPECIFIED'
  | 'UNCOMFORTABLE'
  | 'INAPPROPRIATE_BEHAVIOR'
  | 'DO_NOT_KNOW_PERSON'
  | 'NO_LONGER_WANT_CONTACT'
  | 'OTHER';

// Etiquetas exactas del backend (models.py `ContactBlockReason.TextChoices`).
export const CONTACT_BLOCK_REASON_LABELS: Record<ContactBlockReason, string> = {
  NOT_SPECIFIED: 'Sin especificar',
  UNCOMFORTABLE: 'Me hace sentir incómodo',
  INAPPROPRIATE_BEHAVIOR: 'Comportamiento inapropiado',
  DO_NOT_KNOW_PERSON: 'No conozco a esta persona',
  NO_LONGER_WANT_CONTACT: 'Ya no quiero tener contacto',
  OTHER: 'Otro',
};

export interface ContactBlockCreated {
  id: string;
  relationshipId: string;
  blockedAlias: string;
  reason: ContactBlockReason;
  status: 'ACTIVE' | 'RESOLVED';
  createdAt: string;
}

// Todas las listas de contacts usan paginación fija de DRF (page_size=20).
export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}
