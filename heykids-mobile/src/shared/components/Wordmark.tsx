import { StyleSheet, View } from 'react-native';
import Svg, { Circle, Path } from 'react-native-svg';

import { BrandColors, FontFamily, Spacing } from '@/shared/constants/theme';
import { ThemedText } from './themed-text';

// Espejo exacto de heykids-web/src/shared/components/{Wordmark,HeyKidsLogo}
// — mismo isotipo (dos círculos + sonrisa) y mismo tratamiento tipográfico
// ("HeyKids" en celeste, el "!" en naranja).

interface WordmarkProps {
  size?: number;
}

export function Wordmark({ size = 36 }: WordmarkProps) {
  const fontSize = Math.round(size * 0.61); // 22/36 de la proporción original en Web

  return (
    <View style={styles.row}>
      <Svg width={size} height={size} viewBox="0 0 64 64">
        <Circle cx="26" cy="32" r="20" fill={BrandColors.primary} opacity={0.55} />
        <Circle cx="38" cy="32" r="20" fill={BrandColors.primary} />
        <Path d="M28 34 Q38 44 48 34" stroke="#ffffff" strokeWidth={3} strokeLinecap="round" fill="none" />
      </Svg>
      <ThemedText style={[styles.text, { fontSize, color: BrandColors.primary }]}>
        HeyKids<ThemedText style={[styles.text, { fontSize, color: BrandColors.brandOrange }]}>!</ThemedText>
      </ThemedText>
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
  },
  text: {
    fontFamily: FontFamily.extraBold,
    letterSpacing: -0.5,
  },
});
