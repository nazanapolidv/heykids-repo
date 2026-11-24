// Política de contraseña del registro de tutor: la misma que promete el
// formulario («al menos 8 caracteres, con una mayúscula y un número») y que
// exige el backend (accounts/password_validators.py). Se controla acá antes de
// enviar para mostrar el error al toque; el backend además rechaza las comunes,
// las de solo números y las parecidas al correo.

export const PASSWORD_MIN_LENGTH = 8;

// Devuelve qué le falta a la contraseña, o undefined si cumple.
export function checkPasswordPolicy(password: string): string | undefined {
  const missing: string[] = [];
  if (password.length < PASSWORD_MIN_LENGTH) missing.push(`al menos ${PASSWORD_MIN_LENGTH} caracteres`);
  // Como el backend: mayúscula y dígito ASCII (una «Ñ» o una «É» no cuentan).
  if (!/[A-Z]/.test(password)) missing.push('una mayúscula');
  if (!/[0-9]/.test(password)) missing.push('un número');
  if (missing.length === 0) return undefined;

  const list = missing.length === 1 ? missing[0] : `${missing.slice(0, -1).join(', ')} y ${missing[missing.length - 1]}`;
  return `La contraseña necesita ${list}.`;
}

// Mensajes en inglés de los validadores de Django, de un backend anterior a
// c652f54 (con LANGUAGE_CODE en-us y los errores en `non_field_errors`),
// pasados a castellano. El backend actual ya los manda en castellano.
const BACKEND_PASSWORD_MESSAGES: Array<[RegExp, string]> = [
  [/too common/i, 'Esa contraseña es muy común. Elegí una más difícil de adivinar.'],
  [/entirely numeric/i, 'La contraseña no puede tener solo números.'],
  [/too short/i, `La contraseña necesita al menos ${PASSWORD_MIN_LENGTH} caracteres.`],
  [/too similar/i, 'La contraseña se parece demasiado a tu correo. Elegí otra.'],
];

// Si el mensaje del backend es sobre la contraseña, lo devuelve en castellano;
// si no, undefined (no es un error de este campo).
export function translateBackendPasswordError(message: string): string | undefined {
  for (const [pattern, translated] of BACKEND_PASSWORD_MESSAGES) {
    if (pattern.test(message)) return translated;
  }
  if (/password/i.test(message)) return 'Elegí otra contraseña: esta no cumple las reglas de seguridad.';
  return undefined;
}
