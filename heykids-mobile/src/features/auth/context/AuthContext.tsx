import { createContext, useContext, useState, useCallback, type ReactNode } from 'react';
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
  const [isLoading, setIsLoading] = useState(false);

  const login = useCallback(async (payload: ChildLoginPayload) => {
    setIsLoading(true);
    try {
      const result = await authService.login(payload);
      setSession(result);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const logout = useCallback(async () => {
    await authService.logout();
    setSession(null);
  }, []);

  return (
    <AuthContext.Provider value={{ session, isLoading, login, logout }}>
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
