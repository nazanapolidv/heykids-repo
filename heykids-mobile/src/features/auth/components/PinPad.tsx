import { Pressable, StyleSheet, View } from 'react-native';

import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, Radius, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Teclado numérico para el login infantil (PIN + dispositivo asociado).
// El Manifiesto/v1.docx no especifican una longitud de PIN exacta — 4
// dígitos es un valor por defecto razonable, no un dato confirmado en la
// documentación.
export const PIN_LENGTH = 4;

const KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '', '0', 'del'] as const;

interface PinPadProps {
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}

export function PinPad({ value, onChange, disabled }: PinPadProps) {
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');

  function handlePress(key: (typeof KEYS)[number]) {
    if (disabled || key === '') return;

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
      <View style={styles.dotsRow}>
        {Array.from({ length: PIN_LENGTH }).map((_, index) => (
          <View
            key={index}
            style={[
              styles.dot,
              { borderColor: BrandColors.primary },
              index < value.length && { backgroundColor: BrandColors.primary },
            ]}
          />
        ))}
      </View>

      <View style={styles.grid}>
        {KEYS.map((key, index) => (
          <Pressable
            key={index}
            disabled={disabled || key === ''}
            onPress={() => handlePress(key)}
            style={({ pressed }) => [
              styles.key,
              { backgroundColor: surface, borderColor: border },
              key === '' && styles.keyHidden,
              pressed && key !== '' ? { opacity: 0.6 } : null,
            ]}
          >
            {key === 'del' ? (
              <ThemedText type="defaultSemiBold">⌫</ThemedText>
            ) : (
              <ThemedText type="title" style={[styles.keyLabel, { color: text }]}>
                {key}
              </ThemedText>
            )}
          </Pressable>
        ))}
      </View>
    </View>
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
