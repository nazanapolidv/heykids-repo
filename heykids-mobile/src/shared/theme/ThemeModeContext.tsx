import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useColorScheme as useSystemColorScheme } from 'react-native';

import { secureStorage } from '@/shared/storage/secureStorage';

export type ThemeMode = 'light' | 'dark';

const STORAGE_KEY = 'heykids.themeMode';

interface ThemeModeContextValue {
  themeMode: ThemeMode;
  setThemeMode: (mode: ThemeMode) => void;
}

const ThemeModeContext = createContext<ThemeModeContextValue | null>(null);

export function ThemeModeProvider({ children }: { children: ReactNode }) {
  const systemScheme = useSystemColorScheme();
  const [themeMode, setThemeModeState] = useState<ThemeMode>(systemScheme === 'dark' ? 'dark' : 'light');

  useEffect(() => {
    // Una vez que el usuario elige modo manualmente, ya no debe seguir al
    // sistema — por eso esto solo se lee una vez al montar, no en cada
    // cambio de `systemScheme`.
    secureStorage.getItem(STORAGE_KEY).then((stored) => {
      if (stored === 'light' || stored === 'dark') {
        setThemeModeState(stored);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function setThemeMode(mode: ThemeMode) {
    setThemeModeState(mode);
    secureStorage.setItem(STORAGE_KEY, mode);
  }

  const value = useMemo(() => ({ themeMode, setThemeMode }), [themeMode]);

  return <ThemeModeContext.Provider value={value}>{children}</ThemeModeContext.Provider>;
}

export function useThemeMode() {
  const ctx = useContext(ThemeModeContext);
  if (!ctx) throw new Error('useThemeMode must be used within a ThemeModeProvider');
  return ctx;
}
