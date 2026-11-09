import { StrictMode } from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { familiesDirectory } from '../../shared/families/familiesDirectory';
import type { Child, Family } from '../../shared/families/types';
import { useAuth } from '../auth/context/AuthContext';
import { familyService } from './api/familyService';
import { FamilyPage } from './FamilyPage';

vi.mock('../auth/context/AuthContext', () => ({ useAuth: vi.fn() }));
vi.mock('../../shared/families/familiesDirectory', () => ({
  familiesDirectory: { listFamilies: vi.fn(), listChildren: vi.fn() },
}));
vi.mock('./api/familyService', () => ({
  familyService: { createFamily: vi.fn(), archiveFamily: vi.fn(), leaveFamily: vi.fn() },
}));
// Piezas que tienen sus propios tests: acá solo importa cómo las arma la página.
vi.mock('./components/ChildGuardians', () => ({ ChildGuardians: () => null }));
vi.mock('./components/AddChildForm', () => ({ AddChildForm: () => null }));
vi.mock('./components/ReceivedInvitations', () => ({ ReceivedInvitations: () => null }));

const listFamilies = vi.mocked(familiesDirectory.listFamilies);
const listChildren = vi.mocked(familiesDirectory.listChildren);
const createFamily = vi.mocked(familyService.createFamily);
const archiveFamily = vi.mocked(familyService.archiveFamily);
const leaveFamily = vi.mocked(familyService.leaveFamily);

function family(id: string): Family {
  return {
    id,
    name: `Familia ${id}`,
    status: 'ACTIVE',
    created_at: '2026-10-01T10:00:00Z',
    updated_at: '2026-10-01T10:00:00Z',
    archived_at: null,
  };
}

function child(id: string, alias: string): Child {
  return { id, alias, user_type: 'CHILD', birth_date: '2018-01-01' };
}

beforeEach(() => {
  listFamilies.mockReset();
  listChildren.mockReset();
  createFamily.mockReset();
  archiveFamily.mockReset();
  leaveFamily.mockReset();
  vi.mocked(useAuth).mockReturnValue({ session: { id: 'u1', alias: 'ana', user_type: 'ADULT' } } as never);
});

describe('FamilyPage — gestión de la familia', () => {
  it('con una sola familia sin hijos NO ofrece archivar (se recrearía vacía en la próxima visita)', async () => {
    listFamilies.mockResolvedValue([family('f1')]);
    listChildren.mockResolvedValue([]);

    render(<FamilyPage />);

    await screen.findByText('Salir de esta familia');
    expect(screen.queryByText('Archivar familia vacía')).toBeNull();
  });

  it('con varias familias, ofrece archivar la seleccionada solo si no tiene hijos', async () => {
    listFamilies.mockResolvedValue([family('f1'), family('f2')]);
    listChildren.mockImplementation(async (id) => (id === 'f1' ? [child('c1', 'tomi')] : []));

    render(<FamilyPage />);

    await screen.findByText('@tomi');
    expect(screen.queryByText('Archivar familia vacía')).toBeNull();

    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'f2' } });

    expect(await screen.findByText('Archivar familia vacía')).toBeTruthy();
  });

  it('con hijos no ofrece archivar aunque haya varias familias', async () => {
    listFamilies.mockResolvedValue([family('f1'), family('f2')]);
    listChildren.mockResolvedValue([child('c1', 'tomi')]);

    render(<FamilyPage />);

    await screen.findByText('Salir de esta familia');
    expect(screen.queryByText('Archivar familia vacía')).toBeNull();
  });

  it('tras archivar, vuelve a leer las familias y pasa a la que queda', async () => {
    listFamilies.mockResolvedValueOnce([family('f1'), family('f2')]);
    listFamilies.mockResolvedValueOnce([family('f1')]);
    listChildren.mockImplementation(async (id) => (id === 'f1' ? [child('c1', 'tomi')] : []));
    archiveFamily.mockResolvedValue({} as never);
    render(<FamilyPage />);
    await screen.findByText('@tomi');
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'f2' } });

    fireEvent.click(await screen.findByText('Archivar familia vacía'));
    fireEvent.click(screen.getByText('Archivar familia'));

    expect(await screen.findByText('@tomi')).toBeTruthy();
    expect(archiveFamily).toHaveBeenCalledWith('f2');
    expect(listFamilies).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole('combobox')).toBeNull();
  });

  it('si al salir se queda sin ninguna familia, se le crea una nueva como la primera vez', async () => {
    listFamilies.mockResolvedValueOnce([family('f1')]);
    listFamilies.mockResolvedValueOnce([]);
    listChildren.mockResolvedValue([]);
    createFamily.mockResolvedValue(family('f-nueva'));
    leaveFamily.mockResolvedValue(undefined);
    render(<FamilyPage />);

    fireEvent.click(await screen.findByText('Salir de esta familia'));
    fireEvent.click(screen.getByText('Salir de la familia'));

    await vi.waitFor(() => expect(createFamily).toHaveBeenCalledTimes(1));
    expect(leaveFamily).toHaveBeenCalledWith('f1');
    await vi.waitFor(() => expect(listChildren).toHaveBeenLastCalledWith('f-nueva'));
  });

  // StrictMode ejecuta dos veces los efectos en desarrollo: sin compartir la
  // operación, las dos ven la lista vacía y cada tutor nuevo queda con dos
  // familias (pasó de verdad contra el backend local).
  it('en el primer ingreso crea UNA sola familia aunque el efecto corra dos veces (StrictMode)', async () => {
    listFamilies.mockResolvedValue([]);
    listChildren.mockResolvedValue([]);
    createFamily.mockResolvedValue(family('f-nueva'));

    render(
      <StrictMode>
        <FamilyPage />
      </StrictMode>,
    );

    await screen.findByText('Salir de esta familia');
    expect(listChildren).toHaveBeenLastCalledWith('f-nueva');
    expect(createFamily).toHaveBeenCalledTimes(1);
    expect(createFamily).toHaveBeenCalledWith({ name: 'Familia de ana' });
  });

  it('la gestión no se muestra mientras cargan los hijos ni si falló la carga', async () => {
    listFamilies.mockRejectedValue(new TypeError('Failed to fetch'));

    render(<FamilyPage />);

    await screen.findByRole('alert');
    expect(screen.queryByText('Salir de esta familia')).toBeNull();
  });
});
