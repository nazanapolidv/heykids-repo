import { ApiError } from '@/shared/api/apiClient';

import { BLOCKED_HELP_HINT, describeSendError } from '../sendError';

const BLOCKED_DETAIL = 'El mensaje no se envió por las reglas de seguridad del chat.';
const blocked = () =>
  new ApiError(422, BLOCKED_DETAIL, { error: { code: 'message_blocked', detail: BLOCKED_DETAIL } });

describe('describeSendError', () => {
  it('bloqueado en un chat con otro chico: el texto del backend y la orientación hacia sus tutores', () => {
    expect(describeSendError(blocked(), 'child')).toEqual({ message: BLOCKED_DETAIL, hint: BLOCKED_HELP_HINT });
  });

  it('la orientación no afirma que alguien fue avisado', () => {
    expect(BLOCKED_HELP_HINT).not.toMatch(/avis|notific|alert|sab(e|en)/i);
  });

  it('bloqueado en el chat con un tutor: sin orientación (ya le está escribiendo a uno)', () => {
    expect(describeSendError(blocked(), 'adult')).toEqual({ message: BLOCKED_DETAIL, hint: null });
  });

  it('otro error del backend (409 sin comunicación) muestra su texto, sin orientación', () => {
    const err = new ApiError(409, 'La operación no está disponible actualmente.', {
      error: { code: 'communication_unavailable', detail: 'La operación no está disponible actualmente.' },
    });

    expect(describeSendError(err, 'child')).toEqual({
      message: 'La operación no está disponible actualmente.',
      hint: null,
    });
  });

  it('un 422 que no es de Moderation (validación) no se trata como bloqueo', () => {
    const err = new ApiError(422, 'La solicitud no es válida.', { error: { code: 'invalid_request' } });

    expect(describeSendError(err, 'child').hint).toBeNull();
  });

  it('sin respuesta del servidor: mensaje de conexión', () => {
    expect(describeSendError(new TypeError('Network request failed'), 'child')).toEqual({
      message: 'No pudimos conectar. Probá de nuevo.',
      hint: null,
    });
  });
});
