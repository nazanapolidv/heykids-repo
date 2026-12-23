import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../../../shared/api/apiClient';
import { familiesDirectory } from '../../../../shared/families/familiesDirectory';
import type { GuardianRelationship, GuardianRole } from '../../../../shared/families/types';
import { useAuth } from '../../../auth/context/AuthContext';
import { familyService } from '../../api/familyService';
import { ChildGuardians } from './ChildGuardians';

vi.mock('../../../auth/context/AuthContext', () => ({ useAuth: vi.fn() }));
vi.mock('../../../../shared/families/familiesDirectory', () => ({
  familiesDirectory: { listGuardians: vi.fn() },
}));
vi.mock('../../api/familyService', () => ({
  familyService: {
    listChildInvitations: vi.fn(),
    transferPrimary: vi.fn(),
    revokeGuardian: vi.fn(),
    inviteGuardian: vi.fn(),
    cancelInvitation: vi.fn(),
  },
}));

const listGuardians = vi.mocked(familiesDirectory.listGuardians);
const transferPrimary = vi.mocked(familyService.transferPrimary);

function guardian(id: string, alias: string, role: GuardianRole): GuardianRelationship {
  return { id, guardian: { id: `user-${alias}`, alias }, role, status: 'ACTIVE', created_at: '2026-10-01T10:00:00Z' };
}

const ME_PRIMARY = guardian('rel-me', 'ana', 'PRIMARY');
const OTHER_SECONDARY = guardian('rel-beto', 'beto', 'SECONDARY');

function loggedInAs(alias: string) {
  vi.mocked(useAuth).mockReturnValue({ session: { id: `user-${alias}`, alias, user_type: 'ADULT' } } as never);
}

beforeEach(() => {
  listGuardians.mockReset();
  transferPrimary.mockReset();
  vi.mocked(familyService.listChildInvitations).mockReset().mockResolvedValue([]);
});

describe('ChildGuardians — aviso de cuenta todavía no habilitada (doble tutela)', () => {
  const PENDING_INVITATION = {
    id: 'inv-1',
    invitee: { id: 'user-caro', alias: 'caro' },
    status: 'PENDING',
  } as never;

  it('con un solo tutor avisa que no puede chatear con otros chicos y le dice al PRIMARY que invite', async () => {
    loggedInAs('ana');
    listGuardians.mockResolvedValue([ME_PRIMARY]);

    render(<ChildGuardians familyId="fam-1" childId="child-1" />);

    const notice = await screen.findByRole('note');
    expect(notice.textContent).toContain('todavía no está habilitada para chatear con otros chicos');
    expect(notice.textContent).toContain('solo puede chatear con su tutor');
    expect(notice.textContent).toContain('Invitalo acá abajo');
  });

  it('con una invitación pendiente dice que falta aceptarla, no que invite de nuevo', async () => {
    loggedInAs('ana');
    listGuardians.mockResolvedValue([ME_PRIMARY]);
    vi.mocked(familyService.listChildInvitations).mockResolvedValue([PENDING_INVITATION]);

    render(<ChildGuardians familyId="fam-1" childId="child-1" />);

    const notice = await screen.findByRole('note');
    expect(notice.textContent).toContain('falta que la acepten');
    expect(notice.textContent).not.toContain('Invitalo');
  });

  it('un SECONDARY revocado no cuenta como segundo tutor', async () => {
    loggedInAs('ana');
    listGuardians.mockResolvedValue([ME_PRIMARY, { ...OTHER_SECONDARY, status: 'REVOKED' } as never]);

    render(<ChildGuardians familyId="fam-1" childId="child-1" />);

    expect(await screen.findByRole('note')).toBeTruthy();
  });

  it('a quien no es el PRIMARY no le pide invitar (no puede): le dice quién puede', async () => {
    loggedInAs('dani');
    listGuardians.mockResolvedValue([ME_PRIMARY]);

    render(<ChildGuardians familyId="fam-1" childId="child-1" />);

    const notice = await screen.findByRole('note');
    expect(notice.textContent).toContain('El tutor principal puede invitarlo');
    expect(notice.textContent).not.toContain('Invitalo acá abajo');
  });

  it('con PRIMARY y SECONDARY activos no hay aviso', async () => {
    loggedInAs('ana');
    listGuardians.mockResolvedValue([ME_PRIMARY, OTHER_SECONDARY]);

    render(<ChildGuardians familyId="fam-1" childId="child-1" />);

    await screen.findByText('@beto');
    expect(screen.queryByRole('note')).toBeNull();
  });
});

