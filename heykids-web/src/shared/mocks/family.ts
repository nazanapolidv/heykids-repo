import type { User, UserProfile, GuardianRelationship } from '../types/user';

// Datos de ejemplo para poder construir y probar visualmente el Dashboard
// mientras heykids-backend todavía no expone endpoints de dominio (ver
// memoria project-backend-state: hoy solo existen /admin/ y /health/).
// Reemplazar por datos reales de familyService en cuanto /families/* exista.

export const MOCK_TUTOR_ID = 'tutor-1';

export const MOCK_TUTOR_USER: User = {
  id: MOCK_TUTOR_ID,
  publicId: 'pub-tutor-1',
  accountType: 'ADULT',
  status: 'ACTIVE',
  email: 'demo@heykids.app',
  createdAt: '2026-06-01T12:00:00Z',
  lastLogin: '2026-08-30T09:00:00Z',
};

export const MOCK_TUTOR_PROFILE: UserProfile = {
  userId: MOCK_TUTOR_ID,
  displayName: 'Tutor Demo',
};

export const MOCK_CHILDREN_USERS: User[] = [
  {
    id: 'child-1',
    publicId: 'pub-child-1',
    accountType: 'CHILD',
    status: 'ACTIVE',
    createdAt: '2026-06-01T12:00:00Z',
    lastLogin: '2026-08-29T18:32:00Z',
  },
  {
    id: 'child-2',
    publicId: 'pub-child-2',
    accountType: 'CHILD',
    status: 'ACTIVE',
    createdAt: '2026-06-15T09:00:00Z',
    lastLogin: '2026-08-30T09:10:00Z',
  },
];

export const MOCK_CHILDREN_PROFILES: UserProfile[] = [
  { userId: 'child-1', displayName: 'Tomás', alias: '@tomi82' },
  { userId: 'child-2', displayName: 'Sofía', alias: '@sofi24' },
];

export const MOCK_GUARDIAN_RELATIONSHIPS: GuardianRelationship[] = [
  {
    id: 'rel-1',
    guardianId: MOCK_TUTOR_ID,
    childId: 'child-1',
    role: 'PRIMARY',
    status: 'ACTIVE',
    createdAt: '2026-06-01T12:00:00Z',
  },
  {
    id: 'rel-2',
    guardianId: MOCK_TUTOR_ID,
    childId: 'child-2',
    role: 'PRIMARY',
    status: 'ACTIVE',
    createdAt: '2026-06-15T09:00:00Z',
  },
];

export function getChildDisplayName(childId: string): string {
  return MOCK_CHILDREN_PROFILES.find((profile) => profile.userId === childId)?.displayName ?? 'Hijo/a';
}
