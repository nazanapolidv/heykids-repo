import * as Crypto from 'expo-crypto';

// El backend identifica cada envío por (sender, client_message_id). Reintentar
// con el MISMO id y el mismo texto es un replay: devuelve el resultado que ya
// tenía (el mensaje, o de nuevo el bloqueo) sin registrar nada nuevo. Con un id
// NUEVO es otro intento, aunque el texto sea idéntico.
//
// Eso importa sobre todo cuando Moderation bloquea (docs/m5-moderation.md
// §15.2): cada intento bloqueado con id nuevo es una decisión más, y con dos en
// 24 h Risk escala y les llega una alerta a los tutores (medido contra el
// backend). Si cada toque de "Enviar" estrenara id, tocar dos veces el mismo
// mensaje bloqueado alcanzaría para disparar una alerta de reincidencia.
//
// Regla, igual que en el Web: mientras el texto de esa conversación no cambie,
// se reusa el id. Un texto distinto necesita uno nuevo (si no, el backend
// responde 409 idempotency_conflict).

export interface SendAttempt {
  conversationId: string;
  body: string;
  clientMessageId: string;
}

export function sendAttemptFor(previous: SendAttempt | null, conversationId: string, body: string): SendAttempt {
  if (previous && previous.conversationId === conversationId && previous.body === body) return previous;
  return { conversationId, body, clientMessageId: Crypto.randomUUID() };
}
