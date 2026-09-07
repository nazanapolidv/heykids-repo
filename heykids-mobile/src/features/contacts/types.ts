// MOCK / PROPUESTA — el módulo `contacts` todavía no existe en el backend
// (M1 solo cubrió `accounts`). Estos tipos son una propuesta de UI basada en
// v1.docx (Informe Final de Modelo de Datos y Entidades), NO un contrato
// confirmado — se van a ajustar cuando el backend defina `contacts` en un
// milestone futuro. Toda solicitud niño↔niño requiere aprobación de ambos
// tutores principales antes de habilitar la relación (eso sí es una regla
// funcional del Manifiesto, independiente de la forma final del contrato).

export type ContactRequestStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'CANCELLED';

export interface ContactRequest {
  id: string;
  requesterId: string;
  targetId: string;
  status: ContactRequestStatus;
  createdAt: string;
  resolvedAt?: string;
}

export type ContactRelationshipStatus = 'ACTIVE' | 'REVOKED';

export interface ContactRelationship {
  id: string;
  childAId: string;
  childBId: string;
  status: ContactRelationshipStatus;
  createdAt: string;
}

export type ContactBlockStatus = 'ACTIVE' | 'RESOLVED';

export interface ContactBlock {
  id: string;
  contactRelationshipId: string;
  blockedByChildId: string;
  reason?: string;
  status: ContactBlockStatus;
  blockedAt: string;
}
