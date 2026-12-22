import type { ChildContact, ChildConversation } from './types';

// Una fila de "Mis amigos": junta el contacto (para poder abrir un chat nuevo)
// con el chat que ya exista (para la última actividad y el historial).
export interface FriendRow {
  alias: string;
  // Relación de contacto vigente; null si ya no es contacto (queda el historial).
  relationshipId: string | null;
  conversationId: string | null;
  communicationEnabled: boolean;
  lastMessageAt: string | null;
}

// Los chats y los contactos se cruzan por alias (el listado de chats no trae
// el id de la relación). Un chat sin contacto vigente se muestra igual, para
// poder releerlo, pero sin poder escribir. Orden: lo más reciente primero y
// después los que todavía no tienen mensajes, por alias.
export function buildFriendRows(contacts: ChildContact[], conversations: ChildConversation[]): FriendRow[] {
  const byAlias = new Map<string, FriendRow>();

  for (const contact of contacts) {
    byAlias.set(contact.alias, {
      alias: contact.alias,
      relationshipId: contact.id,
      conversationId: null,
      communicationEnabled: contact.communication_enabled,
      lastMessageAt: null,
    });
  }

  for (const conversation of conversations) {
    const existing = byAlias.get(conversation.counterpart_alias);
    if (existing) {
      existing.conversationId = conversation.id;
      existing.lastMessageAt = conversation.last_message_at;
      existing.communicationEnabled = existing.communicationEnabled && conversation.communication_enabled;
    } else {
      byAlias.set(conversation.counterpart_alias, {
        alias: conversation.counterpart_alias,
        relationshipId: null,
        conversationId: conversation.id,
        communicationEnabled: false,
        lastMessageAt: conversation.last_message_at,
      });
    }
  }

  return Array.from(byAlias.values()).sort((a, b) => {
    if (a.lastMessageAt && b.lastMessageAt) return b.lastMessageAt.localeCompare(a.lastMessageAt);
    if (a.lastMessageAt) return -1;
    if (b.lastMessageAt) return 1;
    return a.alias.localeCompare(b.alias);
  });
}
