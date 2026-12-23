import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { LegalPage, type LegalKind } from './LegalPage';

afterEach(cleanup);

function renderAt(kind: LegalKind, path: string) {
  window.scrollTo = vi.fn();
  return render(
    <MemoryRouter initialEntries={[path]}>
      <LegalPage kind={kind} />
    </MemoryRouter>,
  );
}

describe('LegalPage', () => {
  it.each([
    ['terms', '/terminos', 'Términos y Condiciones', 'Términos'],
    ['privacy', '/privacidad', 'Política de Privacidad', 'Privacidad'],
    ['safety', '/seguridad', 'Guía de seguridad para familias', 'Guía de seguridad para familias'],
  ] as const)('%s: muestra su título y marca su pestaña como actual', (kind, path, title, tab) => {
    renderAt(kind, path);
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe(title);
    expect(screen.getByRole('link', { name: tab }).getAttribute('aria-current')).toBe('page');
  });

  it('la guía de seguridad numera sus pasos', () => {
    renderAt('safety', '/seguridad');
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual([
      'Creá su cuenta',
      'Revisá sus contactos',
      'Actuá ante una situación incómoda',
      'Usá la app de Android',
      '¿Tenés dudas?',
    ]);
  });

  it('ofrece volver al inicio y escribir por mail', () => {
    renderAt('privacy', '/privacidad');
    expect(screen.getByRole('link', { name: /Volver al inicio/ }).getAttribute('href')).toBe('/');
    expect(screen.getByRole('link', { name: 'Escribir un mail' }).getAttribute('href')).toMatch(/^mailto:/);
  });
});
