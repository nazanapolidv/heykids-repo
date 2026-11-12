import { Pressable, StyleSheet, View } from 'react-native';

import { ThemedText } from '@/shared/components/themed-text';
import { IconSymbol } from '@/shared/components/ui/icon-symbol';
import { BrandColors, FontFamily, Radius, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Aviso al chico (R-03 del roadmap, docs/m8-supervision.md §1.1): sus tutores
// pueden leer sus chats, y lo que habla con un tutor no es confidencial frente
// a los otros. No se muestra todo el tiempo: aparece una vez en Chats (con
// «Entendido») y queda fijo en Perfil para volver a leerlo cuando quiera.

export const SUPERVISION_NOTICE_TEXT =
  'Tus tutores pueden leer tus chats: los que tenés con tus amigos y también los que tenés con cada tutor.';

interface SupervisionNoticeProps {
  // Si se pasa, es el aviso de la primera vez: suma el botón para cerrarlo.
  onDismiss?: () => void;
}

export function SupervisionNotice({ onDismiss }: SupervisionNoticeProps) {
  const surface = useThemeColor({}, 'surface');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  return (
    <View style={[styles.notice, { backgroundColor: surface, borderColor: border }]}>
      <View accessible style={styles.body}>
        <IconSymbol name="eye.fill" size={18} color={BrandColors.primaryDark} />
        <ThemedText style={[styles.text, { color: textMuted }]}>
          {SUPERVISION_NOTICE_TEXT}
          {onDismiss ? ' Lo podés volver a ver en Perfil.' : ''}
        </ThemedText>
      </View>
      {onDismiss ? (
        <Pressable accessibilityRole="button" onPress={onDismiss} style={styles.button} hitSlop={8}>
          <ThemedText style={styles.buttonText}>Entendido</ThemedText>
        </Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  notice: {
    alignSelf: 'stretch',
    borderWidth: 1,
    borderRadius: Radius.md,
    padding: Spacing.md,
    gap: Spacing.sm,
  },
  body: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: Spacing.sm,
  },
  text: {
    flex: 1,
    fontSize: 13,
    lineHeight: 18,
  },
  button: {
    alignSelf: 'flex-end',
    paddingVertical: Spacing.xs,
    paddingHorizontal: Spacing.sm,
  },
  buttonText: {
    color: BrandColors.primaryDark,
    fontFamily: FontFamily.extraBold,
    fontSize: 14,
  },
});
