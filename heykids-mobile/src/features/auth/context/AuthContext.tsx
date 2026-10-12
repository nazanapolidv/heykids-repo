import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';

import {
  REFRESH_TOKEN_KEY,
  SESSION_USER_KEY,
  clearStoredSession,
  onSessionExpired,
  refreshSession,
} from '@/shared/api/sessionRefresh';
import { tokenStore } from '@/shared/api/tokenStore';
import { secureStorage } from '@/shared/storage/secureStorage';
import type { ChildLoginPayload, ChildSession } from '../types';
import { authService } from '../api/authService';

// Contrato de sesión M1: el Access Token vive solo en memoria (`tokenStore`)
// y el Refresh Token es lo único sensible que se persiste. Al abrir la app se
// restaura la sesión renovando con ese refresh (que rota, ver sessionRefresh);
// si ya no sirve, el chico vuelve al login con su PIN.

interface AuthContextValue {
  session: ChildSession | null;
  isLoading: boolean;
  login: (payload: ChildLoginPayload) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function parseStoredUser(raw: string | null): ChildSession['user'] | null {
  if (!raw) return null;
  try {
    const value = JSON.parse(raw);
    if (
      value &&
      typeof value.id === 'string' &&
      typeof value.alias === 'string' &&
      value.userType === 'CHILD'
    ) {
      return { id: value.id, alias: value.alias, userType: 'CHILD' };
    }
  } catch {
    // Dato corrupto: se trata como si no hubiera sesión guardada.
  }
  return null;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<ChildSession | null>(null);
  // Arranca en true: mientras se intenta restaurar la sesión, las pantallas
  // no deben decidir entre login y contenido.
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    async function restore() {
      try {
        const [refresh, rawUser] = await Promise.all([
          secureStorage.getItem(REFRESH_TOKEN_KEY),
          secureStorage.getItem(SESSION_USER_KEY),
        ]);
        const user = parseStoredUser(rawUser);
        if (!refresh || !user) {
          if (refresh || rawUser) await clearStoredSession();
          return;
        }
        const outcome = await refreshSession();
        if (!cancelled && outcome === 'refreshed') {
          setSession({ user });
        }
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    }

    restore();
    return () => {
      cancelled = true;
    };
  }, []);

  // Si en pleno uso la renovación es rechazada, la sesión terminó: las
  // pantallas protegidas redirigen solas al login al quedar session en null.
  useEffect(() => onSessionExpired(() => setSession(null)), []);

  const login = useCallback(async (payload: ChildLoginPayload) => {
    setIsLoading(true);
    try {
      const result = await authService.login(payload);
      const user: ChildSession['user'] = {
        id: result.user.id,
        alias: result.user.alias,
        userType: result.user.user_type,
      };
      tokenStore.set(result.access);
      await secureStorage.setItem(REFRESH_TOKEN_KEY, result.refresh);
      await secureStorage.setItem(SESSION_USER_KEY, JSON.stringify(user));
      setSession({ user });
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
    await clearStoredSession();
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
