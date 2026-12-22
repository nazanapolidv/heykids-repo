import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useAuth } from '../features/auth/context/AuthContext';
import { GuestRoute } from './GuestRoute';
import { ProtectedRoute } from './ProtectedRoute';

vi.mock('../features/auth/context/AuthContext', () => ({ useAuth: vi.fn() }));

const USER = { id: 'u1', alias: 'ana.123', user_type: 'ADULT' as const };
const CHILD = { id: 'c1', alias: 'tomi82', user_type: 'CHILD' as const };

function auth(state: { session?: typeof USER | typeof CHILD | null; isRestoring?: boolean; isLoading?: boolean }) {
  vi.mocked(useAuth).mockReturnValue({
    session: state.session ?? null,
    isRestoring: state.isRestoring ?? false,
    isLoading: state.isLoading ?? false,
  } as never);
}

// Muestra también el query, para ver a qué pestaña del login se mandó.
function LoginProbe() {
  const { search } = useLocation();
  return <p>pantalla de login{search}</p>;
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route element={<GuestRoute />}>
          <Route path="/login" element={<LoginProbe />} />
        </Route>
        <Route element={<ProtectedRoute accountType="ADULT" />}>
          <Route path="/dashboard" element={<p>panel del tutor</p>} />
        </Route>
        <Route element={<ProtectedRoute accountType="CHILD" />}>
          <Route path="/chico" element={<p>chats del chico</p>} />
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
          <Route element={<ProtectedRoute accountType="ADULT" />}>
            <Route path="/dashboard" element={<p>panel del tutor</p>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    expect(screen.queryByText('pantalla de login')).toBeNull();
    expect(screen.queryByText('panel del tutor')).toBeNull();
    expect(screen.getByRole('status')).toBeTruthy();
  });

  it('un chico que entra al panel del tutor va a sus chats (no ve pantallas que le darían 403)', () => {
    auth({ session: CHILD });

    renderAt('/dashboard');

    expect(screen.getByText('chats del chico')).toBeTruthy();
    expect(screen.queryByText('panel del tutor')).toBeNull();
  });

  it('un tutor que entra a los chats del chico va a su panel', () => {
    auth({ session: USER });

    renderAt('/chico');

    expect(screen.getByText('panel del tutor')).toBeTruthy();
    expect(screen.queryByText('chats del chico')).toBeNull();
  });

  it('sin sesión, el área del chico manda al login con la pestaña de chico elegida', () => {
    auth({ session: null });

    renderAt('/chico');

    expect(screen.getByText('pantalla de login?cuenta=chico')).toBeTruthy();
  });
});

describe('GuestRoute', () => {
  it('sin sesión muestra el login', () => {
    auth({ session: null });

    renderAt('/login');

    expect(screen.getByText('pantalla de login')).toBeTruthy();
  });

  it('con sesión de tutor manda al panel', () => {
    auth({ session: USER });

    renderAt('/login');

    expect(screen.getByText('panel del tutor')).toBeTruthy();
  });

  it('con sesión de chico manda a sus chats', () => {
    auth({ session: CHILD });

    renderAt('/login');

    expect(screen.getByText('chats del chico')).toBeTruthy();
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
