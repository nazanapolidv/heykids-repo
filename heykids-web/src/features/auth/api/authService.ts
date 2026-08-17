import { apiClient } from '../../../shared/api/apiClient';
import type { Session } from '../../../shared/types/user';

// La Web es exclusivamente el Centro de Control Parental: solo hay
// autenticación de adultos (Tutor Principal o Secundario). El login
// infantil (PIN + dispositivo) vive únicamente en Mobile.

export interface AdultLoginPayload {
  email: string;
  password: string;
}

export interface RegisterPrimaryTutorPayload {
  email: string;
  password: string;
  displayName: string;
}

export interface InviteSecondaryTutorPayload {
  email: string;
  childId: string;
}

export const authService = {
  login: (payload: AdultLoginPayload) => apiClient.post<Session>('/auth/adult/login', payload),

  registerPrimaryTutor: (payload: RegisterPrimaryTutorPayload) =>
    apiClient.post<Session>('/auth/adult/register', payload),

  inviteSecondaryTutor: (payload: InviteSecondaryTutorPayload) =>
    apiClient.post<void>('/families/invite-tutor', payload),

  logout: () => apiClient.post<void>('/auth/logout'),

  getSession: () => apiClient.get<Session>('/auth/session'),
};
