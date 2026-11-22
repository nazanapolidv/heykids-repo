import type { ReactNode } from 'react';
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../../shared/api/apiClient';
import { alertsService } from '../api/alertsService';
import type { AlertPage, AlertSummary } from '../types';
import { AlertsProvider, useAlerts } from './AlertsContext';

vi.mock('../api/alertsService', () => ({
  alertsService: { list: vi.fn(), markRead: vi.fn() },
}));

const list = vi.mocked(alertsService.list);
const markReadApi = vi.mocked(alertsService.markRead);

function alert(id: string, eventAt: string, readAt: string | null = null): AlertSummary {
  return {
    alert_id: id,
    subject_child_id: 'child-1',
    conversation_id: 'conv-1',
    event_at: eventAt,
    granted_at: eventAt,
    read_at: readAt,
  };
}

const OLD = alert('a-old', '2026-10-01T10:00:00Z');
const MID = alert('a-mid', '2026-10-05T10:00:00Z', '2026-10-06T10:00:00Z');
const NEW = alert('a-new', '2026-10-09T10:00:00Z');

function page(results: AlertSummary[], nextOffset: number | null = null): AlertPage {
  return { results, next_offset: nextOffset };
}

function wrapper({ children }: { children: ReactNode }) {
  return <AlertsProvider>{children}</AlertsProvider>;
}

// Monta el provider y espera a que termine la carga inicial.
async function mount() {
  const hook = renderHook(() => useAlerts(), { wrapper });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
  return hook;
}

