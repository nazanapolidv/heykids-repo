import { StyleSheet, View } from 'react-native';

import { ThemedText } from '@/shared/components/themed-text';
import { IconSymbol } from '@/shared/components/ui/icon-symbol';
import { BrandColors, Radius, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Aviso permanente que pide el contrato M8: con tutela vigente se puede leer
// TODO el historial de un hijo, también lo que habla con el otro tutor. Se ve
// siempre que hay contenido supervisado, no una sola vez. Mismo texto que en
// el Web. `variant="thread"` es la versión de una línea para dentro de un hilo.

const FULL_TEXT =
  'Los tutores con tutela vigente de un hijo pueden leer todo su historial de conversaciones, incluidas las que mantiene con el otro tutor. Es solo de lectura: no se puede enviar, editar ni borrar mensajes.';
const THREAD_TEXT = 'Solo lectura. Los tutores con tutela vigente pueden leer este chat.';

interface SupervisionNoticeProps {
  variant?: 'full' | 'thread';
}

export function SupervisionNotice({ variant = 'full' }: SupervisionNoticeProps) {
  const surface = useThemeColor({}, 'surface');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');
  const isThread = variant === 'thread';

  return (
    <View
      accessible
      style={[
        styles.notice,
        isThread
          ? [styles.thread, { borderColor: border }]
          : [styles.full, { backgroundColor: surface, borderColor: border }],
      ]}
    >
      <IconSymbol name="eye.fill" size={isThread ? 14 : 18} color={BrandColors.primaryDark} />
      <ThemedText style={[styles.text, { color: textMuted }, isThread ? styles.threadText : styles.fullText]}>
        {isThread ? THREAD_TEXT : FULL_TEXT}
      </ThemedText>
    </View>
  );
}

const styles = StyleSheet.create({
  notice: {
    flexDirection: 'row',
    gap: Spacing.sm,
  },
  full: {
    alignItems: 'flex-start',
    borderWidth: 1,
    borderRadius: Radius.md,
    padding: Spacing.md,
  },
  thread: {
    alignItems: 'center',
    justifyContent: 'center',
    borderBottomWidth: 1,
    paddingVertical: Spacing.xs,
    paddingHorizontal: Spacing.lg,
  },
  text: {
    fontSize: 13,
    lineHeight: 18,
  },
  fullText: {
    flex: 1,
  },
  threadText: {
    flexShrink: 1,
    fontSize: 12,
  },
});
