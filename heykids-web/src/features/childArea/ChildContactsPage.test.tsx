import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { childContactsService } from './api/childContactsService';
import { ChildContactsPage } from './ChildContactsPage';

vi.mock('./api/childContactsService', () => ({ childContactsService: {
  discover: vi.fn(), requestByAlias: vi.fn(), sent: vi.fn(), received: vi.fn(),
} }));
const service = vi.mocked(childContactsService);

beforeEach(() => {
  vi.clearAllMocks();
  service.sent.mockResolvedValue({ count: 0, next: null, previous: null, results: [] });
  service.received.mockResolvedValue({ count: 0, next: null, previous: null, results: [] });
});

function renderPage() {
  render(<MemoryRouter><ChildContactsPage /></MemoryRouter>);
}

describe('ChildContactsPage', () => {
  it('busca por alias y envía la solicitud sin aprobarla desde el área infantil', async () => {
    service.discover.mockResolvedValue({ alias: 'trunks' });
    service.requestByAlias.mockResolvedValue({ id: 'r1', target_alias: 'trunks', status: 'PENDING', created_at: '' });
    renderPage();
    fireEvent.change(screen.getByLabelText('Alias del contacto'), { target: { value: ' @Trunks ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Buscar' }));
    expect(await screen.findByText('Encontramos a @trunks')).toBeTruthy();
    expect(service.discover).toHaveBeenCalledWith('trunks');
    fireEvent.click(screen.getByRole('button', { name: 'Enviar solicitud' }));
    expect((await screen.findByRole('status')).textContent).toContain('tutores deben aprobarla');
    expect(service.requestByAlias).toHaveBeenCalledWith('trunks');
  });

  it('muestra solicitudes pendientes y aprobadas con su dirección', async () => {
    service.sent.mockResolvedValue({ count: 1, next: null, previous: null, results: [{
      id: 'r1', other_alias: 'trunks', direction: 'SENT', status: 'PENDING',
      created_at: '', updated_at: '', resolved_at: null,
    }] });
    service.received.mockResolvedValue({ count: 1, next: null, previous: null, results: [{
      id: 'r2', other_alias: 'gohan', direction: 'RECEIVED', status: 'APPROVED',
      created_at: '', updated_at: '', resolved_at: '',
    }] });
    renderPage();
    expect(await screen.findByText('@trunks')).toBeTruthy();
    expect(screen.getByText('Pendiente de aprobación de los tutores')).toBeTruthy();
    expect(screen.getByText('@gohan')).toBeTruthy();
    expect(screen.getByText('Aprobada')).toBeTruthy();
  });
});
