import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Nav, type NavSessionStatus } from './Nav';

function renderNav(sessionStatus: NavSessionStatus, onLogout = vi.fn()) {
  render(
    <MemoryRouter>
      <Nav sessionStatus={sessionStatus} onLogout={onLogout} />
    </MemoryRouter>,
  );
  return onLogout;
}

afterEach(cleanup);

describe('Nav de la landing', () => {
  it('sin sesión ofrece ingresar y registrarse', () => {
    renderNav('guest');

    expect(screen.getByRole('link', { name: 'Ingresar' }).getAttribute('href')).toBe('/login');
    expect(screen.getByRole('link', { name: 'Registrarse' }).getAttribute('href')).toBe('/register');
    expect(screen.queryByRole('link', { name: 'Ir al panel' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Cerrar sesión' })).toBeNull();
  });

  it('con sesión ofrece ir al panel y cerrar sesión, no ingresar ni registrarse', () => {
    const onLogout = renderNav('authenticated');

    expect(screen.getByRole('link', { name: 'Ir al panel' }).getAttribute('href')).toBe('/dashboard');
    expect(screen.queryByRole('link', { name: 'Ingresar' })).toBeNull();
    expect(screen.queryByRole('link', { name: 'Registrarse' })).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'Cerrar sesión' }));
    expect(onLogout).toHaveBeenCalledTimes(1);
  });

  it('mientras se recupera la sesión no muestra ningún botón de cuenta', () => {
    renderNav('restoring');

    expect(screen.queryByRole('link', { name: 'Ingresar' })).toBeNull();
    expect(screen.queryByRole('link', { name: 'Registrarse' })).toBeNull();
    expect(screen.queryByRole('link', { name: 'Ir al panel' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Cerrar sesión' })).toBeNull();
  });
});
