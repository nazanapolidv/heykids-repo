import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cachedRead, clearReadCache } from './readCache';

beforeEach(() => {
  clearReadCache();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('cachedRead', () => {
  it('comparte un solo request entre pedidos simultáneos de la misma clave', async () => {
    const load = vi.fn(async () => 'datos');

    const [a, b] = await Promise.all([cachedRead('k', load), cachedRead('k', load)]);

    expect(load).toHaveBeenCalledTimes(1);
    expect(a).toBe('datos');
    expect(b).toBe('datos');
  });

  it('no repite la lectura mientras el resultado sigue vigente', async () => {
    const load = vi.fn(async () => 1);

    await cachedRead('k', load);
    await cachedRead('k', load);

    expect(load).toHaveBeenCalledTimes(1);
  });

  it('claves distintas no se pisan', async () => {
    const a = await cachedRead('a', async () => 'A');
    const b = await cachedRead('b', async () => 'B');

    expect(a).toBe('A');
    expect(b).toBe('B');
  });

  it('vuelve a leer después de los 30 segundos', async () => {
    vi.useFakeTimers();
    const load = vi.fn(async () => 'x');

    await cachedRead('k', load);
    vi.advanceTimersByTime(29_999);
    await cachedRead('k', load);
    expect(load).toHaveBeenCalledTimes(1);

    vi.advanceTimersByTime(2);
    await cachedRead('k', load);
    expect(load).toHaveBeenCalledTimes(2);
  });

  it('un fallo no se guarda: el siguiente pedido reintenta', async () => {
    const load = vi.fn().mockRejectedValueOnce(new Error('429')).mockResolvedValueOnce('ok');

    await expect(cachedRead('k', load)).rejects.toThrow('429');
    await expect(cachedRead('k', load)).resolves.toBe('ok');

    expect(load).toHaveBeenCalledTimes(2);
  });

  it('clearReadCache obliga a leer de nuevo', async () => {
    const load = vi.fn(async () => 1);

    await cachedRead('k', load);
    clearReadCache();
    await cachedRead('k', load);

    expect(load).toHaveBeenCalledTimes(2);
  });

  it('el fallo de una lectura vieja no borra la entrada nueva de la misma clave', async () => {
    let rejectOld!: (reason: Error) => void;
    const old = new Promise<string>((_, reject) => {
      rejectOld = reject;
    });
    const pending = cachedRead('k', () => old);
    pending.catch(() => {});

    clearReadCache();
    await cachedRead('k', async () => 'nueva');
    rejectOld(new Error('tarde'));
    await pending.catch(() => {});

    const load = vi.fn(async () => 'otra');
    await expect(cachedRead('k', load)).resolves.toBe('nueva');
    expect(load).not.toHaveBeenCalled();
  });
});
