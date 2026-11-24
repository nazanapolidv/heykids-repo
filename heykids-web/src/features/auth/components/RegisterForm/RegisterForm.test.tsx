import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../../../shared/api/apiClient';
import { useAuth } from '../../context/AuthContext';
import { RegisterForm } from './RegisterForm';

vi.mock('../../context/AuthContext', () => ({ useAuth: vi.fn() }));

const registerPrimaryTutor = vi.fn();
const HINT = 'Usá al menos 8 caracteres, con una mayúscula y un número.';

function renderForm() {
  vi.mocked(useAuth).mockReturnValue({ registerPrimaryTutor, isLoading: false } as never);
  return render(
    <MemoryRouter initialEntries={['/register']}>
      <Routes>
        <Route path="/register" element={<RegisterForm />} />
        <Route path="/dashboard" element={<p>panel del tutor</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

function fill(password: string, { terms = true } = {}) {
  fireEvent.change(screen.getByLabelText('Correo electrónico'), { target: { value: 'ana@example.com' } });
  fireEvent.change(screen.getByLabelText('Contraseña'), { target: { value: password } });
  if (terms) fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.click(screen.getByRole('button', { name: 'Crear mi cuenta gratis' }));
}

// El error del campo se ve en el lugar de la ayuda, dentro del mismo bloque que el input.
function passwordFieldText() {
  return screen.getByLabelText('Contraseña').closest('div')!.parentElement!.textContent;
}

beforeEach(() => {
  registerPrimaryTutor.mockReset();
});

describe('RegisterForm — política de contraseña (CP-03)', () => {
  it('sin mayúscula: error junto al campo y no se crea la cuenta', () => {
    renderForm();
    fill('zqxwvtrp7k');

    expect(passwordFieldText()).toContain('La contraseña necesita una mayúscula.');
    expect(screen.queryByText(HINT)).toBeNull();
    expect(registerPrimaryTutor).not.toHaveBeenCalled();
  });

  it('corta: error propio junto al campo (no depende de la validación del navegador)', () => {
    renderForm();
    fill('Zq7abc');

    expect(passwordFieldText()).toContain('La contraseña necesita al menos 8 caracteres.');
    expect(registerPrimaryTutor).not.toHaveBeenCalled();
  });

  it('la contraseña se revisa antes que los términos', () => {
    renderForm();
    fill('zqxwvtrp7k', { terms: false });

    expect(passwordFieldText()).toContain('La contraseña necesita una mayúscula.');
    expect(screen.queryByText(/Tenés que aceptar los Términos/)).toBeNull();
  });

  it('al corregir la contraseña el error se va y vuelve la ayuda', () => {
    renderForm();
    fill('zqxwvtrp7k');
    fireEvent.change(screen.getByLabelText('Contraseña'), { target: { value: 'Zqxwvtrp7k' } });

    expect(screen.queryByText('La contraseña necesita una mayúscula.')).toBeNull();
    expect(screen.getByText(HINT)).toBeTruthy();
  });

  it('con una contraseña que cumple, registra y entra al panel', async () => {
    registerPrimaryTutor.mockResolvedValue(undefined);
    renderForm();
    fill('Zqxwvtrp7k');

    await screen.findByText('panel del tutor');
    expect(registerPrimaryTutor).toHaveBeenCalledWith({ email: 'ana@example.com', password: 'Zqxwvtrp7k' });
  });

  it('el rechazo del backend (non_field_errors, en inglés) sale en castellano y junto al campo', async () => {
    registerPrimaryTutor.mockRejectedValue(
      new ApiError(400, 'Bad Request', { non_field_errors: ['This password is too common.'] }),
    );
    renderForm();
    fill('Password123');

    await waitFor(() =>
      expect(passwordFieldText()).toContain('Esa contraseña es muy común. Elegí una más difícil de adivinar.'),
    );
    expect(screen.queryByText('This password is too common.')).toBeNull();
  });

  it('el rechazo del backend actual (en `password`, en castellano) se muestra tal cual junto al campo', async () => {
    registerPrimaryTutor.mockRejectedValue(
      new ApiError(400, 'Bad Request', { password: ['Esta contraseña es demasiado común.'] }),
    );
    renderForm();
    fill('Password123');

    await waitFor(() => expect(passwordFieldText()).toContain('Esta contraseña es demasiado común.'));
    expect(screen.queryByText('Bad Request')).toBeNull();
  });

  it('un non_field_error que no es de la contraseña sigue saliendo debajo del formulario', async () => {
    registerPrimaryTutor.mockRejectedValue(
      new ApiError(400, 'Bad Request', { non_field_errors: ['No se pudo crear la cuenta.'] }),
    );
    renderForm();
    fill('Zqxwvtrp7k');

    await screen.findByText('No se pudo crear la cuenta.');
    expect(passwordFieldText()).toContain(HINT);
  });
});
