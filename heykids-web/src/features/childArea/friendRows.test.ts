import { describe, expect, it } from 'vitest';
import { buildFriendRows } from './friendRows';
import type { ChildContact, ChildConversation } from './types';

function contact(id: string, alias: string, enabled = true): ChildContact {
  return { id, alias, status: 'ACTIVE', communication_enabled: enabled, created_at: '2026-12-01T10:00:00Z' };
}

function conversation(id: string, alias: string, lastMessageAt: string | null, enabled = true): ChildConversation {
  return {
    id,
    counterpart_alias: alias,
    communication_enabled: enabled,
    created_at: '2026-12-01T10:00:00Z',
    last_message_at: lastMessageAt,
  };
}

describe('buildFriendRows', () => {
  it('cruza contacto y chat por alias: queda la relación (para abrir) y el chat (para la actividad)', () => {
    const rows = buildFriendRows([contact('rel-1', 'sofi')], [conversation('conv-1', 'sofi', '2026-12-20T15:00:00Z')]);

    expect(rows).toEqual([
      {
        alias: 'sofi',
        relationshipId: 'rel-1',
        conversationId: 'conv-1',
        communicationEnabled: true,
        lastMessageAt: '2026-12-20T15:00:00Z',
      },
    ]);
  });

  it('un contacto sin chat todavía se puede abrir (por la relación), sin conversación', () => {
    const [row] = buildFriendRows([contact('rel-2', 'juli')], []);

    expect(row.relationshipId).toBe('rel-2');
    expect(row.conversationId).toBeNull();
    expect(row.communicationEnabled).toBe(true);
  });

  it('un chat sin contacto vigente queda para releer, pero sin poder escribir', () => {
    const [row] = buildFriendRows([], [conversation('conv-9', 'examigo', '2026-12-10T09:00:00Z')]);

    expect(row.relationshipId).toBeNull();
    expect(row.conversationId).toBe('conv-9');
    expect(row.communicationEnabled).toBe(false);
  });

  it('si el contacto o el chat tienen la comunicación cortada, no se puede escribir', () => {
    const [blockedChat] = buildFriendRows([contact('rel-3', 'leo')], [conversation('c3', 'leo', null, false)]);
    const [blockedContact] = buildFriendRows([contact('rel-4', 'ana', false)], [conversation('c4', 'ana', null)]);

    expect(blockedChat.communicationEnabled).toBe(false);
    expect(blockedContact.communicationEnabled).toBe(false);
  });

  it('ordena por el último mensaje (más reciente primero) y después los sin mensajes, por alias', () => {
    const rows = buildFriendRows(
      [contact('r1', 'zoe'), contact('r2', 'beto'), contact('r3', 'caro'), contact('r4', 'abi')],
      [conversation('c1', 'caro', '2026-12-19T10:00:00Z'), conversation('c2', 'zoe', '2026-12-20T10:00:00Z')],
    );

    expect(rows.map((r) => r.alias)).toEqual(['zoe', 'caro', 'abi', 'beto']);
  });
});
