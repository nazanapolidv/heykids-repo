import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation, useParams } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useAuth } from '../auth/context/AuthContext';
import { childMessagingService } from './api/childMessagingService';
import { ChildChatsPage } from './ChildChatsPage';

vi.mock('../auth/context/AuthContext', () => ({ useAuth: vi.fn() }));
vi.mock('./api/childMessagingService', () => ({
  childMessagingService: {
    listAdultCounterparts: vi.fn(),
    listContacts: vi.fn(),
    listConversations: vi.fn(),
    resolveAdultConversation: vi.fn(),
    resolveConversation: vi.fn(),
  },
}));

const service = vi.mocked(childMessagingService);

function OpenedChat() {
  const { channel, conversationId } = useParams();
  const { state } = useLocation();
  return (
    <p>
      chat {channel} {conversationId} con @{(state as { alias: string }).alias}
    </p>
  );
}

function renderPage() {
  render(
    <MemoryRouter initialEntries={['/chico']}>
      <Routes>
        <Route path="/chico" element={<ChildChatsPage />} />
        <Route path="/chico/chat/:channel/:conversationId" element={<OpenedChat />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  localStorage.clear();
  vi.mocked(useAuth).mockReturnValue({ session: { id: 'c1', alias: 'tomi82', user_type: 'CHILD' } } as never);
  service.listAdultCounterparts.mockReset().mockResolvedValue({
    results: [
      { adult_id: 'a1', alias: 'mama', conversation_id: null, communication_enabled: true, last_message_at: null },
      { adult_id: 'a2', alias: 'papa', conversation_id: 'conv-papa', communication_enabled: true, last_message_at: null },
    ],
    next_cursor: null,
    has_more: false,
  });
  service.listContacts.mockReset().mockResolvedValue({
    count: 2,
    next: null,
    previous: null,
    results: [
      { id: 'rel-sofi', alias: 'sofi', status: 'ACTIVE', communication_enabled: true, created_at: '2026-12-01T10:00:00Z' },
      { id: 'rel-juli', alias: 'juli', status: 'ACTIVE', communication_enabled: true, created_at: '2026-12-01T10:00:00Z' },
    ],
  });
  service.listConversations.mockReset().mockResolvedValue({
    results: [
      {
        id: 'conv-sofi',
        counterpart_alias: 'sofi',
        communication_enabled: true,
        created_at: '2026-12-01T10:00:00Z',
        last_message_at: '2026-12-20T18:00:00Z',
      },
    ],
    next_cursor: null,
    has_more: false,
  });
  service.resolveAdultConversation.mockReset();
  service.resolveConversation.mockReset();
});

describe('ChildChatsPage', () => {
  it('lista a sus tutores y a sus amigos (contactos y chats ya existentes)', async () => {
    renderPage();

    expect(await screen.findByText('@mama')).toBeTruthy();
    expect(screen.getByText('@papa')).toBeTruthy();
    expect(screen.getByText('@sofi')).toBeTruthy();
    expect(screen.getByText('@juli')).toBeTruthy();
    expect(screen.getByText('Todavía no chatearon. ¡Escribile!')).toBeTruthy();
  });

  it('la primera vez muestra el aviso de supervisión; con «Entendido» no vuelve a salir', async () => {
    renderPage();
    expect((await screen.findByRole('note')).textContent).toContain('Tus tutores pueden leer tus chats');

    fireEvent.click(screen.getByText('Entendido'));
    expect(screen.queryByRole('note')).toBeNull();
  });

  it('si ya vio el aviso en este navegador, no lo muestra', async () => {
    localStorage.setItem('heykids_supervision_notice_seen_c1', '1');
    renderPage();

    await screen.findByText('@mama');
    expect(screen.queryByRole('note')).toBeNull();
  });

  it('un tutor con chat ya creado se abre directo, sin pedir uno nuevo', async () => {
    renderPage();

    fireEvent.click(await screen.findByLabelText('Abrir chat con @papa'));

    expect(await screen.findByText('chat tutor conv-papa con @papa')).toBeTruthy();
    expect(service.resolveAdultConversation).not.toHaveBeenCalled();
  });

  it('un tutor sin chat todavía lo crea (resolve) y lo abre', async () => {
    service.resolveAdultConversation.mockResolvedValue({ id: 'conv-mama', conversation_type: 'CHILD_ADULT', created_at: '' });
    renderPage();

    fireEvent.click(await screen.findByLabelText('Abrir chat con @mama'));

    expect(await screen.findByText('chat tutor conv-mama con @mama')).toBeTruthy();
    expect(service.resolveAdultConversation).toHaveBeenCalledWith('a1');
  });

  it('un amigo sin chat todavía lo crea con la relación de contacto y lo abre', async () => {
    service.resolveConversation.mockResolvedValue({
      id: 'conv-juli',
      counterpart_alias: 'juli',
      communication_enabled: true,
      created_at: '',
      last_message_at: null,
    });
    renderPage();

    fireEvent.click(await screen.findByLabelText('Abrir chat con @juli'));

    expect(await screen.findByText('chat amigo conv-juli con @juli')).toBeTruthy();
    expect(service.resolveConversation).toHaveBeenCalledWith('rel-juli');
  });

  it('si no se puede abrir el chat, lo dice y se queda en la lista', async () => {
    const { ApiError } = await import('../../shared/api/apiClient');
    service.resolveConversation.mockRejectedValue(new ApiError(403, 'La comunicación no está habilitada.'));
    renderPage();

    fireEvent.click(await screen.findByLabelText('Abrir chat con @juli'));

    expect(await screen.findByText('La comunicación no está habilitada.')).toBeTruthy();
    expect(screen.getByText('@sofi')).toBeTruthy();
  });
});
