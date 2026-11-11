import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';

import {
  REFRESH_TOKEN_KEY,
  SESSION_USER_KEY,
  clearStoredSession,
  onSessionExpired,
  refreshSession,
} from '@/shared/api/sessionRefresh';
import { tokenStore } from '@/shared/api/tokenStore';
import { ApiError } from '@/shared/api/apiClient';
import { secureStorage } from '@/shared/storage/secureStorage';
import type { AdultLoginPayload, AuthResponse, ChildLoginPayload, Session, UserType } from '../types';
import { authService } from '../api/authService';

// Contrato de sesión M1: el Access Token vive solo en memoria (`tokenStore`)
// y el Refresh Token es lo único sensible que se persiste. Al abrir la app se
// restaura la sesión renovando con ese refresh (que rota, ver sessionRefresh);
// si ya no sirve, se vuelve al login (el chico con su PIN, el tutor con su
// email y contraseña). Chico y tutor comparten todo salvo el login: el tipo de
// cuenta de la sesión decide a qué área de la app se entra.

interface AuthContextValue {
  session: Session | null;
  // Solo mientras se restaura la sesión guardada al abrir la app. Los logins
  // no lo tocan: cada formulario muestra su propio estado de envío.
  isLoading: boolean;
  login: (payload: ChildLoginPayload) => Promise<void>;
  loginAdult: (payload: AdultLoginPayload) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function isUserType(value: unknown): value is UserType {
  return value === 'CHILD' || value === 'ADULT';
}

function parseStoredUser(raw: string | null): Session['user'] | null {
  if (!raw) return null;
  try {
    const value = JSON.parse(raw);
    if (value && typeof value.id === 'string' && typeof value.alias === 'string' && isUserType(value.userType)) {
      return { id: value.id, alias: value.alias, userType: value.userType };
    }
  } catch {
    // Dato corrupto: se trata como si no hubiera sesión guardada.
  }
  return null;
}

// Al restaurar, la identidad se confirma con el servidor (GET /accounts/me/):
// manda lo que él diga y se actualiza lo guardado. Mientras ese endpoint no esté
// disponible (todavía no desplegado, sin red, error del servidor) se usa el
// usuario guardado en el dispositivo, que es lo que se hacía antes. Un 401, o
// una cuenta de otro tipo que la guardada (no se puede pasar de chico a tutor
// ni al revés sin volver a ingresar), significa que esta sesión ya no sirve.
async function confirmIdentity(stored: Session['user']): Promise<Session['user'] | null> {
  try {
    const me = await authService.me();
    if (!me || typeof me.id !== 'string' || typeof me.alias !== 'string') return stored;
    if (me.user_type !== stored.userType) {
      await clearStoredSession();
      return null;
    }
    const fresh: Session['user'] = { id: me.id, alias: me.alias, userType: stored.userType };
    if (fresh.id !== stored.id || fresh.alias !== stored.alias) {
      await secureStorage.setItem(SESSION_USER_KEY, JSON.stringify(fresh));
    }
    return fresh;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      await clearStoredSession();
      return null;
    }
    return stored;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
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
        if (cancelled || outcome !== 'refreshed') return;
        const confirmed = await confirmIdentity(user);
        if (!cancelled && confirmed) setSession({ user: confirmed });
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

  const startSession = useCallback(async (result: AuthResponse, expected: UserType) => {
    // Cada formulario llama a su endpoint, así que esto no debería pasar; si
    // pasara, no se entra con una cuenta del tipo equivocado.
    if (result.user.user_type !== expected) throw new Error('Tipo de cuenta inesperado.');
    const user: Session['user'] = { id: result.user.id, alias: result.user.alias, userType: expected };
    tokenStore.set(result.access);
    await secureStorage.setItem(REFRESH_TOKEN_KEY, result.refresh);
    await secureStorage.setItem(SESSION_USER_KEY, JSON.stringify(user));
    setSession({ user });
  }, []);

  const login = useCallback(
    async (payload: ChildLoginPayload) => startSession(await authService.login(payload), 'CHILD'),
    [startSession]
  );

  const loginAdult = useCallback(
    async (payload: AdultLoginPayload) => startSession(await authService.loginAdult(payload), 'ADULT'),
    [startSession]
  );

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
    <AuthContext.Provider value={{ session, isLoading, login, loginAdult, logout }}>{children}</AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth debe usarse dentro de <AuthProvider>');
  }
  return ctx;
}
