import { renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../api/apiClient';
import { familiesDirectory } from './familiesDirectory';
import type { Child, Family } from './types';
import { useChildDirectory } from './useChildDirectory';

vi.mock('./familiesDirectory', () => ({
  familiesDirectory: { listFamilies: vi.fn(), listChildren: vi.fn() },
}));

const directory = vi.mocked(familiesDirectory);

function family(id: string): Family {
  return { id, name: id, status: 'ACTIVE', created_at: '', updated_at: '', archived_at: null };
}

function child(id: string, alias: string): Child {
  return { id, alias, user_type: 'CHILD', birth_date: '2018-01-01' };
}

beforeEach(() => {
  directory.listFamilies.mockResolvedValue([]);
  directory.listChildren.mockResolvedValue([]);
});

describe('useChildDirectory', () => {
  it('arranca cargando y sin hijos', () => {
    const { result } = renderHook(() => useChildDirectory());

    expect(result.current.isLoading).toBe(true);
    expect(result.current.children).toEqual([]);
    expect(result.current.familyIdByChild).toEqual({});
    expect(result.current.error).toBeNull();
  });

  it('junta los hijos de todas las familias, en orden', async () => {
    directory.listFamilies.mockResolvedValue([family('f1'), family('f2')]);
    directory.listChildren.mockImplementation(async (familyId) =>
      familyId === 'f1' ? [child('c1', 'ana'), child('c2', 'beto')] : [child('c3', 'cami')],
    );

    const { result } = renderHook(() => useChildDirectory());
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.children.map((c) => c.alias)).toEqual(['ana', 'beto', 'cami']);
  });

  it('familyIdByChild dice la familia REAL de cada hijo (no la de otra)', async () => {
    directory.listFamilies.mockResolvedValue([family('f1'), family('f2'), family('f3')]);
    directory.listChildren.mockImplementation(async (familyId) => {
      if (familyId === 'f1') return [child('c1', 'ana'), child('c2', 'beto')];
      if (familyId === 'f2') return []; // una familia sin hijos no desplaza a las siguientes
      return [child('c3', 'cami')];
    });

    const { result } = renderHook(() => useChildDirectory());
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.familyIdByChild).toEqual({ c1: 'f1', c2: 'f1', c3: 'f3' });
  });

  it('sin familias no hay hijos ni mapa, y no es un error', async () => {
    const { result } = renderHook(() => useChildDirectory());
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.children).toEqual([]);
    expect(result.current.familyIdByChild).toEqual({});
    expect(result.current.error).toBeNull();
  });

  it('si falla muestra el error del backend y deja todo vacío', async () => {
    directory.listFamilies.mockRejectedValue(new ApiError(500, 'Falló.'));

    const { result } = renderHook(() => useChildDirectory());
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.error).toBe('Falló.');
    expect(result.current.children).toEqual([]);
    expect(result.current.familyIdByChild).toEqual({});
  });

  it('si falla traer los hijos de UNA familia no muestra una lista parcial', async () => {
    directory.listFamilies.mockResolvedValue([family('f1'), family('f2')]);
    directory.listChildren.mockImplementation(async (familyId) => {
      if (familyId === 'f2') throw new ApiError(500, 'Falló f2.');
      return [child('c1', 'ana')];
    });

    const { result } = renderHook(() => useChildDirectory());
    await waitFor(() => expect(result.current.isLoading).toBe(false));

    expect(result.current.error).toBe('Falló f2.');
    expect(result.current.children).toEqual([]);
    expect(result.current.familyIdByChild).toEqual({});
  });
});
