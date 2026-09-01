import { useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet } from 'react-native';
import { Redirect } from 'expo-router';

import { PinPad, PIN_LENGTH } from '@/features/auth/components/PinPad';
import { useAuth } from '@/features/auth/context/AuthContext';
import { useDeviceId } from '@/features/auth/hooks/useDeviceId';
import { ApiError } from '@/shared/api/apiClient';
import { ThemedText } from '@/shared/components/themed-text';
import { ThemedView } from '@/shared/components/themed-view';
import { BrandColors, Spacing } from '@/shared/constants/theme';

export default function LoginScreen() {
  const { session, isLoading, login } = useAuth();
  const deviceId = useDeviceId();
  const [pin, setPin] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (pin.length !== PIN_LENGTH || !deviceId || isSubmitting) return;

    setError(null);
    setIsSubmitting(true);
    login({ pin, deviceId })
      .catch((err) => {
        setError(err instanceof ApiError ? 'PIN incorrecto. Probá de nuevo.' : 'No pudimos conectar. Probá de nuevo.');
        setPin('');
      })
      .finally(() => setIsSubmitting(false));
  }, [pin, deviceId, isSubmitting, login]);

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
      <ThemedText style={styles.subtitle}>Ingresá tu PIN</ThemedText>

      <PinPad value={pin} onChange={setPin} disabled={isSubmitting || !deviceId} />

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
});
