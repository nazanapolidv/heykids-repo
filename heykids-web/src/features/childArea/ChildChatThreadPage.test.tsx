import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../shared/api/apiClient';
import { childMessagingService } from './api/childMessagingService';
import { ChildChatThreadPage } from './ChildChatThreadPage';
import { BLOCKED_HELP_HINT } from './sendError';
import type { ChatMessage } from './types';

vi.mock('./api/childMessagingService', () => ({
  childMessagingService: {
    listMessages: vi.fn(),
    sendMessage: vi.fn(),
    getConversation: vi.fn(),
    listAdultCounterparts: vi.fn(),
  },
}));

const service = vi.mocked(childMessagingService);

function message(id: string, body: string, sequence: number, sentByMe = false): ChatMessage {
  return {
    id,
    conversation_id: 'conv-1',
    sequence,
    body,
    sent_by_me: sentByMe,
    client_message_id: null,
    created_at: '2026-12-21T10:00:00Z',
    cursor: `cur-${sequence}`,
  };
}

const BLOCKED = new ApiError(422, 'El mensaje no se envió por las reglas de seguridad del chat.', {
  error: { code: 'message_blocked' },
});

function renderThread(path: string, state?: unknown) {
  render(
    <MemoryRouter initialEntries={[{ pathname: path, state }]}>
      <Routes>
        <Route path="/chico" element={<p>lista de chats</p>} />
        <Route path="/chico/chat/:channel/:conversationId" element={<ChildChatThreadPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

async function send(text: string) {
  fireEvent.change(screen.getByLabelText('Mensaje'), { target: { value: text } });
  fireEvent.click(screen.getByLabelText('Enviar mensaje'));
}

beforeEach(() => {
  service.listMessages.mockReset().mockResolvedValue({ results: [message('m1', 'hola', 1)], next_cursor: null, has_more: false });
  service.sendMessage.mockReset();
  service.getConversation.mockReset();
  service.listAdultCounterparts.mockReset();
});

describe('ChildChatThreadPage', () => {
  it('muestra el chat con un amigo con el alias que trae la lista y manda por el canal de chicos', async () => {
    service.sendMessage.mockResolvedValue(message('m2', '¿jugamos?', 2, true));
    renderThread('/chico/chat/amigo/conv-1', { alias: 'sofi', communicationEnabled: true });

    expect(await screen.findByText('hola')).toBeTruthy();
    expect(screen.getByText('@sofi')).toBeTruthy();
    expect(service.listMessages).toHaveBeenCalledWith('child', 'conv-1');

    await send('  ¿jugamos?  ');

    expect(await screen.findByText('¿jugamos?')).toBeTruthy();
    expect(service.sendMessage).toHaveBeenCalledWith('child', 'conv-1', '¿jugamos?', expect.any(String));
  });

  it('el chat con un tutor usa el canal de adultos', async () => {
    renderThread('/chico/chat/tutor/conv-1', { alias: 'mama', communicationEnabled: true });

    await screen.findByText('hola');
    expect(service.listMessages).toHaveBeenCalledWith('adult', 'conv-1');
  });

  it('si Moderation bloquea, muestra el motivo y la orientación, y reenviar el mismo texto reusa el mismo id', async () => {
    service.sendMessage.mockRejectedValue(BLOCKED);
    renderThread('/chico/chat/amigo/conv-1', { alias: 'sofi', communicationEnabled: true });
    await screen.findByText('hola');

    await send('texto feo');
    expect(await screen.findByText('El mensaje no se envió por las reglas de seguridad del chat.')).toBeTruthy();
    expect(screen.getByText(BLOCKED_HELP_HINT)).toBeTruthy();

    fireEvent.click(screen.getByLabelText('Enviar mensaje'));
    await waitFor(() => expect(service.sendMessage).toHaveBeenCalledTimes(2));

    const [first, second] = service.sendMessage.mock.calls;
    expect(second[3]).toBe(first[3]);
  });

  it('un texto distinto después de un error lleva un id nuevo (si no, el backend respondería 409)', async () => {
    service.sendMessage.mockRejectedValueOnce(BLOCKED).mockResolvedValueOnce(message('m3', 'perdón', 3, true));
    renderThread('/chico/chat/amigo/conv-1', { alias: 'sofi', communicationEnabled: true });
    await screen.findByText('hola');

    await send('texto feo');
    await screen.findByText(BLOCKED_HELP_HINT);
    await send('perdón');
    await screen.findByText('perdón');

    const [first, second] = service.sendMessage.mock.calls;
    expect(second[3]).not.toBe(first[3]);
  });

  it('en el chat con un tutor un bloqueo no suma la orientación', async () => {
    service.sendMessage.mockRejectedValue(BLOCKED);
    renderThread('/chico/chat/tutor/conv-1', { alias: 'mama', communicationEnabled: true });
    await screen.findByText('hola');

    await send('algo');

    await screen.findByText('El mensaje no se envió por las reglas de seguridad del chat.');
    expect(screen.queryByText(BLOCKED_HELP_HINT)).toBeNull();
  });

  it('con la comunicación cortada se puede leer el historial pero no escribir', async () => {
    renderThread('/chico/chat/amigo/conv-1', { alias: 'examigo', communicationEnabled: false });

    expect(await screen.findByText('hola')).toBeTruthy();
    expect(screen.getByText('Ya no podés escribir en este chat.')).toBeTruthy();
    expect(screen.queryByLabelText('Mensaje')).toBeNull();
  });

  it('entrando por URL directa (sin datos de la lista) busca el alias del amigo', async () => {
    service.getConversation.mockResolvedValue({
      id: 'conv-1',
      counterpart_alias: 'sofi',
      communication_enabled: true,
      created_at: '2026-12-01T10:00:00Z',
      last_message_at: null,
    });
    renderThread('/chico/chat/amigo/conv-1');

    expect(await screen.findByText('@sofi')).toBeTruthy();
    expect(service.getConversation).toHaveBeenCalledWith('conv-1');
  });

  it('un canal desconocido en la URL vuelve a la lista de chats', () => {
    renderThread('/chico/chat/otro/conv-1');

    expect(screen.getByText('lista de chats')).toBeTruthy();
  });
});
