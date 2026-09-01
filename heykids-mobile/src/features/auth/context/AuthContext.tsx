import { createContext, useContext, useState, useCallback, useEffect, type ReactNode } from 'react';

import { AUTH_TOKEN_KEY } from '@/shared/api/apiClient';
import { secureStorage } from '@/shared/storage/secureStorage';
import type { ChildLoginPayload, ChildSession } from '../types';
import { authService } from '../api/authService';

interface AuthContextValue {
  session: ChildSession | null;
  isLoading: boolean;
  login: (payload: ChildLoginPayload) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<ChildSession | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  // Al abrir la app, si ya hay un token guardado de una sesión previa,
  // se intenta restaurarla para no pedir el PIN en cada apertura.
  useEffect(() => {
    let cancelled = false;

    async function restoreSession() {
      const token = await secureStorage.getItem(AUTH_TOKEN_KEY);
      if (!token) {
        if (!cancelled) setIsLoading(false);
        return;
      }

      try {
        const result = await authService.getSession();
        if (!cancelled) setSession(result);
      } catch {
        await secureStorage.deleteItem(AUTH_TOKEN_KEY);
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    }

    restoreSession();

    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (payload: ChildLoginPayload) => {
    setIsLoading(true);
    try {
      const result = await authService.login(payload);
      await secureStorage.setItem(AUTH_TOKEN_KEY, result.token);
      setSession(result);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const logout = useCallback(async () => {
    await authService.logout();
    await secureStorage.deleteItem(AUTH_TOKEN_KEY);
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
