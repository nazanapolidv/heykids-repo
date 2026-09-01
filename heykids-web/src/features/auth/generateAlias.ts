// El backend exige un alias único para toda cuenta (3-30 caracteres,
// [a-z0-9._], ver validators.py de accounts) — pero en Web el tutor nunca
// lo elige: se genera automáticamente a partir del email. Un sufijo
// aleatorio reduce la chance de colisión; AuthContext reintenta una vez
// con un sufijo nuevo si el backend igual rechaza el alias por duplicado.

const DISALLOWED_CHARS = /[^a-z0-9._]/g;
const REPEATED_DOTS = /\.+/g;
const EDGE_DOTS = /^\.+|\.+$/g;

function randomSuffix(): string {
  return String(Math.floor(100 + Math.random() * 900));
}

export function generateAliasFromEmail(email: string): string {
  const localPart = email.split('@')[0]?.toLowerCase() ?? '';

  const sanitized = localPart
    .replace(DISALLOWED_CHARS, '.')
    .replace(REPEATED_DOTS, '.')
    .replace(EDGE_DOTS, '');

  const base = (sanitized || 'tutor').slice(0, 24);

  return `${base}.${randomSuffix()}`.slice(0, 30);
}