describe('ChildGuardians — transferir la tutela principal', () => {
  it('el PRIMARY ve "Hacer principal" en cada tutor secundario, y no en sí mismo', async () => {
    loggedInAs('ana');
    listGuardians.mockResolvedValue([ME_PRIMARY, OTHER_SECONDARY]);

    render(<ChildGuardians familyId="fam-1" childId="child-1" />);

    expect(await screen.findByLabelText('Hacer principal a @beto')).toBeTruthy();
    expect(screen.queryByLabelText('Hacer principal a @ana')).toBeNull();
  });

  it('un tutor secundario no ve la acción (el backend respondería 403)', async () => {
    loggedInAs('beto');
    listGuardians.mockResolvedValue([ME_PRIMARY, OTHER_SECONDARY]);

    render(<ChildGuardians familyId="fam-1" childId="child-1" />);

    await screen.findByText('@ana');
    expect(screen.queryByText('Hacer principal')).toBeNull();
  });

  it('explica las consecuencias con el alias del nuevo principal y no llama al backend hasta confirmar', async () => {
    loggedInAs('ana');
    listGuardians.mockResolvedValue([ME_PRIMARY, OTHER_SECONDARY]);
    render(<ChildGuardians familyId="fam-1" childId="child-1" />);

    fireEvent.click(await screen.findByLabelText('Hacer principal a @beto'));

    const dialog = screen.getByRole('alertdialog');
    expect(dialog.textContent).toContain('@beto será el tutor principal');
    expect(dialog.textContent).toContain('pasar a ser tutor secundario');
    expect(transferPrimary).not.toHaveBeenCalled();
  });

  it('cancelar cierra la confirmación sin transferir', async () => {
    loggedInAs('ana');
    listGuardians.mockResolvedValue([ME_PRIMARY, OTHER_SECONDARY]);
    render(<ChildGuardians familyId="fam-1" childId="child-1" />);

    fireEvent.click(await screen.findByLabelText('Hacer principal a @beto'));
    fireEvent.click(screen.getByText('Cancelar'));

    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(transferPrimary).not.toHaveBeenCalled();
  });

  it('confirmar transfiere con el id de la relación elegida y relee los tutores: el que transfirió pierde las acciones de PRIMARY', async () => {
    loggedInAs('ana');
    listGuardians.mockResolvedValueOnce([ME_PRIMARY, OTHER_SECONDARY]);
    // Después de transferir, los roles están intercambiados.
    listGuardians.mockResolvedValueOnce([guardian('rel-me', 'ana', 'SECONDARY'), guardian('rel-beto', 'beto', 'PRIMARY')]);
    transferPrimary.mockResolvedValue(guardian('rel-beto', 'beto', 'PRIMARY'));
    render(<ChildGuardians familyId="fam-1" childId="child-1" />);

    fireEvent.click(await screen.findByLabelText('Hacer principal a @beto'));
    fireEvent.click(screen.getByText('Transferir tutela principal'));

    await vi.waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(transferPrimary).toHaveBeenCalledWith('fam-1', 'child-1', 'rel-beto');
    expect(listGuardians).toHaveBeenCalledTimes(2);
    await screen.findByText('@beto');
    expect(screen.queryByText('Hacer principal')).toBeNull();
    expect(screen.queryByPlaceholderText('email del tutor a invitar')).toBeNull();
  });

  it('si el backend rechaza (409), muestra su mensaje, deja la confirmación abierta y NO relee ni cambia roles', async () => {
    loggedInAs('ana');
    listGuardians.mockResolvedValue([ME_PRIMARY, OTHER_SECONDARY]);
    transferPrimary.mockRejectedValue(
      new ApiError(409, 'El nuevo tutor principal debe ser un tutor secundario activo y elegible del menor.'),
    );
    render(<ChildGuardians familyId="fam-1" childId="child-1" />);

    fireEvent.click(await screen.findByLabelText('Hacer principal a @beto'));
    fireEvent.click(screen.getByText('Transferir tutela principal'));

    expect((await screen.findByRole('alert')).textContent).toContain('debe ser un tutor secundario activo');
    expect(screen.getByRole('alertdialog')).toBeTruthy();
    expect(listGuardians).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText('Hacer principal a @beto')).toBeTruthy();
  });
});

describe('ChildGuardians — error al invitar', () => {
  const inviteGuardian = vi.mocked(familyService.inviteGuardian);

  async function inviteAs(email: string) {
    loggedInAs('ana');
    listGuardians.mockResolvedValue([ME_PRIMARY]);
    render(<ChildGuardians familyId="fam-1" childId="child-1" />);
    fireEvent.change(await screen.findByPlaceholderText('email del tutor a invitar'), { target: { value: email } });
    fireEvent.click(screen.getByText('Invitar'));
  }

  beforeEach(() => {
    inviteGuardian.mockReset();
  });

  it('el rechazo genérico del backend (email sin cuenta, etc.) se explica en una frase corta: qué revisar', async () => {
    inviteGuardian.mockRejectedValue(
      new ApiError(400, 'Datos inválidos', {
        invitee_email: ['No se pudo crear la invitación con los datos proporcionados.'],
      }),
    );
    await inviteAs('nadie@ejemplo.com');

    const error = await screen.findByText(/No pudimos invitar a ese email/);
    expect(error.textContent).toBe(
      'No pudimos invitar a ese email. Revisá que esté bien escrito y que esa persona ya tenga cuenta de tutor en HeyKids!.',
    );
    expect(screen.queryByText('No se pudo crear la invitación con los datos proporcionados.')).toBeNull();
  });

  it('otro error del campo (p. ej. formato) se muestra tal como lo manda el backend', async () => {
    inviteGuardian.mockRejectedValue(
      new ApiError(400, 'Datos inválidos', { invitee_email: ['Introduzca una dirección de correo electrónico válida.'] }),
    );
    await inviteAs('ana@ejemplo');

    expect(await screen.findByText('Introduzca una dirección de correo electrónico válida.')).toBeTruthy();
    expect(screen.queryByText(/No pudimos invitar a ese email/)).toBeNull();
  });
});
