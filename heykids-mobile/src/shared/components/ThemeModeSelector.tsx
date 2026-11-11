import { Pressable, StyleSheet, View } from 'react-native';

import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';
import { useThemeMode } from '@/shared/theme/ThemeModeContext';

// Selector Claro / Oscuro. Lo usan el Perfil del chico y la Cuenta del tutor.
export function ThemeModeSelector() {
  const { themeMode, setThemeMode } = useThemeMode();
  const background = useThemeColor({}, 'background');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  return (
    <View style={styles.section}>
      <ThemedText style={[styles.label, { color: textMuted }]}>Apariencia</ThemedText>
      <View style={[styles.segmented, { backgroundColor: background, borderColor: border }]}>
        <Option label="Claro" active={themeMode === 'light'} onPress={() => setThemeMode('light')} text={text} />
        <Option label="Oscuro" active={themeMode === 'dark'} onPress={() => setThemeMode('dark')} text={text} />
      </View>
    </View>
  );
}

interface OptionProps {
  label: string;
  active: boolean;
  onPress: () => void;
  text: string;
}

function Option({ label, active, onPress, text }: OptionProps) {
  return (
    <Pressable onPress={onPress} style={[styles.segment, active && { backgroundColor: BrandColors.primary }]}>
      <ThemedText style={[styles.segmentLabel, { color: active ? '#ffffff' : text }]}>{label}</ThemedText>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  section: {
    width: '100%',
    marginTop: Spacing.md,
    gap: Spacing.xs,
  },
  label: {
    fontSize: 13,
    fontFamily: FontFamily.semiBold,
  },
  segmented: {
    flexDirection: 'row',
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
});
