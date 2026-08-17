// Tipos alineados con el módulo `contacts` (v1.docx: Informe Final de
// Modelo de Datos y Entidades). Toda solicitud niño↔niño requiere
// aprobación de ambos tutores principales antes de habilitar la relación.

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
