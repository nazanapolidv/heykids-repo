import { useThemeMode } from '@/shared/theme/ThemeModeContext';

export function useColorScheme() {
  return useThemeMode().themeMode;
}
