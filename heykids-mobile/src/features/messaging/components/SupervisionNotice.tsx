import { StyleSheet, View } from 'react-native';

import { ThemedText } from '@/shared/components/themed-text';
import { IconSymbol } from '@/shared/components/ui/icon-symbol';
import { BrandColors, Radius, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Aviso permanente al chico (R-03 del roadmap, docs/m8-supervision.md §2): sus
// tutores pueden leer sus chats, y lo que habla con un tutor no es confidencial
// frente a los otros. Es el espejo del aviso que ve el tutor en el Web: se
// muestra siempre que hay chats a la vista, no una sola vez.

const LIST_TEXT =
  'Tus tutores pueden leer tus chats: los que tenés con tus amigos y también los que tenés con cada tutor.';
const CHAT_TEXT = 'Tus tutores pueden leer este chat.';

interface SupervisionNoticeProps {
  // 'chat' = versión de una línea para dentro de una conversación.
  variant?: 'list' | 'chat';
}

export function SupervisionNotice({ variant = 'list' }: SupervisionNoticeProps) {
  const surface = useThemeColor({}, 'surface');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');
  const isChat = variant === 'chat';

  return (
    <View
      accessible
      style={[
        styles.notice,
        isChat ? [styles.chat, { borderColor: border }] : [styles.list, { backgroundColor: surface, borderColor: border }],
      ]}
    >
      <IconSymbol name="eye.fill" size={isChat ? 14 : 18} color={BrandColors.primaryDark} />
      <ThemedText style={[styles.text, { color: textMuted }, isChat ? styles.chatText : styles.listText]}>
        {isChat ? CHAT_TEXT : LIST_TEXT}
      </ThemedText>
    </View>
  );
}

const styles = StyleSheet.create({
  notice: {
    flexDirection: 'row',
    gap: Spacing.sm,
  },
  list: {
    alignItems: 'flex-start',
    borderWidth: 1,
    borderRadius: Radius.md,
    padding: Spacing.md,
  },
  chat: {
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
  listText: {
    flex: 1,
  },
  // Centrado junto al ícono: se achica si no entra, pero no ocupa todo el ancho.
  chatText: {
    flexShrink: 1,
    fontSize: 12,
  },
});
