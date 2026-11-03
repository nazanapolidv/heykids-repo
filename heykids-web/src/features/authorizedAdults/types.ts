// Contrato real de /v1/contacts/adult/ (M4.5, adultos autorizados). Refleja el
// JSON del backend, en snake_case. Detrás de M45_ADULT_ADMIN_API_ENABLED.

export type AdultRequestOperation = 'ADD' | 'REVOKE' | 'REACTIVATE';
export type AdultRequestStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'CANCELLED';
// NOT_REQUIRED: las revocaciones y reactivaciones no le piden nada al adulto.
export type AdultInvitationDecision = 'NOT_REQUIRED' | 'PENDING' | 'ACCEPTED' | 'REJECTED';
export type AdultRelationshipStatus = 'ACTIVE' | 'SUSPENDED' | 'REVOKED';

export type GuardianDecision = 'APPROVED' | 'REJECTED';
export type InvitationAnswer = 'ACCEPTED' | 'REJECTED';
export type InterventionAction = 'suspend' | 'revoke' | 'reactivate';

export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

// Lo que ve un tutor del hijo: una solicitud de alta, revocación o reactivación.
export interface AdultRequest {
  id: string;
  family_id: string;
  child_id: string;
  adult_id: string;
  adult_alias: string;
  relationship_id: string | null;
  operation: AdultRequestOperation;
  status: AdultRequestStatus;
  adult_decision: AdultInvitationDecision;
  created_at: string;
  resolved_at: string | null;
}

export interface AdultRelationship {
  id: string;
  child_id: string;
  adult_id: string;
  adult_alias: string;
  source_request_id: string;
  status: AdultRelationshipStatus;
  created_at: string;
  revoked_at: string | null;
}

// Lo que ve el adulto invitado: solo su propia invitación, sin datos de los tutores.
export interface AdultInvitation {
  id: string;
  child_id: string;
  child_alias: string;
  status: AdultRequestStatus;
  adult_decision: AdultInvitationDecision;
  created_at: string;
}

// Respuesta de las operaciones que crean o deciden una solicitud.
export interface OperationResult {
  id: string;
  status: AdultRequestStatus;
  operation: AdultRequestOperation;
  replayed: boolean;
}

// Respuesta de suspender: un episodio de suspensión, no una solicitud.
export interface SuspensionResult {
  id: string;
  relationship_id: string;
  status: 'SUSPENDED';
  replayed: boolean;
}
