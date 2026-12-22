import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../../../shared/api/apiClient';
import { childAccountService } from '../../api/childAccountService';
import { ChangePinForm } from './ChangePinForm';

vi.mock('../../api/childAccountService', () => ({ childAccountService: { changePin: vi.fn() } }));
const changePin = vi.mocked(childAccountService.changePin);

function fill(current: string, next: string, confirm: string) {
  fireEvent.change(screen.getByLabelText('PIN actual'), { target: { value: current } });
  fireEvent.change(screen.getByLabelText('PIN nuevo'), { target: { value: next } });
  fireEvent.change(screen.getByLabelText('Repetí el PIN nuevo'), { target: { value: confirm } });
  fireEvent.click(screen.getByText('Cambiar PIN'));
}

beforeEach(() => {
  changePin.mockReset();
});

describe('ChangePinForm', () => {
  it('cambia el PIN con el actual y el nuevo, avisa que salió bien y limpia los campos', async () => {
    changePin.mockResolvedValue(undefined);
    render(<ChangePinForm />);

    fill('482915', '730164', '730164');

    expect(await screen.findByRole('status')).toBeTruthy();
    expect(changePin).toHaveBeenCalledWith('482915', '730164');
    expect((screen.getByLabelText('PIN nuevo') as HTMLInputElement).value).toBe('');
  });

  it('solo acepta números y corta en 6', () => {
    render(<ChangePinForm />);
    const input = screen.getByLabelText('PIN nuevo') as HTMLInputElement;

    fireEvent.change(input, { target: { value: '12a34-56789' } });

    expect(input.value).toBe('123456');
  });

  it('si los dos PIN nuevos no coinciden no llama al backend', () => {
    render(<ChangePinForm />);

    fill('482915', '730164', '730165');

    expect(screen.getByText('Los dos PIN nuevos no coinciden.')).toBeTruthy();
    expect(changePin).not.toHaveBeenCalled();
  });

  it('si el nuevo es igual al actual no llama al backend', () => {
    render(<ChangePinForm />);

    fill('482915', '482915', '482915');

    expect(screen.getByText('El PIN nuevo tiene que ser distinto del actual.')).toBeTruthy();
    expect(changePin).not.toHaveBeenCalled();
  });

  it('muestra en su campo el error del backend (PIN actual incorrecto, PIN nuevo muy fácil)', async () => {
    changePin.mockRejectedValue(
      new ApiError(400, 'Bad Request', {
        current_pin: ['PIN actual inválido.'],
        new_pin: ['El PIN elegido es demasiado fácil de adivinar.'],
      }),
    );
    render(<ChangePinForm />);

    fill('000001', '730164', '730164');

    expect(await screen.findByText('PIN actual inválido.')).toBeTruthy();
    expect(screen.getByText('El PIN elegido es demasiado fácil de adivinar.')).toBeTruthy();
  });

  it('si quedó bloqueado por intentos fallidos lo explica en palabras simples', async () => {
    changePin.mockRejectedValue(
      new ApiError(400, 'Credencial temporalmente bloqueada.', {
        non_field_errors: ['Credencial temporalmente bloqueada.'],
      }),
    );
    render(<ChangePinForm />);

    fill('000001', '730164', '730164');

    expect(await screen.findByText(/quedó bloqueado por un rato/)).toBeTruthy();
  });
});
