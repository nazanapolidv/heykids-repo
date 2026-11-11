import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AppState } from 'react-native';

import { ApiError } from '@/shared/api/apiClient';
import { describeError } from '@/shared/api/describeError';

import { alertsService } from '../api/alertsService';
import type { AlertPage, AlertSummary } from '../types';

// Bandeja de alertas del tutor (M7), compartida por la pestaña Alertas y su
// contador: una sola lista y un solo refresco periódico, y marcar una alerta
// como leída se ve en los dos al instante. Misma lógica que el Web
// (heykids-web/src/features/alerts/context/AlertsContext.tsx), con AppState en
// lugar de la visibilidad del documento.
//
// Se monta una vez por sesión de tutor (con key = id del tutor), así que al
// cerrar sesión el estado se descarta entero. Nada de esto se guarda en el
// dispositivo. Las respuestas que llegan después de que la sesión terminó se
// ignoran (ver `generation`).
//
// Que haya una alerta NO significa que alguien haya intervenido ni que el
// aviso haya llegado a otro tutor: solo que el backend la registró y este
// tutor tiene permiso para verla.

const PAGE_SIZE = 20;
const REFRESH_INTERVAL_MS = 30_000;

export interface ListState {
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
  // Falla con el error original para que quien la dispara lo muestre.
  markRead: (alertId: string) => Promise<void>;
}

const AlertsContext = createContext<AlertsContextValue | undefined>(undefined);

function newestFirst(a: AlertSummary, b: AlertSummary): number {
  const byEvent = Date.parse(b.eventAt) - Date.parse(a.eventAt);
  return byEvent !== 0 ? byEvent : b.alertId.localeCompare(a.alertId);
}

// El listado no es un snapshot: entre una página y otra pueden llegar alertas
// nuevas y correr el offset, así que se reconcilia por id.
function mergeAlerts(current: AlertSummary[], incoming: AlertSummary[]): AlertSummary[] {
  const byId = new Map(current.map((alert) => [alert.alertId, alert]));
  for (const alert of incoming) byId.set(alert.alertId, alert);
  return Array.from(byId.values()).sort(newestFirst);
}

// Integra el refresco silencioso de la primera página en lo ya cargado.
export function applyHead(prev: ListState, head: AlertPage): ListState {
  const known = new Set(prev.alerts.map((alert) => alert.alertId));
  const wholePageIsNew = head.results.length > 0 && head.results.every((alert) => !known.has(alert.alertId));

  // Una primera página entera de alertas desconocidas, con más detrás, puede
  // dejar un hueco entre lo nuevo y lo ya cargado: se empieza de nuevo.
  if (prev.alerts.length > 0 && wholePageIsNew && head.nextOffset !== null) {
    return { alerts: [...head.results].sort(newestFirst), nextOffset: head.nextOffset };
  }

  // Caso normal: se solapa con lo cargado. El offset de "cargar más" no cambia.
  return { alerts: mergeAlerts(prev.alerts, head.results), nextOffset: prev.nextOffset };
}

export function AlertsProvider({ children }: { children: ReactNode }) {
  const [list, setList] = useState<ListState>({ alerts: [], nextOffset: null });
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);

  // Cambia al desmontarse: una respuesta de un request anterior ve otro valor y
  // se descarta en vez de repoblar la pantalla (sesión cerrada).
  const generation = useRef(0);
  // Evita refrescos solapados: una respuesta vieja aplicada después de una
  // nueva podría pisar una lectura ya registrada.
  const isRefreshing = useRef(false);
  const isLoadingMoreRef = useRef(false);

  const reload = useCallback(async () => {
    const current = generation.current;
    setIsLoading(true);
    setLoadError(null);
    try {
      const page = await alertsService.list({ limit: PAGE_SIZE });
      if (current !== generation.current) return;
      setList({ alerts: [...page.results].sort(newestFirst), nextOffset: page.nextOffset });
    } catch (error) {
      if (current === generation.current) setLoadError(describeError(error));
    } finally {
      if (current === generation.current) setIsLoading(false);
    }
  }, []);

  // Refresco silencioso de la primera página (alertas nuevas, lecturas hechas
  // desde otro dispositivo). Un fallo no muestra nada: se reintenta después.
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

    // Solo con la app en primer plano: en segundo plano no se consulta nada.
    const timer = setInterval(() => {
      if (AppState.currentState === 'active') refreshHead();
    }, REFRESH_INTERVAL_MS);
    const subscription = AppState.addEventListener('change', (next) => {
      if (next === 'active') refreshHead();
    });

    return () => {
      generation.current += 1;
      clearInterval(timer);
      subscription.remove();
    };
  }, [reload, refreshHead]);

  const { nextOffset } = list;

  const loadMore = useCallback(async () => {
    if (nextOffset === null || isLoadingMoreRef.current) return;
    isLoadingMoreRef.current = true;
    const current = generation.current;
    setMoreError(null);
    setIsLoadingMore(true);
    try {
      const page = await alertsService.list({ limit: PAGE_SIZE, offset: nextOffset });
      if (current !== generation.current) return;
      setList((prev) => ({ alerts: mergeAlerts(prev.alerts, page.results), nextOffset: page.nextOffset }));
    } catch (error) {
      if (current === generation.current) setMoreError(describeError(error));
    } finally {
      isLoadingMoreRef.current = false;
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
        alerts: prev.alerts.map((alert) => (alert.alertId === updated.alertId ? updated : alert)),
      }));
    } catch (error) {
      // 404 opaco: el tutor ya no tiene acceso a esta alerta. No corresponde
      // seguir mostrándola.
      if (error instanceof ApiError && error.status === 404 && current === generation.current) {
        setList((prev) => ({ ...prev, alerts: prev.alerts.filter((alert) => alert.alertId !== alertId) }));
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
      unreadCount: list.alerts.filter((alert) => alert.readAt === null).length,
      reload,
      loadMore,
      markRead,
    }),
    [list, isLoading, loadError, isLoadingMore, moreError, reload, loadMore, markRead]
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
