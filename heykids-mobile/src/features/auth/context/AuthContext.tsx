import { createContext, useContext, useState, useCallback, type ReactNode } from 'react';

import { tokenStore } from '@/shared/api/tokenStore';
import { secureStorage } from '@/shared/storage/secureStorage';
import type { ChildLoginPayload, ChildSession } from '../types';
import { authService } from '../api/authService';

// Contrato de sesión M1: el Access Token vive solo en memoria (`tokenStore`)
// y el Refresh Token es lo único que se persiste en disco. Todavía no existe
// un endpoint de restauración de sesión (`/session/refresh/mobile/`), así
// que por ahora NO se intenta recuperar sesión al abrir la app — eso queda
// como deuda conocida (ver docs/technical-debt o memoria project-mobile-scope)
// hasta que el backend defina ese contrato.
const REFRESH_TOKEN_KEY = 'heykids_refresh_token';

interface AuthContextValue {
  session: ChildSession | null;
  isLoading: boolean;
  login: (payload: ChildLoginPayload) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<ChildSession | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const login = useCallback(async (payload: ChildLoginPayload) => {
    setIsLoading(true);
    try {
      const result = await authService.login(payload);
      tokenStore.set(result.access);
      await secureStorage.setItem(REFRESH_TOKEN_KEY, result.refresh);
      setSession({
        user: {
          id: result.user.id,
          alias: result.user.alias,
          userType: result.user.user_type,
        },
      });
    } finally {
      setIsLoading(false);
    }
  }, []);

  const logout = useCallback(async () => {
    // Sin endpoint de logout confirmado en M1 — se limpia solo del lado cliente.
    tokenStore.set(null);
    await secureStorage.deleteItem(REFRESH_TOKEN_KEY);
    setSession(null);
  }, []);

  return (
    <AuthContext.Provider value={{ session, isLoading, login, logout }}>{children}</AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth debe usarse dentro de <AuthProvider>');
  }
  return ctx;
}
