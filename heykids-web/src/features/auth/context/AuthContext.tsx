import { createContext, useContext, useState, useCallback, type ReactNode } from 'react';
import type { Session } from '../../../shared/types/user';
import { authService, type RegisterPrimaryTutorPayload } from '../api/authService';
import { MOCK_TUTOR_USER, MOCK_TUTOR_PROFILE, MOCK_GUARDIAN_RELATIONSHIPS } from '../../../shared/mocks/family';

interface AuthContextValue {
  session: Session | null;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  registerPrimaryTutor: (payload: RegisterPrimaryTutorPayload) => Promise<void>;
  logout: () => Promise<void>;
  // Sesión de prueba sin backend, solo para desarrollo local (ver
  // memoria project-backend-state: heykids-backend todavía no expone
  // /auth/*). Nunca se ejecuta fuera de `npm run dev` — ver LoginPage.
  loginAsMockTutor: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const login = useCallback(async (email: string, password: string) => {
    setIsLoading(true);
    try {
      const result = await authService.login({ email, password });
      setSession(result);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const registerPrimaryTutor = useCallback(async (payload: RegisterPrimaryTutorPayload) => {
    setIsLoading(true);
    try {
      const result = await authService.registerPrimaryTutor(payload);
      setSession(result);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const logout = useCallback(async () => {
    await authService.logout();
    setSession(null);
  }, []);

  const loginAsMockTutor = useCallback(() => {
    if (!import.meta.env.DEV) return;
    setSession({
      user: MOCK_TUTOR_USER,
      profile: MOCK_TUTOR_PROFILE,
      guardianOf: MOCK_GUARDIAN_RELATIONSHIPS,
    });
  }, []);

  return (
    <AuthContext.Provider
      value={{ session, isLoading, login, registerPrimaryTutor, logout, loginAsMockTutor }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth debe usarse dentro de <AuthProvider>');
  }
  return ctx;
}
