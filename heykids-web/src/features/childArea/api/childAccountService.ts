import { apiClient } from '../../../shared/api/apiClient';

// Cambio de PIN del chico (accounts, M1). Responde 204. Los errores vienen por
// campo (current_pin, new_pin) o en non_field_errors cuando la credencial quedó
// bloqueada por intentos fallidos.
export const childAccountService = {
  changePin: (currentPin: string, newPin: string) =>
    apiClient.post<void>('/v1/accounts/children/change-pin/', { current_pin: currentPin, new_pin: newPin }),
};
