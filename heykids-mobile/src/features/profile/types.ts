// MOCK / PROPUESTA — la búsqueda/descubrimiento de perfil público todavía no
// existe en el backend (M1 solo cubrió login de `accounts`). Basado en
// v1.docx §10: perfil deliberadamente limitado (avatar, nombre visible,
// alias). Nunca autoriza contacto por sí solo — siempre requiere el flujo de
// solicitud/aprobación (ver `contacts`, también MOCK todavía).

export interface ChildPublicProfile {
  publicId: string;
  displayName: string;
  alias: string;
  avatarUrl?: string;
}
