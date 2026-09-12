import * as Haptics from 'expo-haptics';
import { useEffect } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  interpolateColor,
  useAnimatedStyle,
  useSharedValue,
  withSequence,
  withSpring,
  withTiming,
} from 'react-native-reanimated';

import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, Radius, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Teclado numérico para el login infantil (alias + PIN).
// Longitud confirmada por el backend de M1: valida exactamente
// `[0-9]{6}` — no es un valor a criterio del cliente.
export const PIN_LENGTH = 6;

const KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '', '0', 'del'] as const;

interface PinPadProps {
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  // Se incrementa desde afuera cada vez que el intento falla, para disparar
  // el shake + haptic de error sin acoplar PinPad al flujo de login.
  shakeTrigger?: number;
}

export function PinPad({ value, onChange, disabled, shakeTrigger }: PinPadProps) {
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');

  const shakeX = useSharedValue(0);

  useEffect(() => {
    if (!shakeTrigger) return;
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error);
    shakeX.value = withSequence(
      withTiming(-10, { duration: 45 }),
      withTiming(10, { duration: 45 }),
      withTiming(-8, { duration: 45 }),
      withTiming(8, { duration: 45 }),
      withTiming(0, { duration: 45 })
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shakeTrigger]);

  const dotsRowStyle = useAnimatedStyle(() => ({
    transform: [{ translateX: shakeX.value }],
  }));

  function handlePress(key: (typeof KEYS)[number]) {
    if (disabled || key === '') return;
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);

    if (key === 'del') {
      onChange(value.slice(0, -1));
      return;
    }

    if (value.length < PIN_LENGTH) {
      onChange(value + key);
    }
  }

  return (
    <View>
      <Animated.View style={[styles.dotsRow, dotsRowStyle]}>
        {Array.from({ length: PIN_LENGTH }).map((_, index) => (
          <PinDot key={index} filled={index < value.length} />
        ))}
      </Animated.View>

      <View style={styles.grid}>
        {KEYS.map((key, index) =>
          key === '' ? (
            <View key={index} style={[styles.key, styles.keyHidden]} />
          ) : (
            <PinKey
              key={index}
              label={key}
              disabled={disabled}
              surface={surface}
              border={border}
              text={text}
              onPress={() => handlePress(key)}
            />
          )
        )}
      </View>
    </View>
  );
}

function PinDot({ filled }: { filled: boolean }) {
  const fill = useSharedValue(filled ? 1 : 0);
  const bump = useSharedValue(1);

  useEffect(() => {
    fill.value = withTiming(filled ? 1 : 0, { duration: 120 });
    if (filled) {
      bump.value = withSequence(withTiming(1.35, { duration: 90 }), withSpring(1, { damping: 8, stiffness: 300 }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filled]);

  const animatedStyle = useAnimatedStyle(() => ({
    backgroundColor: interpolateColor(fill.value, [0, 1], ['transparent', BrandColors.primary]),
    transform: [{ scale: bump.value }],
  }));

  return <Animated.View style={[styles.dot, { borderColor: BrandColors.primary }, animatedStyle]} />;
}

interface PinKeyProps {
  label: string;
  disabled?: boolean;
  surface: string;
  border: string;
  text: string;
  onPress: () => void;
}

function PinKey({ label, disabled, surface, border, text, onPress }: PinKeyProps) {
  const scale = useSharedValue(1);

  const animatedStyle = useAnimatedStyle(() => ({
    transform: [{ scale: scale.value }],
  }));

  return (
    <Pressable
      disabled={disabled}
      onPressIn={() => {
        scale.value = withTiming(0.88, { duration: 80 });
      }}
      onPressOut={() => {
        scale.value = withSpring(1, { damping: 12, stiffness: 220 });
      }}
      onPress={onPress}
    >
      <Animated.View style={[styles.key, { backgroundColor: surface, borderColor: border }, animatedStyle]}>
        {label === 'del' ? (
          <ThemedText type="defaultSemiBold">⌫</ThemedText>
        ) : (
          <ThemedText type="title" style={[styles.keyLabel, { color: text }]}>
            {label}
          </ThemedText>
        )}
      </Animated.View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  dotsRow: {
    flexDirection: 'row',
    justifyContent: 'center',
    gap: Spacing.md,
    marginBottom: Spacing.xl,
  },
  dot: {
    width: 18,
    height: 18,
    borderRadius: Radius.full,
    borderWidth: 2,
  },
  grid: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'center',
    gap: Spacing.md,
    maxWidth: 3 * 72 + 2 * Spacing.md,
    alignSelf: 'center',
  },
  key: {
    width: 72,
    height: 72,
    borderRadius: Radius.full,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  keyHidden: {
    borderWidth: 0,
    backgroundColor: 'transparent',
  },
  keyLabel: {
    fontSize: 24,
    lineHeight: 28,
  },
});
