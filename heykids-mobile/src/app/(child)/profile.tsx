import { useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet } from 'react-native';

import { useAuth } from '@/features/auth/context/AuthContext';
import { ThemedText } from '@/shared/components/themed-text';
import { ThemedView } from '@/shared/components/themed-view';
import { BrandColors, Radius, Spacing } from '@/shared/constants/theme';

// Perfil real: alias de la sesión activa + logout. Avatar y QR quedan para
// cuando exista el módulo `contacts` (ver memoria project-mobile-scope).

export default function ProfileScreen() {
  const { session, logout } = useAuth();
  const [isLoggingOut, setIsLoggingOut] = useState(false);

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
      <ThemedText type="title">Perfil</ThemedText>
      <ThemedText type="subtitle">@{session?.user.alias}</ThemedText>

      <Pressable
        onPress={handleLogout}
        disabled={isLoggingOut}
        style={({ pressed }) => [styles.logoutButton, pressed && { opacity: 0.7 }]}
      >
        {isLoggingOut ? (
          <ActivityIndicator color="#ffffff" />
        ) : (
          <ThemedText style={styles.logoutLabel}>Cerrar sesión</ThemedText>
        )}
      </Pressable>
    </ThemedView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: Spacing.md,
    padding: Spacing.lg,
  },
  logoutButton: {
    marginTop: Spacing.xl,
    backgroundColor: BrandColors.primary,
    borderRadius: Radius.full,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.xl,
  },
  logoutLabel: {
    color: '#ffffff',
    fontWeight: '600',
  },
});
