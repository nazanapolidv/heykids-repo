import { useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, TextInput } from 'react-native';

import { ApiError } from '@/shared/api/apiClient';
import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, Shadows, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

import { useAuth } from '../context/AuthContext';

// Login del tutor: email + contraseña (M1, `adults/login/mobile/`). Las
// cuentas de tutor se crean en el Web: acá solo se ingresa.
export function AdultLoginForm() {
  const { loginAdult } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [focused, setFocused] = useState<'email' | 'password' | null>(null);

  const background = useThemeColor({}, 'background');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  const canSubmit = email.trim().length > 0 && password.length > 0 && !isSubmitting;

  async function handleSubmit() {
    if (!canSubmit) return;
    setError(null);
    setIsSubmitting(true);
    try {
      // La contraseña va tal cual: el backend no recorta espacios.
      await loginAdult({ email: email.trim(), password });
    } catch (err) {
      // Mensaje genérico del backend ("Credenciales inválidas."), sin
      // reinterpretarlo: no revela si el email existe.
      setError(err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.');
      setPassword('');
    } finally {
      setIsSubmitting(false);
    }
  }

  function inputStyle(field: 'email' | 'password') {
    return [
      styles.input,
      { backgroundColor: background, borderColor: focused === field ? BrandColors.primary : border, color: text },
    ];
  }

  return (
    <>
      <ThemedText style={[styles.subtitle, { color: textMuted }]}>Ingresá con tu email y tu contraseña</ThemedText>

      <TextInput
        value={email}
        onChangeText={setEmail}
        onFocus={() => setFocused('email')}
        onBlur={() => setFocused(null)}
        editable={!isSubmitting}
        placeholder="tu@email.com"
        placeholderTextColor={textMuted}
        keyboardType="email-address"
        autoCapitalize="none"
        autoCorrect={false}
        autoComplete="email"
        textContentType="username"
        accessibilityLabel="Email"
        returnKeyType="next"
        style={inputStyle('email')}
      />

      <TextInput
        value={password}
        onChangeText={setPassword}
        onFocus={() => setFocused('password')}
        onBlur={() => setFocused(null)}
        editable={!isSubmitting}
        placeholder="Contraseña"
        placeholderTextColor={textMuted}
        secureTextEntry
        autoCapitalize="none"
        autoCorrect={false}
        autoComplete="current-password"
        textContentType="password"
        accessibilityLabel="Contraseña"
        returnKeyType="go"
        onSubmitEditing={handleSubmit}
        style={inputStyle('password')}
      />

      {error ? <ThemedText style={styles.errorText}>{error}</ThemedText> : null}

      <Pressable
        onPress={handleSubmit}
        disabled={!canSubmit}
        accessibilityRole="button"
        style={({ pressed }) => [
          styles.submit,
          Shadows.ctaGlow,
          !canSubmit && styles.submitDisabled,
          pressed && { opacity: 0.85 },
        ]}
      >
        {isSubmitting ? (
          <ActivityIndicator color="#ffffff" />
        ) : (
          <ThemedText style={styles.submitLabel}>Ingresar</ThemedText>
        )}
      </Pressable>
    </>
  );
}

const styles = StyleSheet.create({
  subtitle: {
    fontSize: 14,
    marginTop: -Spacing.sm,
    marginBottom: Spacing.sm,
  },
  input: {
    width: '100%',
    maxWidth: 280,
    borderWidth: 2,
    borderRadius: Radius.md,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.md,
    fontFamily: FontFamily.semiBold,
    fontSize: 16,
  },
  errorText: {
    color: '#e74c3c',
    textAlign: 'center',
  },
  submit: {
    width: '100%',
    maxWidth: 280,
    marginTop: Spacing.sm,
    backgroundColor: BrandColors.brandOrange,
    borderRadius: Radius.full,
    paddingVertical: Spacing.sm + 4,
    alignItems: 'center',
  },
  submitDisabled: {
    opacity: 0.6,
  },
  submitLabel: {
    color: '#ffffff',
    fontFamily: FontFamily.extraBold,
    fontSize: 16,
  },
});
