import React from 'react';
import { act, create, type ReactTestRenderer } from 'react-test-renderer';

import { useSupervisionNoticeSeen } from '../useSupervisionNoticeSeen';

// Almacenamiento de mentira en memoria: así se ve qué queda guardado y se
// puede simular que el dispositivo falla al leer.
const mockStore = new Map<string, string>();
let mockFailReads = false;

jest.mock('@/shared/storage/secureStorage', () => ({
  secureStorage: {
    getItem: jest.fn(async (key: string) => {
      if (mockFailReads) throw new Error('keystore no disponible');
      return mockStore.get(key) ?? null;
    }),
    setItem: jest.fn(async (key: string, value: string) => {
      mockStore.set(key, value);
    }),
    deleteItem: jest.fn(async (key: string) => {
      mockStore.delete(key);
    }),
  },
}));

type HookResult = ReturnType<typeof useSupervisionNoticeSeen>;
let current: HookResult;
let renderer: ReactTestRenderer | null = null;

function Probe({ userId }: { userId: string | undefined }) {
  current = useSupervisionNoticeSeen(userId);
  return null;
}

async function mount(userId: string | undefined) {
  await act(async () => {
    renderer = create(<Probe userId={userId} />);
  });
}

beforeEach(() => {
  mockStore.clear();
  mockFailReads = false;
});

afterEach(() => {
  act(() => renderer?.unmount());
  renderer = null;
});

describe('useSupervisionNoticeSeen', () => {
  it('la primera vez que entra un chico, el aviso se muestra', async () => {
    await mount('kid-1');

    expect(current.shouldShow).toBe(true);
  });

  it('después de «Entendido» no vuelve a salir, tampoco al entrar de nuevo', async () => {
    await mount('kid-1');
    await act(async () => current.markSeen());
    expect(current.shouldShow).toBe(false);

    act(() => renderer?.unmount());
    await mount('kid-1');
    expect(current.shouldShow).toBe(false);
  });

  it('se recuerda por chico: otro chico en el mismo teléfono lo ve igual', async () => {
    await mount('kid-1');
    await act(async () => current.markSeen());
    act(() => renderer?.unmount());

    await mount('kid-2');
    expect(current.shouldShow).toBe(true);
  });

  it('sin sesión todavía no muestra nada', async () => {
    await mount(undefined);

    expect(current.shouldShow).toBe(false);
  });

  it('si no se puede leer lo guardado, lo muestra (mejor repetir que no avisar)', async () => {
    mockFailReads = true;
    await mount('kid-1');

    expect(current.shouldShow).toBe(true);
  });
});
