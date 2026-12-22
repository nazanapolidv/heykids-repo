// El PIN de un chico es de exactamente 6 dígitos (backend: validate_child_pin).
// Lo usan el login del chico y el cambio de PIN de su perfil.
export const CHILD_PIN_LENGTH = 6;

// Deja solo dígitos y corta en el largo del PIN, para el onChange de los campos.
export function sanitizePinInput(value: string): string {
  return value.replace(/\D/g, '').slice(0, CHILD_PIN_LENGTH);
}
