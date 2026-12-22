import { createContext, useContext, useEffect, useState, useCallback, type ReactNode } from 'react';
import type { AuthUser } from '../../../shared/types/user';
import { ApiError, setAccessToken } from '../../../shared/api/apiClient';
import { onSessionExpired, refreshSession } from '../../../shared/api/sessionRefresh';
import { authService } from '../api/authService';
import { generateAliasFromEmail } from '../generateAlias';

export interface RegisterTutorPayload {
  email: string;
  password: string;
}

interface AuthContextValue {
  session: AuthUser | null;
  // true mientras se intenta recuperar la sesión de una visita anterior (al
  // abrir o recargar la página). Hasta que termina no se sabe si hay sesión: las
  // rutas protegidas esperan en vez de mandar al login.
  isRestoring: boolean;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  loginChild: (alias: string, pin: string) => Promise<void>;
  registerPrimaryTutor: (payload: RegisterTutorPayload) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function hasFieldError(body: unknown, field: string): boolean {
  return typeof body === 'object' && body !== null && field in body;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isRestoring, setIsRestoring] = useState(true);

  // Recarga de página: el access token vivía en memoria y se perdió, pero la
  // cookie de refresh sigue ahí. Se renueva y se vuelve a pedir quién es. Si
  // algo falla (sin cookie, vencida, sin red) simplemente no hay sesión.
  // `refreshSession` comparte una única renovación en curso, así que el doble
  // montaje de StrictMode en desarrollo no gasta el refresh dos veces.
  useEffect(() => {
    let cancelled = false;

    async function restore() {
      try {
        if ((await refreshSession()) !== 'refreshed' || cancelled) return;
        const user = await authService.me();
        if (cancelled) return;
        // Tutores y chicos tienen sesión en la Web; cualquier otro tipo no.
        if (user.user_type !== 'ADULT' && user.user_type !== 'CHILD') {
          setAccessToken(null);
          return;
        }
        setSession(user);
      } catch {
        if (!cancelled) setAccessToken(null);
      } finally {
        if (!cancelled) setIsRestoring(false);
      }
    }

    restore();
    return () => {
      cancelled = true;
    };
  }, []);

  // Si en cualquier momento el servidor rechaza la renovación (sesión vencida,
  // revocada o iniciada en otro lado), se cierra acá también: las rutas
  // protegidas mandan al login y las pantallas descartan lo que tenían.
  useEffect(
    () =>
      onSessionExpired(() => {
        setAccessToken(null);
        setSession(null);
      }),
    [],
  );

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

  const loginChild = useCallback(async (alias: string, pin: string) => {
    setIsLoading(true);
    try {
      const result = await authService.loginChild({ alias, pin });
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

  return (
    <AuthContext.Provider value={{ session, isRestoring, isLoading, login, loginChild, registerPrimaryTutor, logout }}>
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
