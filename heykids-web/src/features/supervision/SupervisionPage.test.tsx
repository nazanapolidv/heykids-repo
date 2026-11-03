import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useChildDirectory } from '../../shared/families/useChildDirectory';
import type { Child } from '../../shared/families/types';
import { supervisionService } from './api/supervisionService';
import type { CursorPage, SupervisedConversation } from './types';
import { SupervisionPage } from './SupervisionPage';

vi.mock('../../shared/families/useChildDirectory', () => ({ useChildDirectory: vi.fn() }));
vi.mock('./api/supervisionService', () => ({ supervisionService: { listConversations: vi.fn() } }));

const directory = vi.mocked(useChildDirectory);
const listConversations = vi.mocked(supervisionService.listConversations);

function child(id: string, alias: string): Child {
  return { id, alias, user_type: 'CHILD', birth_date: '2018-01-01' };
}

function conversation(id: string, alias: string): SupervisedConversation {
  return {
    id,
    conversation_type: 'CHILD_CHILD',
    counterpart_alias: alias,
    created_at: '2026-10-01T10:00:00Z',
    last_message_at: null,
  };
}

function page(results: SupervisedConversation[]): CursorPage<SupervisedConversation> {
  return { results, next_cursor: null, has_more: false };
}

function setChildren(children: Child[], extra: { isLoading?: boolean; error?: string | null } = {}) {
  directory.mockReturnValue({
    children,
    familyIdByChild: {},
    isLoading: extra.isLoading ?? false,
    error: extra.error ?? null,
  });
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/dashboard/supervision/:childId?" element={<SupervisionPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  directory.mockReset();
  listConversations.mockReset();
  listConversations.mockResolvedValue(page([]));
});

describe('SupervisionPage', () => {
  it('muestra siempre el aviso de transparencia', () => {
    setChildren([child('c1', 'ana')]);

    renderAt('/dashboard/supervision');

    expect(screen.getByRole('note').textContent).toContain('pueden leer todo su historial');
  });

  it('mientras carga los hijos lo indica y no pide conversaciones', () => {
    setChildren([], { isLoading: true });

    renderAt('/dashboard/supervision');

    expect(screen.getByText('Cargando tus hijos…')).toBeTruthy();
    expect(listConversations).not.toHaveBeenCalled();
  });

  it('si falla cargar los hijos muestra el error', () => {
    setChildren([], { error: 'No pudimos conectar con el servidor.' });

    renderAt('/dashboard/supervision');

    expect(screen.getByRole('alert').textContent).toContain('No pudimos conectar con el servidor.');
  });

  it('sin hijos invita a crear una cuenta de hijo', () => {
    setChildren([]);

    renderAt('/dashboard/supervision');

    expect(screen.getByText('Crear una cuenta de hijo')).toBeTruthy();
    expect(listConversations).not.toHaveBeenCalled();
  });

  it('sin id en la URL muestra el primer hijo; con un solo hijo no hay selector', async () => {
    setChildren([child('c1', 'ana')]);

    renderAt('/dashboard/supervision');

    expect(await screen.findByText('@ana todavía no tiene conversaciones.')).toBeTruthy();
    expect(listConversations).toHaveBeenCalledWith('c1');
    expect(screen.queryByRole('navigation', { name: 'Hijos' })).toBeNull();
  });

  it('con varios hijos arma el selector y marca el elegido por la URL', async () => {
    setChildren([child('c1', 'ana'), child('c2', 'beto')]);

    renderAt('/dashboard/supervision/c2');

    await screen.findByText('@beto todavía no tiene conversaciones.');
    expect(listConversations).toHaveBeenCalledTimes(1);
    expect(listConversations).toHaveBeenCalledWith('c2');
    expect(screen.getByText('@beto', { selector: 'a' }).getAttribute('aria-current')).toBe('page');
    expect(screen.getByText('@ana', { selector: 'a' }).getAttribute('aria-current')).toBeNull();
  });

  it('un id que no es de sus hijos no consulta nada y ofrece volver', () => {
    setChildren([child('c1', 'ana')]);

    renderAt('/dashboard/supervision/ajeno');

    expect(screen.getByText(/No encontramos a ese hijo/)).toBeTruthy();
    expect(listConversations).not.toHaveBeenCalled();
  });

  it('al cambiar de hijo, la respuesta tardía del anterior no se mezcla con el nuevo', async () => {
    setChildren([child('c1', 'ana'), child('c2', 'beto')]);
    let answerAna!: (value: CursorPage<SupervisedConversation>) => void;
    listConversations.mockImplementation((childId) =>
      childId === 'c1'
        ? new Promise((resolve) => (answerAna = resolve))
        : Promise.resolve(page([conversation('x2', 'amigo-de-beto')])),
    );

    renderAt('/dashboard/supervision/c1');
    fireEvent.click(screen.getByText('@beto', { selector: 'a' }));
    await screen.findByText('@amigo-de-beto');

    await act(async () => {
      answerAna(page([conversation('x1', 'amigo-de-ana')]));
    });

    expect(screen.queryByText('@amigo-de-ana')).toBeNull();
    expect(screen.getByText('@amigo-de-beto')).toBeTruthy();
  });
});
