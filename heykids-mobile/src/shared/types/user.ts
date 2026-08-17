// Tipos alineados con el Modelo de Datos: Accounts & Families (v1.0).
// La identidad (User) y el rol funcional (GuardianRelationship, etc.) son
// conceptos separados — ver Manifiesto / v1.docx. Espejo de
// heykids-web/src/shared/types/user.ts, recortado a lo que Mobile usa hoy
// (alcance actual: solo Hijo — ver memoria project-mobile-scope).

export type AccountType = 'ADULT' | 'CHILD';

export type UserStatus = 'ACTIVE' | 'SUSPENDED' | 'DISABLED';

export interface User {
  id: string; // UUID interno
  publicId: string; // referencia externa (QR, perfil público)
  accountType: AccountType;
  status: UserStatus;
  createdAt: string;
  lastLogin?: string;
}

export interface UserProfile {
  userId: string;
  displayName: string;
  alias?: string; // ej: @tomi82 — único para perfiles infantiles
  avatarUrl?: string;
}
