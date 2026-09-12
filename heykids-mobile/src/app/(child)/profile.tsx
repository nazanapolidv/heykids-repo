import { useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';

import { useAuth } from '@/features/auth/context/AuthContext';
import { ThemedText } from '@/shared/components/themed-text';
import { ThemedView } from '@/shared/components/themed-view';
import { Wordmark } from '@/shared/components/Wordmark';
import { BrandColors, FontFamily, Radius, Shadows, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';
import { useThemeMode } from '@/shared/theme/ThemeModeContext';

// Perfil real: alias de la sesión activa + logout. Avatar y QR quedan para
// cuando exista un contrato real de descubrimiento con foto (ver
// features/contacts/types.ts — hoy discovery solo expone alias).

export default function ProfileScreen() {
  const { session, logout } = useAuth();
  const { themeMode, setThemeMode } = useThemeMode();
  const [isLoggingOut, setIsLoggingOut] = useState(false);

  const background = useThemeColor({}, 'background');
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  async function handleLogout() {
    setIsLoggingOut(true);
    try {
      await logout();
    } finally {
      setIsLoggingOut(false);
    }
  }

  return (
    <ThemedView style={styles.container}>
      <Wordmark size={40} />

      <View style={[styles.card, { backgroundColor: surface }, Shadows.card]}>
        <ThemedText style={[styles.alias, { color: text }]}>@{session?.user.alias}</ThemedText>
        <ThemedText style={[styles.hint, { color: textMuted }]}>Este es tu alias — con esto te encuentran tus contactos.</ThemedText>

        <View style={styles.appearanceSection}>
          <ThemedText style={[styles.sectionLabel, { color: textMuted }]}>Apariencia</ThemedText>
          <View style={[styles.segmented, { backgroundColor: background, borderColor: border }]}>
            <ThemeModeOption
              label="Claro"
              active={themeMode === 'light'}
              onPress={() => setThemeMode('light')}
              text={text}
            />
            <ThemeModeOption
              label="Oscuro"
              active={themeMode === 'dark'}
              onPress={() => setThemeMode('dark')}
              text={text}
            />
          </View>
        </View>

        <Pressable
          onPress={handleLogout}
          disabled={isLoggingOut}
          style={({ pressed }) => [
            styles.logoutButton,
            { borderColor: BrandColors.primary },
            pressed && { opacity: 0.7 },
          ]}
        >
          {isLoggingOut ? (
            <ActivityIndicator color={BrandColors.primary} />
          ) : (
            <ThemedText style={[styles.logoutLabel, { color: BrandColors.primary }]}>Cerrar sesión</ThemedText>
          )}
        </Pressable>
      </View>
    </ThemedView>
  );
}

interface ThemeModeOptionProps {
  label: string;
  active: boolean;
  onPress: () => void;
  text: string;
}

function ThemeModeOption({ label, active, onPress, text }: ThemeModeOptionProps) {
  return (
    <Pressable
      onPress={onPress}
      style={[styles.segment, active && { backgroundColor: BrandColors.primary }]}
    >
      <ThemedText style={[styles.segmentLabel, { color: active ? '#ffffff' : text }]}>{label}</ThemedText>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: Spacing.xl,
    padding: Spacing.lg,
  },
  card: {
    width: '100%',
    maxWidth: 360,
    borderRadius: Radius.xl,
    padding: Spacing.xl,
    alignItems: 'center',
    gap: Spacing.sm,
  },
  alias: {
    fontFamily: FontFamily.extraBold,
    fontSize: 24,
  },
  hint: {
    fontSize: 13,
    textAlign: 'center',
  },
  appearanceSection: {
    width: '100%',
    marginTop: Spacing.md,
    gap: Spacing.xs,
  },
  sectionLabel: {
    fontSize: 13,
    fontFamily: FontFamily.semiBold,
  },
  segmented: {
    flexDirection: 'row',
    borderWidth: 1,
    borderRadius: Radius.full,
    padding: 4,
    gap: 4,
  },
  segment: {
    flex: 1,
    borderRadius: Radius.full,
    paddingVertical: Spacing.sm,
    alignItems: 'center',
  },
  segmentLabel: {
    fontFamily: FontFamily.extraBold,
    fontSize: 14,
  },
  logoutButton: {
    marginTop: Spacing.lg,
    borderWidth: 2,
    borderRadius: Radius.full,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.xl,
  },
  logoutLabel: {
    fontFamily: FontFamily.extraBold,
  },
});