async function tick(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

function setHidden(hidden: boolean) {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
}

beforeEach(() => {
  vi.useFakeTimers();
  list.mockReset();
  markReadApi.mockReset();
});

afterEach(() => {
  setHidden(false);
  vi.useRealTimers();
});

describe('AlertsProvider', () => {
  describe('carga inicial', () => {
    it('muestra las alertas más recientes primero y cuenta las sin leer', async () => {
      list.mockResolvedValue(page([OLD, NEW, MID]));

      const { result } = await mount();

      expect(result.current.alerts.map((a) => a.alert_id)).toEqual(['a-new', 'a-mid', 'a-old']);
      expect(result.current.unreadCount).toBe(2);
      expect(result.current.isLoading).toBe(false);
      expect(result.current.loadError).toBeNull();
      expect(result.current.hasMore).toBe(false);
      expect(list).toHaveBeenCalledWith({ limit: 20 });
    });

    it('hasMore refleja next_offset', async () => {
      list.mockResolvedValue(page([NEW], 20));

      const { result } = await mount();

      expect(result.current.hasMore).toBe(true);
    });

    it('si falla la carga muestra el error y reload se recupera', async () => {
      list.mockRejectedValueOnce(new ApiError(500, 'Error del servidor.'));
      list.mockResolvedValueOnce(page([NEW]));

      const { result } = await mount();
      expect(result.current.loadError).toBe('Error del servidor.');
      expect(result.current.alerts).toEqual([]);

      await act(() => result.current.reload());

      expect(result.current.loadError).toBeNull();
      expect(result.current.alerts).toHaveLength(1);
    });

    it('sin red muestra el mensaje de conexión', async () => {
      list.mockRejectedValue(new TypeError('Failed to fetch'));

      const { result } = await mount();

      expect(result.current.loadError).toBe('No pudimos conectar con el servidor.');
    });
  });

  describe('cargar más', () => {
    it('pide desde next_offset, junta sin duplicar y reordena', async () => {
      list.mockResolvedValueOnce(page([NEW, MID], 2));
      const { result } = await mount();

      list.mockResolvedValueOnce(page([MID, OLD], null));
      await act(() => result.current.loadMore());

      expect(list).toHaveBeenLastCalledWith({ limit: 20, offset: 2 });
      expect(result.current.alerts.map((a) => a.alert_id)).toEqual(['a-new', 'a-mid', 'a-old']);
      expect(result.current.hasMore).toBe(false);
    });

    it('si falla deja lo cargado y expone moreError', async () => {
      list.mockResolvedValueOnce(page([NEW], 1));
      const { result } = await mount();

      list.mockRejectedValueOnce(new ApiError(429, 'Demasiadas solicitudes.'));
      await act(() => result.current.loadMore());

      expect(result.current.moreError).toBe('Demasiadas solicitudes.');
      expect(result.current.alerts).toHaveLength(1);
      expect(result.current.hasMore).toBe(true);
      expect(result.current.isLoadingMore).toBe(false);
    });

    it('sin más páginas no hace ningún pedido', async () => {
      list.mockResolvedValue(page([NEW], null));
      const { result } = await mount();
      list.mockClear();

      await act(() => result.current.loadMore());

      expect(list).not.toHaveBeenCalled();
    });
  });

  describe('markRead', () => {
    it('reemplaza la alerta por la versión leída y baja el contador', async () => {
      list.mockResolvedValue(page([NEW, OLD]));
      const { result } = await mount();
      expect(result.current.unreadCount).toBe(2);

      markReadApi.mockResolvedValue({ ...NEW, read_at: '2026-10-10T08:00:00Z' });
      await act(() => result.current.markRead('a-new'));

      expect(markReadApi).toHaveBeenCalledWith('a-new');
      expect(result.current.alerts.find((a) => a.alert_id === 'a-new')?.read_at).toBe('2026-10-10T08:00:00Z');
      expect(result.current.unreadCount).toBe(1);
    });

    it('un 404 (ya no tiene acceso) saca la alerta de la lista y relanza el error', async () => {
      list.mockResolvedValue(page([NEW, OLD]));
      const { result } = await mount();

      markReadApi.mockRejectedValue(new ApiError(404, 'No encontrada.'));
      await act(async () => {
        await expect(result.current.markRead('a-new')).rejects.toMatchObject({ status: 404 });
      });

      expect(result.current.alerts.map((a) => a.alert_id)).toEqual(['a-old']);
    });

    it('cualquier otro error relanza y deja la alerta como estaba', async () => {
      list.mockResolvedValue(page([NEW]));
      const { result } = await mount();

      markReadApi.mockRejectedValue(new ApiError(500, 'Error.'));
      await act(async () => {
        await expect(result.current.markRead('a-new')).rejects.toMatchObject({ status: 500 });
      });

      expect(result.current.alerts).toHaveLength(1);
      expect(result.current.unreadCount).toBe(1);
    });
  });

  describe('refresco cada 30 segundos', () => {
    it('trae las alertas nuevas sin mostrar carga ni perder lo ya cargado', async () => {
      list.mockResolvedValueOnce(page([MID, OLD]));
      const { result } = await mount();

      list.mockResolvedValueOnce(page([NEW, MID, OLD]));
      await tick(30_000);

      expect(result.current.alerts.map((a) => a.alert_id)).toEqual(['a-new', 'a-mid', 'a-old']);
      expect(result.current.isLoading).toBe(false);
    });

    it('un refresco que falla no muestra error ni borra la lista', async () => {
      list.mockResolvedValueOnce(page([NEW]));
      const { result } = await mount();

      list.mockRejectedValueOnce(new ApiError(500, 'Error.'));
      await tick(30_000);

      expect(result.current.loadError).toBeNull();
      expect(result.current.alerts).toHaveLength(1);
    });

    it('con la pestaña oculta no consulta', async () => {
      list.mockResolvedValue(page([NEW]));
      await mount();
      list.mockClear();

      setHidden(true);
      await tick(90_000);

      expect(list).not.toHaveBeenCalled();
    });

    it('al volver a la pestaña refresca enseguida', async () => {
      list.mockResolvedValue(page([NEW]));
      await mount();
      list.mockClear();

      await act(async () => {
        document.dispatchEvent(new Event('visibilitychange'));
        await vi.advanceTimersByTimeAsync(0);
      });

      expect(list).toHaveBeenCalledTimes(1);
    });

    it('no solapa refrescos: si uno sigue en curso, el siguiente ciclo no dispara otro', async () => {
      list.mockResolvedValueOnce(page([NEW]));
      await mount();
      list.mockClear();

      let finish!: (value: AlertPage) => void;
      list.mockReturnValueOnce(new Promise<AlertPage>((resolve) => (finish = resolve)));
      await tick(30_000);
      await tick(30_000);
      expect(list).toHaveBeenCalledTimes(1);

      await act(async () => {
        finish(page([NEW]));
      });
    });

    it('una lectura registrada por el tutor no se pisa con un refresco que trae lo mismo sin leer', async () => {
      list.mockResolvedValueOnce(page([NEW]));
      const { result } = await mount();
      markReadApi.mockResolvedValue({ ...NEW, read_at: '2026-10-10T08:00:00Z' });
      await act(() => result.current.markRead('a-new'));

      // El refresco llega con la lectura ya reflejada por el backend.
      list.mockResolvedValueOnce(page([{ ...NEW, read_at: '2026-10-10T08:00:00Z' }]));
      await tick(30_000);

      expect(result.current.unreadCount).toBe(0);
    });

    it('si llega una página entera de alertas desconocidas (pudo haber un hueco) vuelve a empezar desde lo más reciente', async () => {
      const a3 = alert('a3', '2026-10-03T10:00:00Z');
      const a4 = alert('a4', '2026-10-04T10:00:00Z');
      list.mockResolvedValueOnce(page([a3, OLD], 2));
      const { result } = await mount();

      const n1 = alert('n1', '2026-10-20T10:00:00Z');
      const n2 = alert('n2', '2026-10-19T10:00:00Z');
      list.mockResolvedValueOnce(page([n1, n2], 2));
      await tick(30_000);

      expect(result.current.alerts.map((a) => a.alert_id)).toEqual(['n1', 'n2']);
      expect(result.current.hasMore).toBe(true);

      // "Cargar más" continúa desde el nuevo offset, no desde el viejo.
      list.mockResolvedValueOnce(page([a4], null));
      await act(() => result.current.loadMore());
      expect(list).toHaveBeenLastCalledWith({ limit: 20, offset: 2 });
    });
  });

  describe('al desmontar (sesión cerrada)', () => {
    it('corta el refresco', async () => {
      list.mockResolvedValue(page([NEW]));
      const { unmount } = await mount();
      list.mockClear();

      unmount();
      await tick(120_000);

      expect(list).not.toHaveBeenCalled();
    });

    it('una respuesta que llega tarde no hace nada ni rompe', async () => {
      let finish!: (value: AlertPage) => void;
      list.mockReturnValueOnce(new Promise<AlertPage>((resolve) => (finish = resolve)));
      const { unmount } = renderHook(() => useAlerts(), { wrapper });

      unmount();

      await expect(
        act(async () => {
          finish(page([NEW]));
        }),
      ).resolves.not.toThrow();
    });
  });

  it('useAlerts fuera del provider avisa con un error claro', () => {
    expect(() => renderHook(() => useAlerts())).toThrow('useAlerts debe usarse dentro de <AlertsProvider>');
  });
});
