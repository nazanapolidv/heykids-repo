import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../shared/api/apiClient';
import type { Child } from '../../shared/families/types';
import { useChildDirectory } from '../../shared/families/useChildDirectory';
import { useAuth } from '../auth/context/AuthContext';
import { adultsService } from './api/adultsService';
import type { AdultInvitation } from './types';
import { AuthorizedAdultsPage } from './AuthorizedAdultsPage';

vi.mock('../../shared/families/useChildDirectory', () => ({ useChildDirectory: vi.fn() }));
vi.mock('../auth/context/AuthContext', () => ({ useAuth: vi.fn() }));
vi.mock('./api/adultsService', () => ({
  adultsService: {
    listInvitations: vi.fn(),
    listChildRelationships: vi.fn(),
    listChildRequests: vi.fn(),
    requestAuthorization: vi.fn(),
    decideInvitation: vi.fn(),
    decideAsGuardian: vi.fn(),
  },
}));

const directory = vi.mocked(useChildDirectory);
const auth = vi.mocked(useAuth);
const service = vi.mocked(adultsService);

const OWN_ID = '326a0553-7a0c-4e2f-869c-eaf35f9df405';
const ADULT_CODE = '276033a6-9b0f-4985-97bd-1b793212115a';

function child(id: string, alias: string): Child {
  return { id, alias, user_type: 'CHILD', birth_date: '2018-01-01' };
}

function invitation(overrides: Partial<AdultInvitation> = {}): AdultInvitation {
  return {
    id: 'inv-1',
    child_id: 'c9',
    child_alias: 'nieto',
    status: 'PENDING',
    adult_decision: 'PENDING',
    created_at: '2026-10-02T10:00:00Z',
    ...overrides,
  };
}

function setChildren(children: Child[], extra: { isLoading?: boolean; error?: string | null } = {}) {
  directory.mockReturnValue({
    children,
    familyIdByChild: Object.fromEntries(children.map((c) => [c.id, `family-of-${c.id}`])),
    isLoading: extra.isLoading ?? false,
    error: extra.error ?? null,
  });
}

function renderAt(path = '/dashboard/adults') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/dashboard/adults/:childId?" element={<AuthorizedAdultsPage />} />
        <Route path="/dashboard/family" element={<p>página de familia</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  auth.mockReturnValue({ session: { id: OWN_ID, alias: 'tutora', user_type: 'ADULT' } } as ReturnType<typeof useAuth>);
  setChildren([child('c1', 'ana')]);
  service.listInvitations.mockResolvedValue([]);
  service.listChildRelationships.mockResolvedValue([]);
  service.listChildRequests.mockResolvedValue([]);
  service.requestAuthorization.mockResolvedValue({ id: 'r', status: 'PENDING', operation: 'ADD', replayed: false });
  service.decideInvitation.mockResolvedValue({ id: 'r', status: 'PENDING', operation: 'ADD', replayed: false });
});

