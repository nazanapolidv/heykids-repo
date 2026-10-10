// Contrato real del módulo families (heykids-backend/modules/families/,
// M2 — mergeado a main). Fuente: lectura directa de models.py/serializers.py,
// no de docs/m2-families.md (ese doc es anterior a la implementación y
// puede diferir en detalles menores). Los tipos de lectura que también usa
// otra feature (Family, Child, GuardianRelationship) viven en shared/families.

import type { GuardianIdentity } from '../../shared/families/types';

export interface CreateFamilyPayload {
  name: string;
}

export interface CreateChildPayload {
  alias: string;
  birth_date: string;
  pin: string;
}

export type GuardianInvitationStatus = 'PENDING' | 'ACCEPTED' | 'REJECTED' | 'CANCELLED' | 'EXPIRED';

export interface GuardianInvitation {
  id: string;
  family: { id: string; name: string };
  child: { id: string; alias: string };
  invited_by: GuardianIdentity;
  invitee: GuardianIdentity;
  status: GuardianInvitationStatus;
  created_at: string;
  expires_at: string;
  resolved_at: string | null;
}

export interface InviteGuardianPayload {
  invitee_email: string;
}
