import { StyleSheet, View } from 'react-native';

import { LogoutButton } from '@/features/auth/components/LogoutButton';
import { useAuth } from '@/features/auth/context/AuthContext';
import { ThemeModeSelector } from '@/shared/components/ThemeModeSelector';
import { ThemedText } from '@/shared/components/themed-text';
import { ThemedView } from '@/shared/components/themed-view';
import { Wordmark } from '@/shared/components/Wordmark';
import { FontFamily, Radius, Shadows, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Cuenta del tutor: alias de la sesión, apariencia y cerrar sesión. Aclara qué
// queda en el Web, para que no busque acá lo que no está.

export default function AccountScreen() {
  const { session } = useAuth();

  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const textMuted = useThemeColor({}, 'textMuted');

  return (
    <ThemedView style={styles.container}>
      <Wordmark size={40} />

      <View style={[styles.card, { backgroundColor: surface }, Shadows.card]}>
        <ThemedText style={[styles.alias, { color: text }]} numberOfLines={1}>
          @{session?.user.alias}
        </ThemedText>
        <ThemedText style={[styles.hint, { color: textMuted }]}>Cuenta de tutor</ThemedText>

        <ThemedText style={[styles.webNote, { color: textMuted }]}>
          Desde el celular podés leer los chats de tus hijos y ver sus alertas. Para gestionar la familia, los
          contactos y los adultos autorizados, o para chatear con tus hijos, entrá a HeyKids! en la web.
        </ThemedText>

        <ThemeModeSelector />

        <LogoutButton />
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
    maxWidth: '100%',
  },
  hint: {
    fontSize: 13,
    textAlign: 'center',
  },
  webNote: {
    fontSize: 13,
    lineHeight: 18,
    textAlign: 'center',
    marginTop: Spacing.sm,
  },
});
