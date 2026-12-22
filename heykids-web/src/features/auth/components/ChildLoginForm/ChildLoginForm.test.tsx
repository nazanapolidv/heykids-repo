import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../../../shared/api/apiClient';
import { useAuth } from '../../context/AuthContext';
import { ChildLoginForm } from './ChildLoginForm';

vi.mock('../../context/AuthContext', () => ({ useAuth: vi.fn() }));
const loginChild = vi.fn();

function renderForm() {
  render(
    <MemoryRouter initialEntries={['/login']}>
      <Routes>
        <Route path="/login" element={<ChildLoginForm />} />
        <Route path="/chico" element={<p>chats del chico</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

function fill(alias: string, pin: string) {
  fireEvent.change(screen.getByLabelText('Tu alias'), { target: { value: alias } });
  fireEvent.change(screen.getByLabelText('Tu PIN'), { target: { value: pin } });
}

beforeEach(() => {
  loginChild.mockReset();
  vi.mocked(useAuth).mockReturnValue({ loginChild, isLoading: false } as never);
});

describe('ChildLoginForm', () => {
  it('avisa que la Web infantil es para la defensa y que Android es la experiencia principal', () => {
    renderForm();
    expect(screen.getByRole('note').textContent).toContain('defensa');
    expect(screen.getByRole('note').textContent).toContain('app de Android');
  });

  it('entra con el alias limpio (sin "@", en minúsculas) y el PIN, y va a sus chats', async () => {
    loginChild.mockResolvedValue(undefined);
    renderForm();

    fill('  @Tomi82 ', '482915');
    fireEvent.click(screen.getByText('Entrar'));

    expect(await screen.findByText('chats del chico')).toBeTruthy();
    expect(loginChild).toHaveBeenCalledWith('tomi82', '482915');
  });

  it('el PIN solo acepta 6 números y sin los 6 no deja entrar', () => {
    renderForm();

    fill('tomi82', '48a29');

    expect((screen.getByLabelText('Tu PIN') as HTMLInputElement).value).toBe('4829');
    expect((screen.getByText('Entrar') as HTMLButtonElement).disabled).toBe(true);
  });

  it('con credenciales inválidas muestra el mensaje del backend y se queda en el login', async () => {
    loginChild.mockRejectedValue(new ApiError(400, 'Credenciales inválidas.'));
    renderForm();

    fill('tomi82', '000001');
    fireEvent.click(screen.getByText('Entrar'));

    expect(await screen.findByText('Credenciales inválidas.')).toBeTruthy();
    expect(screen.queryByText('chats del chico')).toBeNull();
  });
});
