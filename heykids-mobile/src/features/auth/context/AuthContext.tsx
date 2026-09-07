import { createContext, useContext, useState, useCallback, type ReactNode } from 'react';

import { tokenStore } from '@/shared/api/tokenStore';
import { secureStorage } from '@/shared/storage/secureStorage';
import type { ChildLoginPayload, ChildSession } from '../types';
import { authService } from '../api/authService';

// Contrato de sesión M1: el Access Token vive solo en memoria (`tokenStore`)
// y el Refresh Token es lo único que se persiste en disco. Por ahora NO se
// intenta recuperar sesión al abrir la app (aunque `/session/refresh/mobile/`
// ya existe y está documentado) — pendiente de decidir la estrategia
// (cuándo refrescar, qué hacer si falla) antes de wirearlo.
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
    const refresh = await secureStorage.getItem(REFRESH_TOKEN_KEY);
    if (refresh) {
      // Best-effort: si falla (sin red, token ya vencido), igual limpiamos
      // localmente — M1 §8.11 aclara que un refresh inválido/vencido no
      // rompe el logout del lado del servidor tampoco.
      try {
        await authService.logout(refresh);
      } catch {
        // ignorado a propósito
      }
    }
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
