// Tipos alineados con el Modelo de Datos: Accounts & Families (v1.0)
// La identidad (User) y el rol funcional (GuardianRelationship) son conceptos
// separados — un mismo adulto puede ser tutor de un hijo y adulto autorizado
// de otro. No modelamos un `role` fijo en el usuario.

export type AccountType = 'ADULT' | 'CHILD';

export type UserStatus = 'ACTIVE' | 'SUSPENDED' | 'DISABLED';

export interface User {
  id: string; // UUID interno
  publicId: string; // referencia externa (QR, perfil público)
  accountType: AccountType;
  status: UserStatus;
  email?: string; // solo ADULT
  phone?: string;
  createdAt: string;
  lastLogin?: string;
}

export interface UserProfile {
  userId: string;
  displayName: string;
  alias?: string; // ej: @tomi82 — único para perfiles infantiles
  avatarUrl?: string;
}

export type GuardianRole = 'PRIMARY' | 'SECONDARY';

export type RelationshipStatus = 'ACTIVE' | 'REVOKED';

export interface GuardianRelationship {
  id: string;
  guardianId: string;
  childId: string;
  role: GuardianRole;
  status: RelationshipStatus;
  createdAt: string;
}

// Sesión autenticada actual, resuelta por el AuthContext
export interface Session {
  user: User;
  profile: UserProfile;
  // Relaciones de tutela donde el usuario actual es guardian (solo ADULT)
  guardianOf: GuardianRelationship[];
}
