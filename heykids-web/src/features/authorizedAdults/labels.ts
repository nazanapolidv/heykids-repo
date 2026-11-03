import type { AdultRelationshipStatus, AdultRequestOperation, AdultRequestStatus } from './types';

export const OPERATION_LABEL: Record<AdultRequestOperation, string> = {
  ADD: 'Autorización',
  REVOKE: 'Revocación',
  REACTIVATE: 'Reactivación',
};

export const REQUEST_STATUS_LABEL: Record<AdultRequestStatus, string> = {
  PENDING: 'Pendiente',
  APPROVED: 'Aprobada',
  REJECTED: 'Rechazada',
  CANCELLED: 'Cancelada',
};

export const RELATIONSHIP_STATUS_LABEL: Record<AdultRelationshipStatus, string> = {
  ACTIVE: 'Activo',
  SUSPENDED: 'Suspendido',
  REVOKED: 'Revocado',
};
