import { useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, TextInput } from 'react-native';
import { Redirect } from 'expo-router';

import { PinPad, PIN_LENGTH } from '@/features/auth/components/PinPad';
import { useAuth } from '@/features/auth/context/AuthContext';
import { useDeviceId } from '@/features/auth/hooks/useDeviceId';
import { ApiError } from '@/shared/api/apiClient';
import { ThemedText } from '@/shared/components/themed-text';
import { ThemedView } from '@/shared/components/themed-view';
import { BrandColors, FontFamily, Radius, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

export default function LoginScreen() {
  const { session, isLoading, login } = useAuth();
  // Preparado para un futuro módulo Devices — todavía no se envía al backend.
  useDeviceId();
  const [alias, setAlias] = useState('');
  const [pin, setPin] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  useEffect(() => {
    // `session` en las dependencias es lo que corta el loop: sin este check,
    // una vez logueado `isSubmitting` vuelve a `false` en el `finally` de
    // abajo, pin/alias siguen completos, y el efecto se re-dispara — se
    // detectó re-enviando el login cientos de veces antes de que el
    // <Redirect> llegara a desmontar la pantalla.
    if (session || pin.length !== PIN_LENGTH || alias.trim().length === 0 || isSubmitting) return;

    setError(null);
    setIsSubmitting(true);
    login({ alias: alias.trim(), pin })
      .catch((err) => {
        // El backend responde el mismo mensaje genérico ("Credenciales
        // inválidas.") ante alias inexistente, PIN incorrecto o cuenta
        // bloqueada — a propósito, para no revelar cuál (M1 §9.7). Se
        // muestra tal cual viene, no se reinterpreta.
        setError(err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.');
        setPin('');
      })
      .finally(() => setIsSubmitting(false));
  }, [pin, alias, isSubmitting, login, session]);

  if (isLoading) {
    return (
      <ThemedView style={styles.container}>
        <ActivityIndicator color={BrandColors.primary} />
      </ThemedView>
    );
  }

  if (session) {
    return <Redirect href="/" />;
  }

  return (
    <ThemedView style={styles.container}>
      <ThemedText type="title">HeyKids!</ThemedText>
      <ThemedText style={styles.subtitle}>Ingresá tu alias y tu PIN</ThemedText>

      <TextInput
        value={alias}
        onChangeText={setAlias}
        editable={!isSubmitting}
        placeholder="@tomi82"
        placeholderTextColor={textMuted}
        autoCapitalize="none"
        autoCorrect={false}
        style={[
          styles.aliasInput,
          { backgroundColor: surface, borderColor: border, color: text },
        ]}
      />

      <PinPad value={pin} onChange={setPin} disabled={isSubmitting} />

      {error ? (
        <ThemedText style={{ color: '#e74c3c', marginTop: Spacing.md }}>{error}</ThemedText>
      ) : null}
    </ThemedView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: Spacing.lg,
    padding: Spacing.lg,
  },
  subtitle: {
    marginBottom: Spacing.md,
  },
  aliasInput: {
    width: '100%',
    maxWidth: 280,
    borderWidth: 1,
    borderRadius: Radius.md,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.md,
    fontFamily: FontFamily.regular,
    fontSize: 18,
    textAlign: 'center',
  },
});
