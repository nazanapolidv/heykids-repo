import * as Haptics from 'expo-haptics';
import { useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, TextInput, View } from 'react-native';
import { Redirect } from 'expo-router';

import { PinPad, PIN_LENGTH } from '@/features/auth/components/PinPad';
import { useAuth } from '@/features/auth/context/AuthContext';
import { useDeviceId } from '@/features/auth/hooks/useDeviceId';
import { ApiError } from '@/shared/api/apiClient';
import { ThemedText } from '@/shared/components/themed-text';
import { ThemedView } from '@/shared/components/themed-view';
import { Wordmark } from '@/shared/components/Wordmark';
import { BrandColors, FontFamily, Radius, Shadows, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

export default function LoginScreen() {
  const { session, isLoading, login } = useAuth();
  // Preparado para un futuro módulo Devices — todavía no se envía al backend.
  useDeviceId();
  const [alias, setAlias] = useState('');
  const [pin, setPin] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isAliasFocused, setIsAliasFocused] = useState(false);
  const [shakeTrigger, setShakeTrigger] = useState(0);

  const background = useThemeColor({}, 'background');
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  useEffect(() => {
    // El alias no lleva "@" en el backend — es solo una convención visual al
    // mostrarlo (ver Manifiesto/M1). Si alguien lo escribe por costumbre, se
    // descarta acá para no mandarlo como parte del alias real.
    const cleanAlias = alias.trim().replace(/^@+/, '').toLowerCase();
    if (session || pin.length !== PIN_LENGTH || cleanAlias.length === 0 || isSubmitting) return;

    setError(null);
    setIsSubmitting(true);
    login({ alias: cleanAlias, pin })
      .then(() => {
        Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      })
      .catch((err) => {
        // El backend responde el mismo mensaje genérico ("Credenciales
        // inválidas.") ante alias inexistente, PIN incorrecto o cuenta
        // bloqueada — a propósito, para no revelar cuál (M1 §9.7). Se
        // muestra tal cual viene, no se reinterpreta.
        setError(err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.');
        setPin('');
        setShakeTrigger((t) => t + 1);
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
    <ThemedView style={[styles.container, { backgroundColor: background }]}>
      <Wordmark size={44} />

      <View style={[styles.card, { backgroundColor: surface }, Shadows.card]}>
        <ThemedText style={[styles.title, { color: text }]}>¡Hola de nuevo!</ThemedText>
        <ThemedText style={[styles.subtitle, { color: textMuted }]}>Ingresá con tu alias y tu PIN</ThemedText>

        <TextInput
          value={alias}
          onChangeText={setAlias}
          onFocus={() => setIsAliasFocused(true)}
          onBlur={() => setIsAliasFocused(false)}
          editable={!isSubmitting}
          placeholder="tomi82"
          placeholderTextColor={textMuted}
          autoCapitalize="none"
          autoCorrect={false}
          style={[
            styles.aliasInput,
            {
              backgroundColor: background,
              borderColor: isAliasFocused ? BrandColors.primary : border,
              color: text,
            },
          ]}
        />

        <PinPad value={pin} onChange={setPin} disabled={isSubmitting} shakeTrigger={shakeTrigger} />

        {error ? <ThemedText style={styles.errorText}>{error}</ThemedText> : null}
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
    gap: Spacing.md,
  },
  title: {
    fontFamily: FontFamily.extraBold,
    fontSize: 26,
  },
  subtitle: {
    fontSize: 14,
    marginTop: -Spacing.sm,
    marginBottom: Spacing.sm,
  },
  aliasInput: {
    width: '100%',
    maxWidth: 280,
    borderWidth: 2,
    borderRadius: Radius.md,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.md,
    fontFamily: FontFamily.semiBold,
    fontSize: 16,
    textAlign: 'center',
  },
  errorText: {
    color: '#e74c3c',
    marginTop: Spacing.sm,
  },
});
