// Lectura del módulo families (heykids-backend/modules/families/) que
// comparten más de una feature: family (gestión) y contacts (bloqueos por
// hijo). Se promovió a shared/ cuando la segunda feature lo necesitó — las
// features no pueden importarse entre sí. Refleja el JSON real, en snake_case.
// (shared/types/user.ts conserva tipos especulativos viejos que usan solo los
// mocks del Dashboard; no confundir con estos.)

export type FamilyStatus = 'ACTIVE' | 'ARCHIVED';

export interface Family {
  id: string;
  name: string;
  status: FamilyStatus;
  created_at: string;
  updated_at: string;
  archived_at: string | null;
}

export interface Child {
  id: string;
  alias: string;
  user_type: 'CHILD';
  birth_date: string;
}

export type GuardianRole = 'PRIMARY' | 'SECONDARY';

export type GuardianRelationshipStatus = 'ACTIVE' | 'REVOKED';

export interface GuardianIdentity {
  id: string;
  alias: string;
}

export interface GuardianRelationship {
  id: string;
  guardian: GuardianIdentity;
  role: GuardianRole;
  status: GuardianRelationshipStatus;
  created_at: string;
}
