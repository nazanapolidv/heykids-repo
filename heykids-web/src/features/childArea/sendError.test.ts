import { describe, expect, it } from 'vitest';
import { ApiError } from '../../shared/api/apiClient';
import { BLOCKED_HELP_HINT, describeSendError } from './sendError';

const BLOCKED = new ApiError(422, 'El mensaje no se envió por las reglas de seguridad del chat.', {
  error: { code: 'message_blocked', detail: 'El mensaje no se envió por las reglas de seguridad del chat.' },
});

describe('describeSendError', () => {
  it('un mensaje bloqueado en un chat con otro chico muestra el motivo y orienta a escribirle a un tutor', () => {
    expect(describeSendError(BLOCKED, 'child')).toEqual({
      message: 'El mensaje no se envió por las reglas de seguridad del chat.',
      hint: BLOCKED_HELP_HINT,
    });
  });

  it('nunca afirma que se avisó a alguien (el backend no lo informa)', () => {
    expect(BLOCKED_HELP_HINT).not.toMatch(/avis|notific|alert/i);
  });

  it('en el chat con un tutor no suma la orientación: ya le está escribiendo a uno', () => {
    expect(describeSendError(BLOCKED, 'adult').hint).toBeNull();
  });

  it('otro error del backend se muestra tal cual, sin orientación', () => {
    const error = new ApiError(403, 'La comunicación no está habilitada.', { error: { code: 'communication_unavailable' } });
    expect(describeSendError(error, 'child')).toEqual({ message: 'La comunicación no está habilitada.', hint: null });
  });

  it('sin respuesta del servidor muestra el error de conexión', () => {
    expect(describeSendError(new TypeError('Failed to fetch'), 'child')).toEqual({
      message: 'No pudimos conectar con el servidor.',
      hint: null,
    });
  });
});
