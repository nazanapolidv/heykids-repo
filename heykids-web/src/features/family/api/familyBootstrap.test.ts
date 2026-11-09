import { beforeEach, describe, expect, it, vi } from 'vitest';
import { familiesDirectory } from '../../../shared/families/familiesDirectory';
import type { Family } from '../../../shared/families/types';
import { loadOrCreateFamilies } from './familyBootstrap';
import { familyService } from './familyService';

vi.mock('../../../shared/families/familiesDirectory', () => ({
  familiesDirectory: { listFamilies: vi.fn() },
}));
vi.mock('./familyService', () => ({ familyService: { createFamily: vi.fn() } }));

const listFamilies = vi.mocked(familiesDirectory.listFamilies);
const createFamily = vi.mocked(familyService.createFamily);

const ANA = { id: 'u-ana', alias: 'ana' };
const BETO = { id: 'u-beto', alias: 'beto' };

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
  listFamilies.mockReset();
  createFamily.mockReset();
});

describe('loadOrCreateFamilies', () => {
  it('si el tutor ya tiene familias las devuelve y no crea nada', async () => {
    listFamilies.mockResolvedValue([family('f1'), family('f2')]);

    expect(await loadOrCreateFamilies(ANA)).toEqual([family('f1'), family('f2')]);
    expect(createFamily).not.toHaveBeenCalled();
  });

  it('si no tiene ninguna le crea una con su alias y devuelve esa', async () => {
    listFamilies.mockResolvedValue([]);
    createFamily.mockResolvedValue(family('nueva'));

    expect(await loadOrCreateFamilies(ANA)).toEqual([family('nueva')]);
    expect(createFamily).toHaveBeenCalledTimes(1);
    expect(createFamily).toHaveBeenCalledWith({ name: 'Familia de ana' });
  });

  it('dos llamadas a la vez del mismo tutor comparten la operación: una sola familia creada', async () => {
    listFamilies.mockResolvedValue([]);
    createFamily.mockResolvedValue(family('nueva'));

    const [first, second] = await Promise.all([loadOrCreateFamilies(ANA), loadOrCreateFamilies(ANA)]);

    expect(listFamilies).toHaveBeenCalledTimes(1);
    expect(createFamily).toHaveBeenCalledTimes(1);
    expect(first).toEqual([family('nueva')]);
    expect(second).toEqual([family('nueva')]);
  });

  it('no comparte la operación en curso de otro tutor (no devolvería sus familias)', async () => {
    listFamilies.mockResolvedValueOnce([family('de-ana')]).mockResolvedValueOnce([family('de-beto')]);

    const [ana, beto] = await Promise.all([loadOrCreateFamilies(ANA), loadOrCreateFamilies(BETO)]);

    expect(ana).toEqual([family('de-ana')]);
    expect(beto).toEqual([family('de-beto')]);
  });

  it('una vez terminada no queda guardada: la siguiente llamada vuelve a leer', async () => {
    listFamilies.mockResolvedValueOnce([family('f1')]).mockResolvedValueOnce([family('f1'), family('f2')]);

    await loadOrCreateFamilies(ANA);

    expect(await loadOrCreateFamilies(ANA)).toEqual([family('f1'), family('f2')]);
    expect(listFamilies).toHaveBeenCalledTimes(2);
  });

  it('un fallo no queda pegado: se puede reintentar', async () => {
    listFamilies.mockRejectedValueOnce(new Error('sin red')).mockResolvedValueOnce([family('f1')]);

    await expect(loadOrCreateFamilies(ANA)).rejects.toThrow('sin red');

    expect(await loadOrCreateFamilies(ANA)).toEqual([family('f1')]);
  });
});
