import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { ApiError } from '../../../shared/api/apiClient';
import { describeError } from '../../../shared/api/describeError';
import { alertsService } from '../api/alertsService';
import type { AlertPage, AlertSummary } from '../types';

// Bandeja de alertas del tutor (M7), compartida por la pantalla de Alertas, el
// aviso "Nuevo" del menú y el tile del Resumen: una sola lista, un solo
// polling, y marcar una alerta como leída se ve en los tres al instante.
//
// Se monta una vez por sesión (ver app/DashboardShell.tsx, con key = id del
// tutor), así que al cerrar sesión o entrar con otro usuario el estado se
// descarta entero. Nada de esto se guarda en el navegador: son datos sensibles
// y el backend los sirve con no-store. Las respuestas que llegan después de
// que la sesión terminó se ignoran (ver `generation`).
//
// Que haya una alerta acá NO significa que alguien haya intervenido ni que el
// aviso haya llegado a otro tutor: solo que el backend la registró y este
// tutor tiene permiso para verla.

const PAGE_SIZE = 20;
const REFRESH_INTERVAL_MS = 30_000;

// La lista y el offset de la próxima página van juntos: cualquier cambio de
// una implica revisar la otra.
interface ListState {
  // Más recientes primero.
  alerts: AlertSummary[];
  // null cuando no hay más páginas por cargar.
  nextOffset: number | null;
}

interface AlertsContextValue {
  alerts: AlertSummary[];
  isLoading: boolean;
  loadError: string | null;
  hasMore: boolean;
  isLoadingMore: boolean;
  moreError: string | null;
  // Sin leer entre las alertas cargadas; si hasMore, es un piso.
  unreadCount: number;
  reload: () => Promise<void>;
  loadMore: () => Promise<void>;
  // Falla con el error original (ApiError) para que quien la dispara lo muestre.
  markRead: (alertId: string) => Promise<void>;
}

const AlertsContext = createContext<AlertsContextValue | undefined>(undefined);

function newestFirst(a: AlertSummary, b: AlertSummary): number {
  const byEvent = Date.parse(b.event_at) - Date.parse(a.event_at);
  return byEvent !== 0 ? byEvent : b.alert_id.localeCompare(a.alert_id);
}

// El listado no es un snapshot: entre una página y otra pueden llegar alertas
// nuevas y correr el offset, así que se reconcilia por alert_id.
function mergeAlerts(current: AlertSummary[], incoming: AlertSummary[]): AlertSummary[] {
  const byId = new Map(current.map((alert) => [alert.alert_id, alert]));
  for (const alert of incoming) byId.set(alert.alert_id, alert);
  return Array.from(byId.values()).sort(newestFirst);
}

// Integra el refresco silencioso de la primera página en lo que ya hay cargado.
function applyHead(prev: ListState, head: AlertPage): ListState {
  const known = new Set(prev.alerts.map((alert) => alert.alert_id));
  const wholePageIsNew = head.results.length > 0 && head.results.every((alert) => !known.has(alert.alert_id));

  // Una primera página entera de alertas desconocidas, con más detrás, significa
  // que pudo llegar más de una página entre dos refrescos: puede haber un hueco
  // entre lo nuevo y lo ya cargado. Se vuelve a empezar desde lo más reciente.
  if (prev.alerts.length > 0 && wholePageIsNew && head.next_offset !== null) {
    return { alerts: [...head.results].sort(newestFirst), nextOffset: head.next_offset };
  }

  // Caso normal: la primera página se solapa con lo cargado, no hay huecos.
  // El offset de "cargar más" no cambia: lo ya cargado sigue siendo lo que era
  // (si estaba todo cargado, no hay nada más para ofrecer; si no, se continúa
  // desde donde se estaba y lo repetido se descarta por id).
  return { alerts: mergeAlerts(prev.alerts, head.results), nextOffset: prev.nextOffset };
}

