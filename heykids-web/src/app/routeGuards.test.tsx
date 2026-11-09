import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useAuth } from '../features/auth/context/AuthContext';
import { GuestRoute } from './GuestRoute';
import { ProtectedRoute } from './ProtectedRoute';

vi.mock('../features/auth/context/AuthContext', () => ({ useAuth: vi.fn() }));

const USER = { id: 'u1', alias: 'ana.123', user_type: 'ADULT' as const };

function auth(state: { session?: typeof USER | null; isRestoring?: boolean; isLoading?: boolean }) {
  vi.mocked(useAuth).mockReturnValue({
    session: state.session ?? null,
    isRestoring: state.isRestoring ?? false,
    isLoading: state.isLoading ?? false,
  } as never);
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route element={<GuestRoute />}>
          <Route path="/login" element={<p>pantalla de login</p>} />
        </Route>
        <Route element={<ProtectedRoute />}>
          <Route path="/dashboard" element={<p>panel del tutor</p>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.mocked(useAuth).mockReset();
});

describe('ProtectedRoute', () => {
  it('con sesión muestra el panel', () => {
    auth({ session: USER });

    renderAt('/dashboard');

    expect(screen.getByText('panel del tutor')).toBeTruthy();
  });

  it('sin sesión manda al login', () => {
    auth({ session: null });

    renderAt('/dashboard');

    expect(screen.getByText('pantalla de login')).toBeTruthy();
    expect(screen.queryByText('panel del tutor')).toBeNull();
  });

  it('mientras se restaura la sesión espera: no manda al login (se perdería la sesión al recargar)', () => {
    auth({ session: null, isRestoring: true });

    // Un login sin GuestRoute: si ProtectedRoute redirigiera, se vería acá.
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <Routes>
          <Route path="/login" element={<p>pantalla de login</p>} />
          <Route element={<ProtectedRoute />}>
            <Route path="/dashboard" element={<p>panel del tutor</p>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    expect(screen.queryByText('pantalla de login')).toBeNull();
    expect(screen.queryByText('panel del tutor')).toBeNull();
    expect(screen.getByRole('status')).toBeTruthy();
  });
});

describe('GuestRoute', () => {
  it('sin sesión muestra el login', () => {
    auth({ session: null });

    renderAt('/login');

    expect(screen.getByText('pantalla de login')).toBeTruthy();
  });

  it('con sesión manda al panel', () => {
    auth({ session: USER });

    renderAt('/login');

    expect(screen.getByText('panel del tutor')).toBeTruthy();
  });

  it('mientras se inicia sesión el formulario sigue montado: si las credenciales son malas, conserva su error y lo escrito', () => {
    auth({ session: null, isLoading: true });

    renderAt('/login');

    expect(screen.getByText('pantalla de login')).toBeTruthy();
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('mientras se restaura la sesión espera: no muestra el login a quien ya tiene sesión', () => {
    auth({ session: null, isRestoring: true });

    renderAt('/login');

    expect(screen.queryByText('pantalla de login')).toBeNull();
    expect(screen.getByRole('status')).toBeTruthy();
  });
});
