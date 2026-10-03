// Contrato real del módulo contacts (heykids-backend/modules/contacts/,
// M3 — mergeado a main). Solo se modelan los endpoints IsAdult (tutor): la
// parte IsChild (discovery, enviar solicitud, listar propias) es Mobile-only,
// no aplica a Web (ver project-scope-web).

export type ContactApprovalDecisionValue = 'PENDING' | 'APPROVED' | 'REJECTED';

export type ContactRequestStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'CANCELLED';

export type ContactRequestDirection = 'SENT' | 'RECEIVED';

export interface ContactApproval {
  id: string;
  request_id: string;
  child_alias: string;
  other_alias: string;
  direction: ContactRequestDirection;
  decision: ContactApprovalDecisionValue;
  request_status: ContactRequestStatus;
  created_at: string;
  decided_at: string | null;
}

export type ContactBlockReason =
  | 'NOT_SPECIFIED'
  | 'UNCOMFORTABLE'
  | 'INAPPROPRIATE_BEHAVIOR'
  | 'DO_NOT_KNOW_PERSON'
  | 'NO_LONGER_WANT_CONTACT'
  | 'OTHER';

export type ContactBlockStatus = 'ACTIVE' | 'RESOLVED';

// Bloqueo iniciado por un hijo supervisado (GuardianContactBlockOutputSerializer).
// El backend solo devuelve los bloqueos que el hijo hizo, nunca los que le hizo
// otra familia (para no exponer motivos ajenos).
export interface ContactBlock {
  id: string;
  relationship_id: string;
  blocked_alias: string;
  reason: ContactBlockReason;
  status: ContactBlockStatus;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

// Respuesta mínima de resolver un bloqueo (ContactBlockManagementOutputSerializer).
export interface ContactBlockResolution {
  id: string;
  status: ContactBlockStatus;
  resolved_at: string | null;
}

export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}
