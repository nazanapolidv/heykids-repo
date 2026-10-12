import type { AdultConversationSummary } from './types';

// Qué actividad del chat ya vio el tutor en ESTE navegador. El backend no
// tiene contador de mensajes no leídos, así que "nuevo" significa: hay un
// mensaje posterior a la última vez que este tutor abrió esa conversación acá.
//
// Limitaciones a propósito: no se sincroniza entre navegadores o dispositivos
// y no distingue quién escribió (un mensaje propio enviado desde otro
// navegador también aparece como nuevo hasta abrir la conversación).
//
// La primera vez que un tutor usa este navegador no hay nada guardado: el
// historial existente se toma como visto (baselineSeen) para no marcar como
// nuevo todo lo viejo. Es una comodidad por navegador: se guarda en
// localStorage (por usuario) y, si no está disponible, solo en memoria.

const STORAGE_PREFIX = 'heykids.chat.seen.';

// conversation_id → instante (ms) del último mensaje que el tutor ya vio.
type SeenMap = Record<string, number>;

const memory = new Map<string, SeenMap>();
const listeners = new Set<() => void>();

function storageKey(userId: string) {
  return `${STORAGE_PREFIX}${userId}`;
}

function persist(userId: string, seen: SeenMap) {
  try {
    localStorage.setItem(storageKey(userId), JSON.stringify(seen));
  } catch {
    // Sin almacenamiento (ventana privada, bloqueado): queda en memoria.
  }
}

// null = este usuario nunca guardó nada en este navegador.
export function loadSeen(userId: string): SeenMap | null {
  const cached = memory.get(userId);
  if (cached) return cached;

  try {
    const raw = localStorage.getItem(storageKey(userId));
    if (raw === null) return null;
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed !== 'object' || parsed === null) return null;
    const seen = parsed as SeenMap;
    memory.set(userId, seen);
    return seen;
  } catch {
    return null;
  }
}

function notify() {
  listeners.forEach((listener) => listener());
}

export function subscribeChatSeen(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

// Registra que el tutor vio la conversación hasta ese mensaje. Nunca retrocede.
export function markSeen(userId: string, conversationId: string, lastMessageAt: string) {
  const at = Date.parse(lastMessageAt);
  if (Number.isNaN(at)) return;

  const seen = loadSeen(userId) ?? {};
  if ((seen[conversationId] ?? 0) >= at) return;

  const next = { ...seen, [conversationId]: at };
  memory.set(userId, next);
  persist(userId, next);
  notify();
}

// Primera vez en este navegador: lo que ya existe cuenta como visto.
export function baselineSeen(userId: string, conversations: AdultConversationSummary[]) {
  if (loadSeen(userId) !== null) return;

  const seen: SeenMap = {};
  for (const conversation of conversations) {
    if (conversation.last_message_at) seen[conversation.conversation_id] = Date.parse(conversation.last_message_at);
  }
  memory.set(userId, seen);
  persist(userId, seen);
}

export function hasNewActivity(conversation: AdultConversationSummary, seen: SeenMap | null): boolean {
  if (!conversation.last_message_at || seen === null) return false;
  return Date.parse(conversation.last_message_at) > (seen[conversation.conversation_id] ?? 0);
}
