import { StyleSheet, View } from 'react-native';

import { LogoutButton } from '@/features/auth/components/LogoutButton';
import { useAuth } from '@/features/auth/context/AuthContext';
import { SupervisionNotice } from '@/features/messaging/components/SupervisionNotice';
import { ThemeModeSelector } from '@/shared/components/ThemeModeSelector';
import { ThemedText } from '@/shared/components/themed-text';
import { ThemedView } from '@/shared/components/themed-view';
import { Wordmark } from '@/shared/components/Wordmark';
import { FontFamily, Radius, Shadows, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Perfil real: alias de la sesión activa + logout. Avatar y QR quedan para
// cuando exista un contrato real de descubrimiento con foto (ver
// features/contacts/types.ts — hoy discovery solo expone alias).

export default function ProfileScreen() {
  const { session } = useAuth();

  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const textMuted = useThemeColor({}, 'textMuted');

  return (
    <ThemedView style={styles.container}>
      <Wordmark size={40} />

      <View style={[styles.card, { backgroundColor: surface }, Shadows.card]}>
        <ThemedText style={[styles.alias, { color: text }]}>@{session?.user.alias}</ThemedText>
        <ThemedText style={[styles.hint, { color: textMuted }]}>Este es tu alias — con esto te encuentran tus contactos.</ThemedText>

        <ThemeModeSelector />

        <LogoutButton />
      </View>

      {/* Lugar fijo del aviso de supervisión (R-03): en Chats solo sale la primera vez. */}
      <View style={styles.notice}>
        <SupervisionNotice />
      </View>
    </ThemedView>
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
  notice: {
    width: '100%',
    maxWidth: 360,
  },
  hint: {
    fontSize: 13,
    textAlign: 'center',
  },
});
