import type { User, UserProfile } from '@/shared/types/user';

// Login infantil: PIN + dispositivo asociado (Manifiesto §15, v1.docx §16).
// Es el único mecanismo de auth que vive en Mobile por ahora — el login de
// tutor (email + contraseña) queda fuera de este alcance (ver memoria
// project-mobile-scope: Mobile = solo Hijo por el momento).

export interface ChildLoginPayload {
  pin: string;
  deviceId: string;
}

export interface ChildSession {
  user: User;
  profile: UserProfile;
  token: string;
}
