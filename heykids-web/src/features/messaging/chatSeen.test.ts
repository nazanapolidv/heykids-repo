import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { AdultConversationSummary } from './types';

// chatSeen guarda estado a nivel de módulo (memoria + localStorage), así que
// cada test importa una copia limpia.
async function loadModule() {
  vi.resetModules();
  return import('./chatSeen');
}

function conversation(id: string, lastMessageAt: string | null): AdultConversationSummary {
  return {
    conversation_id: id,
    child_id: `child-${id}`,
    child_alias: `alias-${id}`,
    communication_enabled: true,
    created_at: '2026-10-01T10:00:00Z',
    last_message_at: lastMessageAt,
  };
}

const T1 = '2026-10-10T10:00:00Z';
const T2 = '2026-10-10T11:00:00Z';

beforeEach(() => {
  localStorage.clear();
});

describe('chatSeen', () => {
  describe('baselineSeen', () => {
    it('la primera vez en el navegador toma todo el historial como visto', async () => {
      const { baselineSeen, loadSeen, hasNewActivity } = await loadModule();
      const conversations = [conversation('a', T1), conversation('b', null)];

      expect(loadSeen('u1')).toBeNull();
      baselineSeen('u1', conversations);

      const seen = loadSeen('u1');
      expect(seen).toEqual({ a: Date.parse(T1) });
      expect(conversations.some((c) => hasNewActivity(c, seen))).toBe(false);
    });

    it('no pisa lo ya guardado en visitas posteriores', async () => {
      const { baselineSeen, markSeen, loadSeen } = await loadModule();
      baselineSeen('u1', [conversation('a', T1)]);
      markSeen('u1', 'a', T2);

      baselineSeen('u1', [conversation('a', '2026-10-11T00:00:00Z'), conversation('b', T2)]);

      expect(loadSeen('u1')).toEqual({ a: Date.parse(T2) });
    });
  });

  describe('hasNewActivity', () => {
    it('es true solo si hay un mensaje posterior al último visto', async () => {
      const { hasNewActivity } = await loadModule();
      const seen = { a: Date.parse(T1) };

      expect(hasNewActivity(conversation('a', T2), seen)).toBe(true);
      expect(hasNewActivity(conversation('a', T1), seen)).toBe(false);
    });

    it('una conversación sin ninguna marca y con mensajes cuenta como nueva', async () => {
      const { hasNewActivity } = await loadModule();

      expect(hasNewActivity(conversation('z', T1), {})).toBe(true);
    });

    it('sin mensajes, o sin nada guardado todavía, nunca marca "Nuevo"', async () => {
      const { hasNewActivity } = await loadModule();

      expect(hasNewActivity(conversation('a', null), { a: 1 })).toBe(false);
      expect(hasNewActivity(conversation('a', T1), null)).toBe(false);
    });
  });

  describe('markSeen', () => {
    it('registra el último mensaje visto y avisa a los suscriptores', async () => {
      const { markSeen, loadSeen, subscribeChatSeen } = await loadModule();
      const listener = vi.fn();
      subscribeChatSeen(listener);

      markSeen('u1', 'a', T1);

      expect(loadSeen('u1')).toEqual({ a: Date.parse(T1) });
      expect(listener).toHaveBeenCalledTimes(1);
    });

    it('nunca retrocede y, si no cambia nada, no avisa', async () => {
      const { markSeen, loadSeen, subscribeChatSeen } = await loadModule();
      markSeen('u1', 'a', T2);
      const listener = vi.fn();
      subscribeChatSeen(listener);

      markSeen('u1', 'a', T1);
      markSeen('u1', 'a', T2);

      expect(loadSeen('u1')).toEqual({ a: Date.parse(T2) });
      expect(listener).not.toHaveBeenCalled();
    });

    it('ignora una fecha inválida', async () => {
      const { markSeen, loadSeen } = await loadModule();

      markSeen('u1', 'a', 'no-es-una-fecha');

      expect(loadSeen('u1')).toBeNull();
    });

    it('dejar de estar suscripto corta los avisos', async () => {
      const { markSeen, subscribeChatSeen } = await loadModule();
      const listener = vi.fn();
      const unsubscribe = subscribeChatSeen(listener);
      unsubscribe();

      markSeen('u1', 'a', T1);

      expect(listener).not.toHaveBeenCalled();
    });

    it('cada tutor tiene su propio registro en el mismo navegador', async () => {
      const { markSeen, loadSeen } = await loadModule();

      markSeen('u1', 'a', T1);

      expect(loadSeen('u2')).toBeNull();
    });
  });

  describe('persistencia', () => {
    it('sobrevive a recargar la página (localStorage)', async () => {
      const first = await loadModule();
      first.markSeen('u1', 'a', T1);

      const second = await loadModule();

      expect(second.loadSeen('u1')).toEqual({ a: Date.parse(T1) });
    });

    it('un valor corrupto en localStorage se trata como "nunca guardó nada"', async () => {
      localStorage.setItem('heykids.chat.seen.u1', '{no es json');
      const { loadSeen } = await loadModule();

      expect(loadSeen('u1')).toBeNull();
    });

    it('si localStorage no deja escribir, sigue funcionando en memoria', async () => {
      const { markSeen, loadSeen } = await loadModule();
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
        throw new Error('QuotaExceededError');
      });

      expect(() => markSeen('u1', 'a', T1)).not.toThrow();
      expect(loadSeen('u1')).toEqual({ a: Date.parse(T1) });
    });
  });
});
