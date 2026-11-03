import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { AuthorizeAdultForm } from './AuthorizeAdultForm';

const CODE = '276033a6-9b0f-4985-97bd-1b793212115a';
const OWN = '326a0553-7a0c-4e2f-869c-eaf35f9df405';

function setup(overrides: { isBusy?: boolean; onSubmit?: (code: string) => Promise<boolean> } = {}) {
  const onSubmit = overrides.onSubmit ?? vi.fn().mockResolvedValue(true);
  render(<AuthorizeAdultForm childAlias="tomi" ownCode={OWN} isBusy={overrides.isBusy ?? false} onSubmit={onSubmit} />);
  const input = screen.getByPlaceholderText('Código del adulto') as HTMLInputElement;
  const submit = screen.getByRole('button', { name: /Enviar solicitud|Enviando/ }) as HTMLButtonElement;
  const type = (value: string) => fireEvent.change(input, { target: { value } });
  return { onSubmit, input, submit, type };
}

describe('AuthorizeAdultForm', () => {
  it('nombra al hijo y arranca con el botón deshabilitado', () => {
    const { submit } = setup();

    expect(screen.getByText('Autorizar a un adulto para chatear con @tomi')).toBeTruthy();
    expect(submit.disabled).toBe(true);
  });

  it('un campo con solo espacios sigue deshabilitado', () => {
    const { submit, type } = setup();

    type('    ');

    expect(submit.disabled).toBe(true);
  });

  it('con texto se habilita y manda el código sin espacios alrededor', async () => {
    const { submit, type, onSubmit } = setup();

    type(`  ${CODE}  `);
    expect(submit.disabled).toBe(false);
    fireEvent.click(submit);

    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith(CODE));
  });

  it.each(['hola', '1234', CODE.slice(0, -1), `${CODE}x`])('un código mal formado (%j) no llega al servidor', (bad) => {
    const { submit, type, onSubmit } = setup();

    type(bad);
    fireEvent.click(submit);

    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole('alert').textContent).toContain('Pegá el código completo');
  });

  it('el error de formato marca el campo como inválido y lo enlaza al mensaje', () => {
    const { input, submit, type } = setup();

    type('hola');
    fireEvent.click(submit);

    expect(input.getAttribute('aria-invalid')).toBe('true');
    expect(input.getAttribute('aria-describedby')).toBe(screen.getByRole('alert').id);
  });

  it('no deja autorizarse a sí mismo, sin importar mayúsculas', () => {
    const { submit, type, onSubmit } = setup();

    type(OWN.toUpperCase());
    fireEvent.click(submit);

    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole('alert').textContent).toContain('tu propio código');
  });

  it('si se había mostrado un error y después manda un código válido, el error se va', async () => {
    const { submit, type, input } = setup();

    type('hola');
    fireEvent.click(submit);
    expect(screen.queryByRole('alert')).toBeTruthy();
    type(CODE);
    fireEvent.click(submit);

    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
    expect(input.getAttribute('aria-invalid')).toBe('false');
  });

  it('limpia el campo solo si la solicitud se envió', async () => {
    const accepted = setup({ onSubmit: vi.fn().mockResolvedValue(true) });
    accepted.type(CODE);
    fireEvent.click(accepted.submit);
    await waitFor(() => expect(accepted.input.value).toBe(''));
  });

  it('si el envío falla conserva el código para poder reintentar', async () => {
    const { input, submit, type, onSubmit } = setup({ onSubmit: vi.fn().mockResolvedValue(false) });

    type(CODE);
    fireEvent.click(submit);

    await waitFor(() => expect(onSubmit).toHaveBeenCalled());
    expect(input.value).toBe(CODE);
  });

  it('mientras está ocupado muestra "Enviando…" y no se puede enviar', () => {
    const { submit, type } = setup({ isBusy: true });

    type(CODE);

    expect(submit.disabled).toBe(true);
    expect(submit.textContent).toContain('Enviando…');
  });
});
