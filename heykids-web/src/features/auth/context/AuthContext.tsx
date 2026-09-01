import { createContext, useContext, useState, useCallback, type ReactNode } from 'react';
import type { AuthUser } from '../../../shared/types/user';
import { ApiError, setAccessToken } from '../../../shared/api/apiClient';
import { authService } from '../api/authService';
import { generateAliasFromEmail } from '../generateAlias';
import { MOCK_TUTOR_ID } from '../../../shared/mocks/family';

export interface RegisterTutorPayload {
  email: string;
  password: string;
}

interface AuthContextValue {
  session: AuthUser | null;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  registerPrimaryTutor: (payload: RegisterTutorPayload) => Promise<void>;
  logout: () => Promise<void>;
  // Sesión de prueba sin backend, solo para desarrollo local (ver memoria
  // project-backend-state). Nunca se ejecuta fuera de `npm run dev` — ver
  // LoginPage.
  loginAsMockTutor: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function hasFieldError(body: unknown, field: string): boolean {
  return typeof body === 'object' && body !== null && field in body;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const login = useCallback(async (email: string, password: string) => {
    setIsLoading(true);
    try {
      const result = await authService.login({ email, password });
      setAccessToken(result.access);
      setSession(result.user);
    } finally {
      setIsLoading(false);
    }
  }, []);

  // El registro no emite sesión (así lo define el backend): primero crea la
  // cuenta y, si sale bien, loguea con las mismas credenciales. El alias es
  // automático — si el backend lo rechaza por duplicado, se reintenta una
  // vez con un sufijo nuevo antes de mostrar un error.
  const registerPrimaryTutor = useCallback(async ({ email, password }: RegisterTutorPayload) => {
    setIsLoading(true);
    try {
      try {
        await authService.register({ email, alias: generateAliasFromEmail(email), password });
      } catch (error) {
        const isAliasCollision = error instanceof ApiError && hasFieldError(error.body, 'alias');
        if (!isAliasCollision) throw error;
        await authService.register({ email, alias: generateAliasFromEmail(email), password });
      }

      const result = await authService.login({ email, password });
      setAccessToken(result.access);
      setSession(result.user);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      await authService.logout();
    } finally {
      setAccessToken(null);
      setSession(null);
    }
  }, []);

  const loginAsMockTutor = useCallback(() => {
    if (!import.meta.env.DEV) return;
    setSession({ id: MOCK_TUTOR_ID, alias: 'tutor.demo', user_type: 'ADULT' });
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
