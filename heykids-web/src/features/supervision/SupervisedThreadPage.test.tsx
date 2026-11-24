import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../shared/api/apiClient';
import { useChildDirectory } from '../../shared/families/useChildDirectory';
import { supervisionService } from './api/supervisionService';
import { SupervisedThreadPage } from './SupervisedThreadPage';

vi.mock('../../shared/families/useChildDirectory', () => ({ useChildDirectory: vi.fn() }));
vi.mock('./api/supervisionService', () => ({
  supervisionService: { getConversation: vi.fn(), listMessages: vi.fn() },
}));

const directory = vi.mocked(useChildDirectory);
const getConversation = vi.mocked(supervisionService.getConversation);
const listMessages = vi.mocked(supervisionService.listMessages);

const PATH = '/dashboard/supervision/kid-7/conv-9';

function renderThread(state?: unknown) {
  return render(
    <MemoryRouter initialEntries={[{ pathname: PATH, state }]}>
      <Routes>
        <Route path="/dashboard/supervision/:childId/:conversationId" element={<SupervisedThreadPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  directory.mockReturnValue({
    children: [{ id: 'kid-7', alias: 'tomi.rios', user_type: 'CHILD', birth_date: '2018-01-01' }],
    familyIdByChild: {},
    isLoading: false,
    error: null,
  });
  getConversation.mockReset();
  listMessages.mockReset();
  getConversation.mockResolvedValue({
    id: 'conv-9',
    conversation_type: 'CHILD_CHILD',
    counterpart_alias: 'sofi.rios',
    created_at: '2026-11-01T10:00:00Z',
    last_message_at: null,
  });
  listMessages.mockResolvedValue({ results: [], next_cursor: null, has_more: false });
});

describe('SupervisedThreadPage', () => {
  it('desde una alerta avisa que un mensaje bloqueado no aparece y vuelve a Alertas', async () => {
    renderThread({ fromAlert: true });

    expect(await screen.findByText(/si el mensaje que la originó fue bloqueado, no aparece/i)).toBeTruthy();
    expect(screen.getByRole('link', { name: /volver a alertas/i }).getAttribute('href')).toBe('/dashboard/alerts');
    expect(getConversation).toHaveBeenCalledWith('kid-7', 'conv-9');
  });

  it('entrando desde Supervisión no muestra el aviso de la alerta y vuelve a la lista del hijo', async () => {
    renderThread();

    expect(await screen.findByText(/todavía no hay mensajes/i)).toBeTruthy();
    expect(screen.queryByText(/si el mensaje que la originó fue bloqueado/i)).toBeNull();
    expect(screen.getByRole('link', { name: /^volver$/i }).getAttribute('href')).toBe('/dashboard/supervision/kid-7');
  });

  it('el id de la alerta no da acceso: sin permiso de supervisión no se muestra nada del hilo', async () => {
    getConversation.mockRejectedValue(new ApiError(404, 'Not found', { error: { code: 'resource_not_found' } }));
    renderThread({ fromAlert: true });

    expect(await screen.findByText(/ya no tenés acceso o ya no existe/i)).toBeTruthy();
    expect(screen.queryByText(/todavía no hay mensajes/i)).toBeNull();
  });
});
