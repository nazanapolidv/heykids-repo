import { describe, expect, it } from 'vitest';
import { checkPasswordPolicy, translateBackendPasswordError } from './passwordPolicy';

describe('checkPasswordPolicy', () => {
  it.each(['Zqxwvtrp7', 'Contraseña1', 'ÑANDU2026x'])('acepta una contraseña que cumple: %s', (pw) => {
    expect(checkPasswordPolicy(pw)).toBeUndefined();
  });

  it('pide mayúscula cuando falta (el caso CP-03)', () => {
    expect(checkPasswordPolicy('zqxwvtrp7k')).toBe('La contraseña necesita una mayúscula.');
  });

  it('como el backend, una mayúscula con tilde o una Ñ no cuenta como mayúscula', () => {
    expect(checkPasswordPolicy('ñandú2026xÉ')).toBe('La contraseña necesita una mayúscula.');
    expect(checkPasswordPolicy('Ñandu2026x')).toBe('La contraseña necesita una mayúscula.');
  });

  it('pide número cuando falta', () => {
    expect(checkPasswordPolicy('Zqxwvtrpk')).toBe('La contraseña necesita un número.');
  });

  it('pide largo cuando es corta, aunque tenga mayúscula y número', () => {
    expect(checkPasswordPolicy('Zq7abc')).toBe('La contraseña necesita al menos 8 caracteres.');
  });

  it('justo 8 caracteres alcanza', () => {
    expect(checkPasswordPolicy('Abcdefg1')).toBeUndefined();
    expect(checkPasswordPolicy('Abcdef1')).toBe('La contraseña necesita al menos 8 caracteres.');
  });

  it('lista todo lo que falta', () => {
    expect(checkPasswordPolicy('abc')).toBe('La contraseña necesita al menos 8 caracteres, una mayúscula y un número.');
    expect(checkPasswordPolicy('')).toBe('La contraseña necesita al menos 8 caracteres, una mayúscula y un número.');
  });
});

describe('translateBackendPasswordError', () => {
  it.each([
    ['This password is too common.', 'Esa contraseña es muy común. Elegí una más difícil de adivinar.'],
    ['This password is entirely numeric.', 'La contraseña no puede tener solo números.'],
    ['This password is too short. It must contain at least 8 characters.', 'La contraseña necesita al menos 8 caracteres.'],
    ['The password is too similar to the email address.', 'La contraseña se parece demasiado a tu correo. Elegí otra.'],
  ])('traduce «%s»', (msg, expected) => {
    expect(translateBackendPasswordError(msg)).toBe(expected);
  });

  it('un mensaje de contraseña desconocido sale genérico, en castellano', () => {
    expect(translateBackendPasswordError('This password must contain a symbol.')).toBe(
      'Elegí otra contraseña: esta no cumple las reglas de seguridad.',
    );
  });

  it('un mensaje que no es de la contraseña no se toca', () => {
    expect(translateBackendPasswordError('Ya existe una cuenta con ese email.')).toBeUndefined();
  });
});
