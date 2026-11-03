import { describe, expect, it } from 'vitest';
import { generateAliasFromEmail } from './generateAlias';

// Regla del backend (accounts/validators.py): 3-30 caracteres de [a-z0-9._].
const VALID_ALIAS = /^[a-z0-9._]{3,30}$/;

describe('generateAliasFromEmail', () => {
  it('arma el alias con la parte local del email más un sufijo numérico', () => {
    expect(generateAliasFromEmail('ana@example.com')).toMatch(/^ana\.\d{3}$/);
  });

  it.each([
    'Ana.Pérez+promo@example.com',
    'JUAN_PEREZ@example.com',
    '...@example.com',
    '@example.com',
    'a@example.com',
    'nombre-con-guiones-y-simbolos!!@example.com',
    'unacuentamuylargaquesuperaelmaximopermitido@example.com',
  ])('siempre produce un alias válido para el backend: %s', (email) => {
    for (let i = 0; i < 50; i++) {
      expect(generateAliasFromEmail(email)).toMatch(VALID_ALIAS);
    }
  });

  it('pasa a minúsculas y reemplaza los caracteres no permitidos', () => {
    const alias = generateAliasFromEmail('Ana+Promo@example.com');

    expect(alias).toMatch(/^ana\.promo\.\d{3}$/);
  });

  it('colapsa puntos repetidos y recorta los de los bordes', () => {
    expect(generateAliasFromEmail('..ana...perez..@example.com')).toMatch(/^ana\.perez\.\d{3}$/);
  });

  it('usa "tutor" cuando no queda nada aprovechable', () => {
    expect(generateAliasFromEmail('+++@example.com')).toMatch(/^tutor\.\d{3}$/);
    expect(generateAliasFromEmail('@example.com')).toMatch(/^tutor\.\d{3}$/);
  });

  it('respeta el máximo de 30 caracteres con partes locales largas', () => {
    expect(generateAliasFromEmail(`${'a'.repeat(60)}@example.com`).length).toBeLessThanOrEqual(30);
  });
});
