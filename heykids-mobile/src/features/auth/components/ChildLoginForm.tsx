import * as Haptics from 'expo-haptics';
import { useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, TextInput, View } from 'react-native';

import { ApiError } from '@/shared/api/apiClient';
import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

import { useAuth } from '../context/AuthContext';
import { PinPad, PIN_LENGTH } from './PinPad';

// Login del chico: alias + PIN de 6 dígitos (M1). Se envía solo al completar
// el PIN, sin botón.
export function ChildLoginForm() {
  const { session, login } = useAuth();
  const [alias, setAlias] = useState('');
  const [pin, setPin] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isAliasFocused, setIsAliasFocused] = useState(false);
  const [shakeTrigger, setShakeTrigger] = useState(0);

  const background = useThemeColor({}, 'background');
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

  return (
    <>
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
        accessibilityLabel="Alias"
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

      {/* El login sale solo al completar el PIN: sin esto no había ninguna
          señal de que se estaba esperando al servidor. */}
      {isSubmitting ? (
        <View style={styles.submitting} accessibilityLiveRegion="polite">
          <ActivityIndicator color={BrandColors.primary} />
          <ThemedText style={{ color: textMuted }}>Entrando…</ThemedText>
        </View>
      ) : null}

      {error ? <ThemedText style={styles.errorText}>{error}</ThemedText> : null}
    </>
  );
}

const styles = StyleSheet.create({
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
  submitting: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
    marginTop: Spacing.sm,
  },
  errorText: {
    color: '#e74c3c',
    marginTop: Spacing.sm,
  },
});
