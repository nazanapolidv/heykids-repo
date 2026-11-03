import { act, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { familiesDirectory } from '../../shared/families/familiesDirectory';
import type { Child, Family } from '../../shared/families/types';
import { useAuth } from '../auth/context/AuthContext';
import { FamilyPage } from './FamilyPage';

// Entre elegir una Family y que termine de cargar sus hijos, `children` está
// vacío pero eso NO significa "sin hijos". Esta página no debe ofrecer
// "Archivar familia vacía" en ese lapso, ni siquiera por un render que dura un
// instante: se registra cada render de FamilyManagement para poder verlo.
const renders: Array<{ familyId: string; canArchive: boolean }> = [];

vi.mock('./components/FamilyManagement', () => ({
  FamilyManagement: (props: { familyId: string; canArchive: boolean }) => {
    renders.push({ familyId: props.familyId, canArchive: props.canArchive });
    return <p>gestión de {props.familyId}</p>;
  },
}));
vi.mock('../auth/context/AuthContext', () => ({ useAuth: vi.fn() }));
vi.mock('../../shared/families/familiesDirectory', () => ({
  familiesDirectory: { listFamilies: vi.fn(), listChildren: vi.fn() },
}));
vi.mock('./api/familyService', () => ({ familyService: { createFamily: vi.fn() } }));
vi.mock('./components/ChildGuardians', () => ({ ChildGuardians: () => null }));
vi.mock('./components/AddChildForm', () => ({ AddChildForm: () => null }));
vi.mock('./components/ReceivedInvitations', () => ({ ReceivedInvitations: () => null }));

const listFamilies = vi.mocked(familiesDirectory.listFamilies);
const listChildren = vi.mocked(familiesDirectory.listChildren);

function family(id: string): Family {
  return {
    id,
    name: id,
    status: 'ACTIVE',
    created_at: '2026-10-01T10:00:00Z',
    updated_at: '2026-10-01T10:00:00Z',
    archived_at: null,
  };
}

beforeEach(() => {
  renders.length = 0;
  listFamilies.mockReset();
  listChildren.mockReset();
  vi.mocked(useAuth).mockReturnValue({ session: { id: 'u1', alias: 'ana', user_type: 'ADULT' } } as never);
});

describe('FamilyPage — sin parpadeo de la gestión', () => {
  it('no muestra la gestión hasta que se leyeron los hijos de la familia elegida', async () => {
    listFamilies.mockResolvedValue([family('f1'), family('f2')]);
    let finishChildren!: (children: Child[]) => void;
    listChildren.mockReturnValue(new Promise<Child[]>((resolve) => (finishChildren = resolve)));

    render(<FamilyPage />);
    await screen.findByText('Cargando hijos…');

    expect(renders).toEqual([]);

    await act(async () => {
      finishChildren([{ id: 'c1', alias: 'tomi', user_type: 'CHILD', birth_date: '2018-01-01' }]);
    });

    expect(await screen.findByText('gestión de f1')).toBeTruthy();
    expect(renders.length).toBeGreaterThan(0);
    // Con un hijo cargado, en ningún render pudo ofrecerse archivar.
    expect(renders.every((r) => r.canArchive === false)).toBe(true);
  });
});
