// El perfil público de un menor es deliberadamente limitado (v1.docx §10):
// solo avatar, nombre visible y alias. Es lo que se muestra al buscar por
// alias o al escanear el QR de otro perfil — nunca autoriza contacto por sí
// solo, siempre requiere el flujo de solicitud/aprobación (ver `contacts`).

export interface ChildPublicProfile {
  publicId: string;
  displayName: string;
  alias: string;
  avatarUrl?: string;
}
