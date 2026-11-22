import React from 'react';
import { act, create, type ReactTestRenderer } from 'react-test-renderer';

import type { Child } from '@/shared/families/types';

import { useRequestedChild } from '../useRequestedChild';

// Router de mentira: la prueba decide con qué parámetro se abre la pantalla y
// ve cuándo se limpia.
let mockParams: { childId?: string; conversationId?: string } = {};
const mockSetParams = jest.fn((next: { childId?: string; conversationId?: string }) => {
  mockParams = { ...mockParams, ...next };
});

jest.mock('expo-router', () => ({
  useLocalSearchParams: () => mockParams,
  useRouter: () => ({ setParams: mockSetParams }),
}));

function child(id: string, alias: string): Child {
  return { id, alias } as Child;
}

const KIDS = [child('kid-1', 'sofi.rios'), child('kid-2', 'tomi.rios')];

let result: ReturnType<typeof useRequestedChild>;
let renderer: ReactTestRenderer | null = null;

type Select = (childId: string, conversationId: string | null) => void;

function Probe({ kids, isLoading, select }: { kids: Child[]; isLoading: boolean; select: Select }) {
  result = useRequestedChild(kids, isLoading, select);
  return null;
}

async function mount(props: { kids: Child[]; isLoading: boolean; select: Select }) {
  await act(async () => {
    renderer = create(<Probe {...props} />);
  });
}

async function update(props: { kids: Child[]; isLoading: boolean; select: Select }) {
  await act(async () => {
    renderer?.update(<Probe {...props} />);
  });
}

beforeEach(() => {
  mockParams = {};
  mockSetParams.mockClear();
});

afterEach(() => {
  act(() => renderer?.unmount());
  renderer = null;
});

describe('useRequestedChild', () => {
  it('al llegar desde una alerta pide ese hijo y esa conversación, y limpia los parámetros', async () => {
    mockParams = { childId: 'kid-2', conversationId: 'conv-9' };
    const select = jest.fn();
    await mount({ kids: KIDS, isLoading: false, select });

    expect(select).toHaveBeenCalledTimes(1);
    expect(select).toHaveBeenCalledWith('kid-2', 'conv-9');
    expect(result.notFound).toBe(false);
    expect(mockSetParams).toHaveBeenCalledWith({ childId: undefined, conversationId: undefined });
  });

  it('espera a que carguen los hijos antes de elegir', async () => {
    mockParams = { childId: 'kid-2' };
    const select = jest.fn();
    await mount({ kids: [], isLoading: true, select });
    expect(select).not.toHaveBeenCalled();
    expect(mockSetParams).not.toHaveBeenCalled();

    await update({ kids: KIDS, isLoading: false, select });
    expect(select).toHaveBeenCalledWith('kid-2', null);
  });

  it('si ese hijo ya no está a cargo del tutor, no elige otro en silencio: avisa', async () => {
    mockParams = { childId: 'kid-perdido' };
    const select = jest.fn();
    await mount({ kids: KIDS, isLoading: false, select });

    expect(select).not.toHaveBeenCalled();
    expect(result.notFound).toBe(true);
    expect(mockSetParams).toHaveBeenCalledWith({ childId: undefined, conversationId: undefined });

    await act(async () => result.clearNotFound());
    expect(result.notFound).toBe(false);
  });

  it('sin parámetro (entrada normal a Supervisión) no hace nada', async () => {
    const select = jest.fn();
    await mount({ kids: KIDS, isLoading: false, select });

    expect(select).not.toHaveBeenCalled();
    expect(result.notFound).toBe(false);
    expect(mockSetParams).not.toHaveBeenCalled();
  });
});
