import { API_BASE_URL } from '@/shared/api/config';

// El WebSocket de Messaging vive en la RAÍZ del host (`/ws/v1/messaging/`),
// no bajo `/api` — está enchufado directo al router ASGI. Por defecto se
// deriva de la URL de la API (http→ws, https→wss). EXPO_PUBLIC_WS_BASE_URL
// permite apuntarlo a otro host/puerto en desarrollo.
export function getMessagingWsUrl(): string {
  const override = process.env.EXPO_PUBLIC_WS_BASE_URL;
  const base = override ?? API_BASE_URL.replace(/\/api\/?$/, '').replace(/^http/, 'ws');
  return `${base.replace(/\/$/, '')}/ws/v1/messaging/`;
}