describe('AuthorizedAdultsPage', () => {
  it('muestra el título y el aviso permanente de cómo funciona la autorización', async () => {
    renderAt();

    expect(await screen.findByText('Autorizados')).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Adultos autorizados' })).toBeTruthy();
    const note = screen.getByRole('note').textContent!;
    expect(note).toContain('que el adulto acepte');
    expect(note).toContain('otro tutor secundario');
    expect(note).toContain('Supervisión');
  });

  it('muestra el código del propio adulto (su id) con su alias', async () => {
    renderAt();

    await screen.findByText('Autorizados');
    expect(screen.getByText('@tutora')).toBeTruthy();
    expect(screen.getByText(OWN_ID)).toBeTruthy();
  });

  it('con la función apagada (404 en las invitaciones) muestra solo el aviso neutro', async () => {
    service.listInvitations.mockRejectedValue(new ApiError(404, 'Not found.'));
    renderAt();

    expect(await screen.findByText(/puede no estar habilitada todavía/)).toBeTruthy();
    expect(screen.queryByText(OWN_ID)).toBeNull();
    expect(screen.queryByPlaceholderText('Código del adulto')).toBeNull();
    expect(screen.queryByText('Autorizados')).toBeNull();
    // No se gastan lecturas por hijo si ya se sabe que la función no está.
    expect(service.listChildRelationships).not.toHaveBeenCalled();
    expect(service.listChildRequests).not.toHaveBeenCalled();
  });

  it('un error distinto en las invitaciones avisa y deja seguir usando la pantalla', async () => {
    service.listInvitations.mockRejectedValue(new ApiError(500, 'Falló.'));
    renderAt();

    expect(await screen.findByText('Falló.')).toBeTruthy();
    expect(await screen.findByText('Autorizados')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Reintentar' })).toBeTruthy();
  });

  it('mientras cargan los hijos muestra el estado de carga', () => {
    setChildren([], { isLoading: true });
    renderAt();

    expect(screen.getByText('Cargando…')).toBeTruthy();
  });

  it('sin hijos explica qué hacer y enlaza a Familia', async () => {
    setChildren([]);
    renderAt();

    expect(await screen.findByText(/No tenés hijos a tu cargo todavía/)).toBeTruthy();
    fireEvent.click(screen.getByRole('link', { name: 'Familia' }));
    expect(screen.getByText('página de familia')).toBeTruthy();
  });

  it('un error al cargar los hijos se muestra', async () => {
    setChildren([], { error: 'No pudimos conectar con el servidor.' });
    renderAt();

    expect(await screen.findByText('No pudimos conectar con el servidor.')).toBeTruthy();
  });

  it('con un solo hijo no muestra selector y lo usa directamente', async () => {
    renderAt();

    await screen.findByText('Autorizados');
    expect(screen.queryByRole('navigation', { name: 'Hijos' })).toBeNull();
    expect(service.listChildRelationships).toHaveBeenCalledWith('c1');
  });

  it('con varios hijos muestra un selector y marca el elegido; sin id en la URL, el primero', async () => {
    setChildren([child('c1', 'ana'), child('c2', 'beto')]);
    renderAt();

    await screen.findByText('Autorizados');
    const nav = screen.getByRole('navigation', { name: 'Hijos' });
    expect(nav.querySelectorAll('a')).toHaveLength(2);
    expect(screen.getByRole('link', { name: '@ana' }).getAttribute('aria-current')).toBe('page');
    expect(screen.getByRole('link', { name: '@beto' }).getAttribute('aria-current')).toBeNull();
    expect(service.listChildRelationships).toHaveBeenCalledWith('c1');
  });

  it('la URL elige el hijo y cambiar de hijo no arrastra lo del anterior', async () => {
    setChildren([child('c1', 'ana'), child('c2', 'beto')]);
    renderAt('/dashboard/adults/c2');

    await screen.findByText('Autorizados');
    expect(service.listChildRelationships).toHaveBeenCalledWith('c2');
    expect(service.listChildRelationships).not.toHaveBeenCalledWith('c1');
    expect(screen.getByText('@beto todavía no tiene adultos autorizados.')).toBeTruthy();

    fireEvent.click(screen.getByRole('link', { name: '@ana' }));
    await screen.findByText('@ana todavía no tiene adultos autorizados.');
    expect(service.listChildRelationships).toHaveBeenCalledWith('c1');
  });

  it('el código escrito para un hijo no queda listo para enviarse a otro al cambiar de chip', async () => {
    setChildren([child('c1', 'ana'), child('c2', 'beto')]);
    renderAt();
    await screen.findByText('Autorizados');
    const input = screen.getByPlaceholderText('Código del adulto') as HTMLInputElement;
    fireEvent.change(input, { target: { value: ADULT_CODE } });
    expect(input.value).toBe(ADULT_CODE);

    fireEvent.click(screen.getByRole('link', { name: '@beto' }));
    await screen.findByText('@beto todavía no tiene adultos autorizados.');

    expect((screen.getByPlaceholderText('Código del adulto') as HTMLInputElement).value).toBe('');
  });

  it('los avisos y decisiones de un hijo no se arrastran al cambiar a otro', async () => {
    setChildren([child('c1', 'ana'), child('c2', 'beto')]);
    service.listChildRequests.mockImplementation(async (childId) =>
      childId === 'c1'
        ? [
            {
              id: 'req-ana',
              family_id: 'family-of-c1',
              child_id: 'c1',
              adult_id: 'a1',
              adult_alias: 'abuela',
              relationship_id: null,
              operation: 'ADD',
              status: 'PENDING',
              adult_decision: 'ACCEPTED',
              created_at: '2026-10-02T10:00:00Z',
              resolved_at: null,
            },
          ]
        : [],
    );
    service.decideAsGuardian.mockResolvedValue({ id: 'req-ana', status: 'PENDING', operation: 'ADD', replayed: false });
    renderAt();
    await screen.findByText('@abuela');

    fireEvent.click(screen.getByRole('button', { name: /Aprobar/ }));
    await screen.findByText('Registramos tu aprobación.');

    fireEvent.click(screen.getByRole('link', { name: '@beto' }));
    await screen.findByText('@beto todavía no tiene adultos autorizados.');

    expect(screen.queryByText('Registramos tu aprobación.')).toBeNull();
    expect(screen.queryByText('Ya registraste tu decisión.')).toBeNull();
  });

  it('una URL con un hijo que no es del tutor no pide nada y lo dice', async () => {
    setChildren([child('c1', 'ana'), child('c2', 'beto')]);
    renderAt('/dashboard/adults/otro-chico');

    expect(await screen.findByText(/No encontramos a ese hijo entre los tuyos/)).toBeTruthy();
    expect(service.listChildRelationships).not.toHaveBeenCalled();
  });

  it('la solicitud de alta lleva el family_id DEL HIJO elegido', async () => {
    setChildren([child('c1', 'ana'), child('c2', 'beto')]);
    renderAt('/dashboard/adults/c2');
    await screen.findByText('Autorizados');

    fireEvent.change(screen.getByPlaceholderText('Código del adulto'), { target: { value: ADULT_CODE } });
    fireEvent.click(screen.getByRole('button', { name: /Enviar solicitud/ }));

    await screen.findByText(/Solicitud enviada/);
    expect(service.requestAuthorization).toHaveBeenCalledWith({
      familyId: 'family-of-c2',
      childId: 'c2',
      adultId: ADULT_CODE,
    });
  });

  it('no deja autorizarse a sí mismo (su propio código)', async () => {
    renderAt();
    await screen.findByText('Autorizados');

    fireEvent.change(screen.getByPlaceholderText('Código del adulto'), { target: { value: OWN_ID.toUpperCase() } });
    fireEvent.click(screen.getByRole('button', { name: /Enviar solicitud/ }));

    expect(await screen.findByText(/Ese es tu propio código/)).toBeTruthy();
    expect(service.requestAuthorization).not.toHaveBeenCalled();
  });
});

describe('AuthorizedAdultsPage — invitaciones recibidas', () => {
  it('sin invitaciones no muestra la sección', async () => {
    renderAt();

    await screen.findByText('Autorizados');
    expect(screen.queryByText('Invitaciones para vos')).toBeNull();
  });

  it('muestra cada invitación con el alias del hijo', async () => {
    service.listInvitations.mockResolvedValue([invitation(), invitation({ id: 'inv-2', child_alias: 'sobrina' })]);
    renderAt();

    expect(await screen.findByText('Invitaciones para vos')).toBeTruthy();
    expect(screen.getByText('@nieto')).toBeTruthy();
    expect(screen.getByText('@sobrina')).toBeTruthy();
    expect(screen.getAllByRole('button', { name: /Aceptar/ })).toHaveLength(2);
  });

  it('aceptar manda la respuesta, avisa que aún falta la aprobación de los tutores y recarga', async () => {
    service.listInvitations.mockResolvedValueOnce([invitation()]).mockResolvedValue([]);
    renderAt();
    await screen.findByText('Invitaciones para vos');

    fireEvent.click(screen.getByRole('button', { name: /Aceptar/ }));

    expect(await screen.findByText(/Aceptaste la invitación\. Ahora la tienen que aprobar el tutor principal y otro tutor secundario/)).toBeTruthy();
    expect(service.decideInvitation).toHaveBeenCalledWith('inv-1', 'ACCEPTED');
    await waitFor(() => expect(service.listInvitations).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole('button', { name: /Aceptar/ })).toBeNull();
  });

  it('rechazar manda REJECTED y lo avisa', async () => {
    service.listInvitations.mockResolvedValueOnce([invitation()]).mockResolvedValue([]);
    renderAt();
    await screen.findByText('Invitaciones para vos');

    fireEvent.click(screen.getByRole('button', { name: /Rechazar/ }));

    expect(await screen.findByText('Rechazaste la invitación.')).toBeTruthy();
    expect(service.decideInvitation).toHaveBeenCalledWith('inv-1', 'REJECTED');
  });

  it('un doble clic responde UNA sola vez', async () => {
    service.listInvitations.mockResolvedValue([invitation()]);
    renderAt();
    await screen.findByText('Invitaciones para vos');

    const accept = screen.getByRole('button', { name: /Aceptar/ });
    fireEvent.click(accept);
    fireEvent.click(accept);

    await screen.findByText(/Aceptaste la invitación/);
    expect(service.decideInvitation).toHaveBeenCalledTimes(1);
  });

  it('dos disparos en el mismo instante (antes de redibujar) responden UNA sola vez', async () => {
    service.listInvitations.mockResolvedValue([invitation()]);
    renderAt();
    await screen.findByText('Invitaciones para vos');
    const accept = screen.getByRole('button', { name: /Aceptar/ });

    await act(async () => {
      fireEvent.click(accept);
      fireEvent.click(accept);
    });
    await screen.findByText(/Aceptaste la invitación/);

    expect(service.decideInvitation).toHaveBeenCalledTimes(1);
  });

  it('un 409 explica que ya estaba respondida', async () => {
    service.listInvitations.mockResolvedValue([invitation()]);
    service.decideInvitation.mockRejectedValue(new ApiError(409, 'x'));
    renderAt();
    await screen.findByText('Invitaciones para vos');

    fireEvent.click(screen.getByRole('button', { name: /Aceptar/ }));

    expect(await screen.findByText('Esta invitación ya fue respondida o ya no está pendiente.')).toBeTruthy();
  });

  it('la invitación no dice quién la hizo ni promete avisos que no existen', async () => {
    service.listInvitations.mockResolvedValue([invitation()]);
    renderAt();

    await screen.findByText('Invitaciones para vos');
    const text = document.body.textContent!;
    expect(text).toContain('Un tutor de');
    expect(text).not.toMatch(/notific/i);
  });
});
