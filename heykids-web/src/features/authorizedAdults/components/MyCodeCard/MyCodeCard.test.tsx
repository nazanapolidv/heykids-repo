import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { MyCodeCard } from './MyCodeCard';

const CODE = '326a0553-7a0c-4e2f-869c-eaf35f9df405';

function stubClipboard(writeText: (text: string) => Promise<void>) {
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
}

afterEach(() => {
  Reflect.deleteProperty(navigator, 'clipboard');
});

describe('MyCodeCard', () => {
  it('muestra el alias y el código, y para qué sirve', () => {
    render(<MyCodeCard alias="tutora" code={CODE} />);

    expect(screen.getByText('@tutora')).toBeTruthy();
    expect(screen.getByText(CODE)).toBeTruthy();
    expect(screen.getByText(/Sirve para eso y nada más/)).toBeTruthy();
  });

  it('copiar escribe el código en el portapapeles y lo confirma', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    stubClipboard(writeText);
    render(<MyCodeCard alias="tutora" code={CODE} />);

    fireEvent.click(screen.getByRole('button', { name: /Copiar/ }));

    expect(await screen.findByRole('button', { name: /Copiado/ })).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(CODE);
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('si el navegador no deja copiar, lo dice y el código sigue a la vista para copiarlo a mano', async () => {
    stubClipboard(vi.fn().mockRejectedValue(new Error('denied')));
    render(<MyCodeCard alias="tutora" code={CODE} />);

    fireEvent.click(screen.getByRole('button', { name: /Copiar/ }));

    expect(await screen.findByRole('status')).toBeTruthy();
    expect(screen.getByText(/copialo a mano/)).toBeTruthy();
    expect(screen.getByText(CODE)).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Copiado/ })).toBeNull();
  });

  it('sin API de portapapeles (contexto no seguro) tampoco rompe: avisa', async () => {
    render(<MyCodeCard alias="tutora" code={CODE} />);

    fireEvent.click(screen.getByRole('button', { name: /Copiar/ }));

    expect(await screen.findByText(/copialo a mano/)).toBeTruthy();
  });
});
