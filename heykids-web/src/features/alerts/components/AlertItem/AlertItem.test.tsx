import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import type { AlertSummary } from '../../types';
import { AlertItem } from './AlertItem';

function alert(readAt: string | null): AlertSummary {
  return {
    alert_id: 'alert-1',
    subject_child_id: 'kid-7',
    conversation_id: 'conv-9',
    event_at: '2026-11-12T03:17:00Z',
    granted_at: '2026-11-12T03:17:01Z',
    read_at: readAt,
  };
}

// Muestra a dónde llevó el enlace y con qué state.
function Destination() {
  const location = useLocation();
  return (
    <p>
      destino:{location.pathname} state:{JSON.stringify(location.state)}
    </p>
  );
}

function renderItem(item: AlertSummary, onMarkRead = vi.fn()) {
  render(
    <MemoryRouter initialEntries={['/dashboard/alerts']}>
      <Routes>
        <Route
          path="/dashboard/alerts"
          element={<AlertItem alert={item} childAlias="tomi.rios" onMarkRead={onMarkRead} />}
        />
        <Route path="/dashboard/supervision/:childId/:conversationId" element={<Destination />} />
      </Routes>
    </MemoryRouter>,
  );
  return onMarkRead;
}

describe('AlertItem', () => {
  it('una alerta sin leer ofrece ver la conversación y marcarla como leída', () => {
    renderItem(alert(null));
    expect(screen.getByRole('link', { name: /ver conversación/i })).toBeTruthy();
    expect(screen.getByRole('button', { name: /marcar como leída/i })).toBeTruthy();
  });

  it('una alerta ya leída se puede seguir consultando', () => {
    renderItem(alert('2026-11-12T03:22:00Z'));
    expect(screen.queryByRole('button', { name: /marcar como leída/i })).toBeNull();
    expect(screen.getByRole('link', { name: /ver conversación/i })).toBeTruthy();
  });

  it('«Ver conversación» abre el hilo de ese hijo y esa conversación, avisando que viene de una alerta', () => {
    renderItem(alert(null));
    fireEvent.click(screen.getByRole('link', { name: /ver conversación/i }));
    expect(screen.getByText(/destino:\/dashboard\/supervision\/kid-7\/conv-9/).textContent).toContain(
      '{"fromAlert":true}',
    );
  });

  it('ver la conversación no marca la alerta como leída', () => {
    const onMarkRead = renderItem(alert(null));
    fireEvent.click(screen.getByRole('link', { name: /ver conversación/i }));
    expect(onMarkRead).not.toHaveBeenCalled();
  });
});
