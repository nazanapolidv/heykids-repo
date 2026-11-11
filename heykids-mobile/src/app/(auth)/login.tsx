import { useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { Redirect } from 'expo-router';

import { AdultLoginForm } from '@/features/auth/components/AdultLoginForm';
import { ChildLoginForm } from '@/features/auth/components/ChildLoginForm';
import { useAuth } from '@/features/auth/context/AuthContext';
import { useDeviceId } from '@/features/auth/hooks/useDeviceId';
import { ThemedText } from '@/shared/components/themed-text';
import { ThemedView } from '@/shared/components/themed-view';
import { Wordmark } from '@/shared/components/Wordmark';
import { BrandColors, FontFamily, Radius, Shadows, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Un solo login para los dos tipos de cuenta: el chico entra con alias + PIN y
// el tutor con email + contraseña. Después, cada uno va a su área (el chico a
// sus chats, el tutor a la supervisión) y no puede entrar a la del otro.

type LoginMode = 'child' | 'adult';

export default function LoginScreen() {
  const { session, isLoading } = useAuth();
  // Preparado para un futuro módulo Devices — todavía no se envía al backend.
  useDeviceId();
  const [mode, setMode] = useState<LoginMode>('child');

  const background = useThemeColor({}, 'background');
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');

  if (isLoading) {
    return (
      <ThemedView style={styles.loading}>
        <ActivityIndicator color={BrandColors.primary} />
      </ThemedView>
    );
  }

  if (session) {
    return <Redirect href={session.user.userType === 'ADULT' ? '/tutor' : '/'} />;
  }

  return (
    <ScrollView
      style={{ backgroundColor: background }}
      contentContainerStyle={styles.container}
      keyboardShouldPersistTaps="handled"
    >
      <Wordmark size={44} />

      <View style={[styles.card, { backgroundColor: surface }, Shadows.card]}>
        <View
          accessibilityRole="tablist"
          style={[styles.segmented, { backgroundColor: background, borderColor: border }]}
        >
          <ModeOption label="Soy chico/a" active={mode === 'child'} onPress={() => setMode('child')} text={text} />
          <ModeOption label="Soy tutor/a" active={mode === 'adult'} onPress={() => setMode('adult')} text={text} />
        </View>

        <ThemedText style={[styles.title, { color: text }]}>¡Hola de nuevo!</ThemedText>

        {/* key: cambiar de modo descarta lo escrito en el otro formulario. */}
        {mode === 'child' ? <ChildLoginForm key="child" /> : <AdultLoginForm key="adult" />}
      </View>
    </ScrollView>
  );
}

interface ModeOptionProps {
  label: string;
  active: boolean;
  onPress: () => void;
  text: string;
}

function ModeOption({ label, active, onPress, text }: ModeOptionProps) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="tab"
      accessibilityState={{ selected: active }}
      style={[styles.segment, active && { backgroundColor: BrandColors.primary }]}
    >
      <ThemedText style={[styles.segmentLabel, { color: active ? '#ffffff' : text }]}>{label}</ThemedText>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  loading: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  container: {
    flexGrow: 1,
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
  segmented: {
    flexDirection: 'row',
    alignSelf: 'stretch',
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
  title: {
    fontFamily: FontFamily.extraBold,
    fontSize: 26,
    lineHeight: 32,
  },
});
