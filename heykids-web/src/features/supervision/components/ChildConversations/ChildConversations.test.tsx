import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../../../shared/api/apiClient';
import { supervisionService } from '../../api/supervisionService';
import { FEATURE_DISABLED_MESSAGE, NOT_AVAILABLE_MESSAGE } from '../../errors';
import type { CursorPage, SupervisedConversation } from '../../types';
import { ChildConversations } from './ChildConversations';

vi.mock('../../api/supervisionService', () => ({
  supervisionService: { listConversations: vi.fn() },
}));

const listConversations = vi.mocked(supervisionService.listConversations);

function conversation(id: string, alias: string, type = 'CHILD_CHILD'): SupervisedConversation {
  return {
    id,
    conversation_type: type,
    counterpart_alias: alias,
    created_at: '2026-10-01T10:00:00Z',
    last_message_at: '2026-10-02T10:00:00Z',
  };
}

function page(results: SupervisedConversation[], nextCursor: string | null = null): CursorPage<SupervisedConversation> {
  return { results, next_cursor: nextCursor, has_more: nextCursor !== null };
}

function renderFor(childId: string, childAlias: string) {
  return (
    <MemoryRouter>
      <ChildConversations key={childId} childId={childId} childAlias={childAlias} />
    </MemoryRouter>
  );
}

beforeEach(() => {
  listConversations.mockReset();
});

describe('ChildConversations', () => {
  it('lista las conversaciones del hijo con su tipo', async () => {
    listConversations.mockResolvedValue(page([conversation('c1', 'javi77', 'CHILD_ADULT')]));

    render(renderFor('child-1', 'ana'));

    expect(await screen.findByText('@javi77')).toBeTruthy();
    expect(screen.getByText(/Con un adulto/)).toBeTruthy();
    expect(listConversations).toHaveBeenCalledWith('child-1');
  });

  it('sin conversaciones lo dice con el alias del hijo', async () => {
    listConversations.mockResolvedValue(page([]));

    render(renderFor('child-1', 'ana'));

    expect(await screen.findByText('@ana todavía no tiene conversaciones.')).toBeTruthy();
  });

  it('404 muestra el aviso neutro de "no disponible", sin botón de reintentar', async () => {
    listConversations.mockRejectedValue(new ApiError(404, 'Not found'));

    render(renderFor('child-1', 'ana'));

    const notice = await screen.findByText(NOT_AVAILABLE_MESSAGE);
    expect(notice.getAttribute('role')).toBe('status');
    expect(screen.queryByText('Reintentar')).toBeNull();
  });

  it('403 feature_disabled dice que la supervisión todavía no está habilitada, sin reintentar', async () => {
    listConversations.mockRejectedValue(
      new ApiError(403, 'Funcionalidad no disponible.', { error: { code: 'feature_disabled', detail: 'x' } }),
    );

    render(renderFor('child-1', 'ana'));

    const notice = await screen.findByText(FEATURE_DISABLED_MESSAGE);
    expect(notice.getAttribute('role')).toBe('status');
    expect(screen.queryByText(NOT_AVAILABLE_MESSAGE)).toBeNull();
    expect(screen.queryByText('Reintentar')).toBeNull();
  });

  it('un error transitorio muestra el mensaje con Reintentar, y reintentar vuelve a cargar', async () => {
    listConversations.mockRejectedValueOnce(new ApiError(500, 'Error del servidor.'));
    listConversations.mockResolvedValueOnce(page([conversation('c1', 'javi77')]));

    render(renderFor('child-1', 'ana'));
    expect((await screen.findByRole('alert')).textContent).toContain('Error del servidor.');

    fireEvent.click(screen.getByText('Reintentar'));

    expect(await screen.findByText('@javi77')).toBeTruthy();
  });

  it('"Cargar más" usa el cursor, agrega sin duplicar y desaparece al terminar', async () => {
    listConversations.mockResolvedValueOnce(page([conversation('c1', 'uno')], 'cursor-1'));
    listConversations.mockResolvedValueOnce(page([conversation('c1', 'uno'), conversation('c2', 'dos')]));

    render(renderFor('child-1', 'ana'));
    fireEvent.click(await screen.findByText('Cargar más conversaciones'));

    expect(await screen.findByText('@dos')).toBeTruthy();
    expect(screen.getAllByText('@uno')).toHaveLength(1);
    expect(listConversations).toHaveBeenLastCalledWith('child-1', 'cursor-1');
    expect(screen.queryByText('Cargar más conversaciones')).toBeNull();
  });

  it('si falla "Cargar más" conserva lo cargado y avisa', async () => {
    listConversations.mockResolvedValueOnce(page([conversation('c1', 'uno')], 'cursor-1'));
    listConversations.mockRejectedValueOnce(new ApiError(429, 'Demasiadas solicitudes.'));

    render(renderFor('child-1', 'ana'));
    fireEvent.click(await screen.findByText('Cargar más conversaciones'));

    expect((await screen.findByRole('alert')).textContent).toContain('Demasiadas solicitudes.');
    expect(screen.getByText('@uno')).toBeTruthy();
  });

  it('si pierde el acceso a mitad de camino, no deja a la vista nada de lo anterior', async () => {
    listConversations.mockResolvedValueOnce(page([conversation('c1', 'uno')]));
    listConversations.mockRejectedValueOnce(new ApiError(404, 'Not found'));

    const { rerender } = render(renderFor('child-1', 'ana'));
    expect(await screen.findByText('@uno')).toBeTruthy();

    // Mismo hijo, nueva carga (p. ej. volver a entrar): ahora ya no tiene acceso.
    rerender(
      <MemoryRouter>
        <ChildConversations key="reload" childId="child-1" childAlias="ana" />
      </MemoryRouter>,
    );

    expect(await screen.findByText(NOT_AVAILABLE_MESSAGE)).toBeTruthy();
    expect(screen.queryByText('@uno')).toBeNull();
  });

  it('la respuesta tardía del hijo anterior no llega a la pantalla del hijo nuevo', async () => {
    let answerChildA!: (value: CursorPage<SupervisedConversation>) => void;
    listConversations.mockImplementation((childId) =>
      childId === 'child-a'
        ? new Promise((resolve) => (answerChildA = resolve))
        : Promise.resolve(page([conversation('cb', 'amigo-de-b')])),
    );

    const { rerender } = render(renderFor('child-a', 'ana'));
    rerender(renderFor('child-b', 'beto'));
    expect(await screen.findByText('@amigo-de-b')).toBeTruthy();

    await act(async () => {
      answerChildA(page([conversation('ca', 'amigo-de-a')]));
    });

    expect(screen.queryByText('@amigo-de-a')).toBeNull();
    expect(screen.getByText('@amigo-de-b')).toBeTruthy();
  });
});
