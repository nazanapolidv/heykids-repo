import { sendAttemptFor } from '../sendAttempt';

describe('sendAttemptFor', () => {
  it('el primer intento estrena un client_message_id', () => {
    const attempt = sendAttemptFor(null, 'c1', 'hola');

    expect(attempt).toMatchObject({ conversationId: 'c1', body: 'hola' });
    expect(attempt.clientMessageId).toMatch(/^[0-9a-f-]{36}$/);
  });

  it('reintentar el mismo texto en la misma conversación reusa el id (replay, no otro intento)', () => {
    const first = sendAttemptFor(null, 'c1', 'te voy a pegar');

    expect(sendAttemptFor(first, 'c1', 'te voy a pegar').clientMessageId).toBe(first.clientMessageId);
  });

  it('un texto distinto necesita un id nuevo (si no, el backend responde idempotency_conflict)', () => {
    const first = sendAttemptFor(null, 'c1', 'hola');

    expect(sendAttemptFor(first, 'c1', 'hola!').clientMessageId).not.toBe(first.clientMessageId);
  });

  it('el mismo texto en otra conversación es otro intento', () => {
    const first = sendAttemptFor(null, 'c1', 'hola');

    expect(sendAttemptFor(first, 'c2', 'hola').clientMessageId).not.toBe(first.clientMessageId);
  });
});
