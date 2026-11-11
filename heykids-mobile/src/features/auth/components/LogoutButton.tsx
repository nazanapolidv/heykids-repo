import { useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet } from 'react-native';

import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, Spacing } from '@/shared/constants/theme';

import { useAuth } from '../context/AuthContext';

// "Cerrar sesión" del Perfil del chico y de la Cuenta del tutor. Contorno y no
// naranja: es una salida, no la acción principal de la pantalla.
export function LogoutButton() {
  const { logout } = useAuth();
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
    <Pressable
      onPress={handleLogout}
      disabled={isLoggingOut}
      accessibilityRole="button"
      style={({ pressed }) => [styles.button, pressed && { opacity: 0.7 }]}
    >
      {isLoggingOut ? (
        <ActivityIndicator color={BrandColors.primary} />
      ) : (
        <ThemedText style={styles.label}>Cerrar sesión</ThemedText>
      )}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    marginTop: Spacing.lg,
    borderWidth: 2,
    borderColor: BrandColors.primary,
    borderRadius: Radius.full,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.xl,
  },
  label: {
    color: BrandColors.primary,
    fontFamily: FontFamily.extraBold,
  },
});
