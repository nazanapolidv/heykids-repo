import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AppState } from 'react-native';

import { ApiError } from '@/shared/api/apiClient';
import { refreshSession } from '@/shared/api/sessionRefresh';
import { mapMessage, messagingService, type MessageDTO } from '../api/messagingService';
import type { MessageItem } from '../types';
import { getMessagingWsUrl } from './wsUrl';

// Tiempo real de Messaging (docs/m4-messaging.md §12-17). Una conexión por
// sesión: el socket entra al grupo del USUARIO, no de una conversación, así
// que sirve a todas las pantallas. El cliente nunca manda frames (cualquier
// frame de aplicación cierra con 4400); solo escucha.
//
// El realtime es una optimización de latencia, no la fuente de verdad: cada
// vez que el socket queda `ready` (primera vez o reconexión) y cuando la app
// vuelve a primer plano, avisamos a las pantallas para que reconcilien por
// REST contra el cursor que ya tienen.

export type RealtimeStatus = 'connecting' | 'live' | 'offline';

type MessageListener = (message: MessageItem) => void;
type ReadyListener = () => void;

interface RealtimeContextValue {
  status: RealtimeStatus;
  // message.created de cualquier conversación del chico.
  subscribe: (listener: MessageListener) => () => void;
  // connection.ready y vuelta a primer plano: momento de reconciliar por REST.
  onReady: (listener: ReadyListener) => () => void;
}

const noopUnsubscribe = () => () => {};

// Sin provider (p. ej. una pantalla aislada) la app sigue andando por polling.
const RealtimeContext = createContext<RealtimeContextValue>({
  status: 'offline',
  subscribe: noopUnsubscribe,
  onReady: noopUnsubscribe,
});

// Códigos de cierre del consumer (M4 §12).
const CLOSE_AUTH_INVALID = 4401;
const CLOSE_NOT_ALLOWED = 4403;
const CLOSE_RATE_LIMITED = 4429;
const CLOSE_MESSAGE_TOO_BIG = 1009;
const CLOSE_PROTOCOL_VIOLATION = 4400;

const BACKOFF_BASE_MS = 1000;
const BACKOFF_MAX_MS = 15000;
// Un rechazo ANTES de aceptar (ticket inválido, origen no permitido, rate
// limit del handshake) llega como HTTP 403, o sea 1006 en el cliente — no se
// distingue de un corte de red. Si no logramos conectar tras varios intentos,
// espaciar más para no insistir contra algo que no se va a arreglar solo.
const BACKOFF_FAILURES_BEFORE_SLOW = 6;
const BACKOFF_SLOW_MAX_MS = 60000;
const RATE_LIMITED_WAIT_MS = 15000;
// 1009 / 4400 solo ocurren si el cliente manda algo — nunca lo hacemos, así
// que si pasa es un bug: no insistir rápido.
const PROTOCOL_ERROR_WAIT_MS = 30000;

export function MessagingRealtimeProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<RealtimeStatus>('connecting');
  const messageListeners = useRef(new Set<MessageListener>());
  const readyListeners = useRef(new Set<ReadyListener>());

  const subscribe = useCallback((listener: MessageListener) => {
    messageListeners.current.add(listener);
    return () => {
      messageListeners.current.delete(listener);
    };
  }, []);

  const onReady = useCallback((listener: ReadyListener) => {
    readyListeners.current.add(listener);
    return () => {
      readyListeners.current.delete(listener);
    };
  }, []);

  useEffect(() => {
    let disposed = false;
    let socket: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let isOpening = false;
    let attempt = 0;

    const notifyReady = () => readyListeners.current.forEach((listener) => listener());

    const schedule = (delayMs: number) => {
      if (disposed) return;
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        timer = null;
        void connect();
      }, delayMs);
    };

    const backoffDelay = () => {
      const cap = attempt >= BACKOFF_FAILURES_BEFORE_SLOW ? BACKOFF_SLOW_MAX_MS : BACKOFF_MAX_MS;
      const delay = Math.min(BACKOFF_BASE_MS * 2 ** attempt, cap);
      attempt += 1;
      return delay + Math.floor(Math.random() * 400);
    };

    async function connect() {
      if (disposed || isOpening || socket) return;
      isOpening = true;
      setStatus('connecting');

      let ticket: string;
      try {
        ticket = (await messagingService.issueWsTicket()).ticket;
      } catch (err) {
        isOpening = false;
        if (disposed) return;
        setStatus('offline');
        schedule(err instanceof ApiError && err.status === 429 ? RATE_LIMITED_WAIT_MS : backoffDelay());
        return;
      }
      isOpening = false;
      if (disposed) return;

      const ws = new WebSocket(getMessagingWsUrl(), ['heykids.v1', `heykids.ticket.${ticket}`]);
      socket = ws;

      ws.onmessage = (event) => {
        let frame: { type?: string; data?: { message?: MessageDTO } };
        try {
          frame = JSON.parse(String(event.data));
        } catch {
          return;
        }

        if (frame.type === 'connection.ready') {
          attempt = 0;
          setStatus('live');
          notifyReady();
          return;
        }

        if (frame.type === 'message.created' && frame.data?.message) {
          const message = mapMessage(frame.data.message);
          messageListeners.current.forEach((listener) => listener(message));
        }
      };

      ws.onerror = () => {
        // El motivo llega en onclose; acá no hay nada útil que hacer.
      };

      ws.onclose = (event) => {
        if (socket === ws) socket = null;
        if (disposed) return;
        setStatus('offline');

        switch (event.code) {
          case CLOSE_NOT_ALLOWED:
            // No autorizado: reintentar no cambia nada.
            return;
          case CLOSE_AUTH_INVALID:
            // Access vencido o ticket inválido: renovar y pedir un ticket nuevo.
            void refreshSession().then((outcome) => {
              if (disposed || outcome === 'invalid') return;
              schedule(outcome === 'refreshed' ? 300 : backoffDelay());
            });
            return;
          case CLOSE_RATE_LIMITED:
            schedule(RATE_LIMITED_WAIT_MS);
            return;
          case CLOSE_MESSAGE_TOO_BIG:
          case CLOSE_PROTOCOL_VIOLATION:
            schedule(PROTOCOL_ERROR_WAIT_MS);
            return;
          default:
            // 1006 (corte), 1011, 1013 (continuidad) y demás: reconectar.
            schedule(backoffDelay());
        }
      };
    }

    const appStateSubscription = AppState.addEventListener('change', (state) => {
      if (state !== 'active' || disposed) return;
      if (socket) {
        // Estuvo en segundo plano: el socket puede seguir "abierto" sin haber
        // recibido nada — reconciliar por REST igual.
        notifyReady();
        return;
      }
      attempt = 0;
      schedule(0);
    });

    void connect();

    return () => {
      disposed = true;
      if (timer) clearTimeout(timer);
      appStateSubscription.remove();
      if (socket) {
        socket.onclose = null;
        socket.close();
        socket = null;
      }
    };
  }, []);

  const value = useMemo(() => ({ status, subscribe, onReady }), [status, subscribe, onReady]);

  return <RealtimeContext.Provider value={value}>{children}</RealtimeContext.Provider>;
}

export function useMessagingRealtime(): RealtimeContextValue {
  return useContext(RealtimeContext);
}
