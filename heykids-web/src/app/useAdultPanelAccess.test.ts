import { beforeEach, describe, expect, it, vi } from 'vitest';
import { familiesDirectory } from '../shared/families/familiesDirectory';
import { resolveAdultPanelAccess } from './useAdultPanelAccess';

vi.mock('../shared/families/familiesDirectory', () => ({
  familiesDirectory: { listFamilies: vi.fn(), listChildren: vi.fn(), listGuardians: vi.fn() },
}));

const api = vi.mocked(familiesDirectory);
const family = { id: 'f1', name: 'Familia', status: 'ACTIVE' as const, created_at: '', updated_at: '', archived_at: null };
const child = { id: 'c1', alias: 'gohan', user_type: 'CHILD' as const, birth_date: '' };

beforeEach(() => {
  vi.clearAllMocks();
});

describe('resolveAdultPanelAccess', () => {
  it('un adulto autorizado sin tutela recibe solo chat', async () => {
    api.listFamilies.mockResolvedValue([]);
    expect(await resolveAdultPanelAccess('piccolo')).toBe('chat-only');
    expect(api.listGuardians).not.toHaveBeenCalled();
  });

  it('al obtener tutela activa, pasa al panel parental en la siguiente consulta', async () => {
    api.listFamilies.mockResolvedValue([family]);
    api.listChildren.mockResolvedValue([child]);
    api.listGuardians.mockResolvedValue([{ id: 'g1', guardian: { id: 'piccolo', alias: 'piccolo' },
      role: 'SECONDARY', status: 'ACTIVE', created_at: '' }]);
    expect(await resolveAdultPanelAccess('piccolo')).toBe('guardian');
  });

  it('la membresía familiar sin tutela activa no concede controles parentales', async () => {
    api.listFamilies.mockResolvedValue([family]);
    api.listChildren.mockResolvedValue([child]);
    api.listGuardians.mockResolvedValue([{ id: 'g1', guardian: { id: 'piccolo', alias: 'piccolo' },
      role: 'SECONDARY', status: 'REVOKED', created_at: '' }]);
    expect(await resolveAdultPanelAccess('piccolo')).toBe('chat-only');
  });

  it('una familia vacía no convierte a un adulto autorizado en tutor', async () => {
    api.listFamilies.mockResolvedValue([family]);
    api.listChildren.mockResolvedValue([]);
    expect(await resolveAdultPanelAccess('piccolo')).toBe('chat-only');
    expect(api.listGuardians).not.toHaveBeenCalled();
  });
});
