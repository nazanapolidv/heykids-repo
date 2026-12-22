import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { useAuth } from '../features/auth/context/AuthContext';
import { DashboardShell } from './DashboardShell';
import { useAdultPanelAccess } from './useAdultPanelAccess';

vi.mock('../features/auth/context/AuthContext', () => ({ useAuth: vi.fn() }));
vi.mock('./useAdultPanelAccess', () => ({ useAdultPanelAccess: vi.fn() }));

describe('DashboardShell para adulto autorizado', () => {
  it('ofrece chat y redirige un acceso directo a alertas', async () => {
    vi.mocked(useAuth).mockReturnValue({ session: { id: 'piccolo', alias: 'piccolo', user_type: 'ADULT' } } as never);
    vi.mocked(useAdultPanelAccess).mockReturnValue({ access: 'chat-only', error: null, retry: vi.fn() });

    render(
      <MemoryRouter initialEntries={['/dashboard/alerts']}>
        <Routes>
          <Route element={<DashboardShell />}>
            <Route path="/dashboard/alerts" element={<p>alertas privadas</p>} />
            <Route path="/dashboard/chat" element={<p>chat autorizado</p>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByText('chat autorizado')).toBeTruthy();
    expect(screen.queryByText('alertas privadas')).toBeNull();
    expect(screen.getByRole('link', { name: 'Chat' })).toBeTruthy();
    expect(screen.queryByRole('link', { name: 'Supervisión' })).toBeNull();
  });
});