export function AlertsProvider({ children }: { children: ReactNode }) {
  const [list, setList] = useState<ListState>({ alerts: [], nextOffset: null });
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);

  // Se incrementa cuando el provider se desmonta: toda respuesta que vuelva de
  // un request anterior ve otro valor y se descarta en vez de repoblar la
  // pantalla (sesión cerrada, otro usuario).
  const generation = useRef(0);
  // Evita refrescos solapados: si uno tarda más que el intervalo, una respuesta
  // vieja podría aplicarse después de una nueva y pisar, por ejemplo, una
  // lectura ya registrada con un read_at desactualizado.
  const isRefreshing = useRef(false);

  const reload = useCallback(async () => {
    const current = generation.current;
    setIsLoading(true);
    setLoadError(null);
    try {
      const page = await alertsService.list({ limit: PAGE_SIZE });
      if (current !== generation.current) return;
      setList({ alerts: [...page.results].sort(newestFirst), nextOffset: page.next_offset });
    } catch (error) {
      if (current === generation.current) setLoadError(describeError(error));
    } finally {
      if (current === generation.current) setIsLoading(false);
    }
  }, []);

  // Refresco silencioso de la primera página (alertas nuevas, lecturas hechas
  // desde otro dispositivo). Un fallo no muestra nada: se reintenta en el
  // próximo ciclo y la lista que ya hay sigue siendo válida.
  const refreshHead = useCallback(async () => {
    if (isRefreshing.current) return;
    isRefreshing.current = true;
    const current = generation.current;
    try {
      const head = await alertsService.list({ limit: PAGE_SIZE });
      if (current !== generation.current) return;
      setList((prev) => applyHead(prev, head));
    } catch {
      // Silencioso a propósito.
    } finally {
      isRefreshing.current = false;
    }
  }, []);

  useEffect(() => {
    reload();

    function refreshIfVisible() {
      if (!document.hidden) refreshHead();
    }

    const timer = setInterval(refreshIfVisible, REFRESH_INTERVAL_MS);
    document.addEventListener('visibilitychange', refreshIfVisible);

    return () => {
      generation.current += 1;
      clearInterval(timer);
      document.removeEventListener('visibilitychange', refreshIfVisible);
    };
  }, [reload, refreshHead]);

  const { nextOffset } = list;

  const loadMore = useCallback(async () => {
    if (nextOffset === null) return;
    const current = generation.current;
    setMoreError(null);
    setIsLoadingMore(true);
    try {
      const page = await alertsService.list({ limit: PAGE_SIZE, offset: nextOffset });
      if (current !== generation.current) return;
      setList((prev) => ({ alerts: mergeAlerts(prev.alerts, page.results), nextOffset: page.next_offset }));
    } catch (error) {
      if (current === generation.current) setMoreError(describeError(error));
    } finally {
      if (current === generation.current) setIsLoadingMore(false);
    }
  }, [nextOffset]);

  const markRead = useCallback(async (alertId: string) => {
    const current = generation.current;
    try {
      const updated = await alertsService.markRead(alertId);
      if (current !== generation.current) return;
      setList((prev) => ({
        ...prev,
        alerts: prev.alerts.map((alert) => (alert.alert_id === updated.alert_id ? updated : alert)),
      }));
    } catch (error) {
      // 404 opaco: el tutor ya no tiene acceso a esta alerta (por ejemplo,
      // perdió la tutela). No corresponde seguir mostrándola.
      if (error instanceof ApiError && error.status === 404 && current === generation.current) {
        setList((prev) => ({ ...prev, alerts: prev.alerts.filter((alert) => alert.alert_id !== alertId) }));
      }
      throw error;
    }
  }, []);

  const value = useMemo<AlertsContextValue>(
    () => ({
      alerts: list.alerts,
      isLoading,
      loadError,
      hasMore: list.nextOffset !== null,
      isLoadingMore,
      moreError,
      unreadCount: list.alerts.filter((alert) => alert.read_at === null).length,
      reload,
      loadMore,
      markRead,
    }),
    [list, isLoading, loadError, isLoadingMore, moreError, reload, loadMore, markRead],
  );

  return <AlertsContext.Provider value={value}>{children}</AlertsContext.Provider>;
}

export function useAlerts() {
  const ctx = useContext(AlertsContext);
  if (!ctx) {
    throw new Error('useAlerts debe usarse dentro de <AlertsProvider>');
  }
  return ctx;
}
