import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';

import { ThemedText } from '@/shared/components/themed-text';
import { IconSymbol } from '@/shared/components/ui/icon-symbol';
import { BrandColors, FontFamily, Radius, RiskColors, Spacing } from '@/shared/constants/theme';
import { formatDateTime } from '@/shared/format/formatDateTime';
import { useAppActive } from '@/shared/hooks/useAppActive';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

import { supervisionService } from '../api/supervisionService';
import { conversationTypeLabel } from '../conversationTypeLabel';
import { describeSupervisionError, isNotAvailable } from '../errors';
import type { SupervisedConversation } from '../types';

interface ChildConversationsProps {
  childId: string;
  childAlias: string;
  onOpen: (conversation: SupervisedConversation) => void;
}

// El listado no es un snapshot: al pedir la página siguiente se reconcilia por
// id para no duplicar filas si algo cambió entre páginas.
function mergeConversations(current: SupervisedConversation[], incoming: SupervisedConversation[]) {
  const byId = new Map(current.map((conversation) => [conversation.id, conversation]));
  for (const conversation of incoming) byId.set(conversation.id, conversation);
  return Array.from(byId.values());
}

// Conversaciones de UN hijo. Quien lo usa le pone key = id del hijo: cambiar de
// hijo monta una instancia nueva (sin lista ni cursor del anterior), así una
// respuesta tardía del hijo anterior no puede repoblar la pantalla (M8 §8).
// Al volver a primer plano se vuelve a pedir: la tutela pudo cambiar.
export function ChildConversations({ childId, childAlias, onOpen }: ChildConversationsProps) {
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  const [conversations, setConversations] = useState<SupervisedConversation[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [moreError, setMoreError] = useState<string | null>(null);
  const isMounted = useRef(true);
  const isLoadingMoreRef = useRef(false);

  useEffect(() => {
    isMounted.current = true;
    return () => {
      isMounted.current = false;
    };
  }, []);

  // `silent`: al revalidar se deja la lista visible mientras llega la nueva.
  const load = useCallback(
    async (silent = false) => {
      if (!silent) setIsLoading(true);
      try {
        const page = await supervisionService.listConversations(childId);
        if (!isMounted.current) return;
        setConversations(page.results);
        setNextCursor(page.hasMore ? page.nextCursor : null);
        setLoadError(null);
        setMoreError(null);
      } catch (error) {
        if (!isMounted.current) return;
        // Sin acceso no queda nada a la vista. Un fallo de red al revalidar
        // tampoco deja datos que ya no se pudieron confirmar.
        setConversations([]);
        setNextCursor(null);
        setLoadError(error);
      } finally {
        if (isMounted.current) setIsLoading(false);
      }
    },
    [childId]
  );

  useEffect(() => {
    load();
  }, [load]);

  useAppActive(useCallback(() => void load(true), [load]));

  async function loadMore() {
    if (!nextCursor || isLoadingMoreRef.current) return;
    isLoadingMoreRef.current = true;
    setMoreError(null);
    setIsLoadingMore(true);
    try {
      const page = await supervisionService.listConversations(childId, nextCursor);
      if (!isMounted.current) return;
      setConversations((prev) => mergeConversations(prev, page.results));
      setNextCursor(page.hasMore ? page.nextCursor : null);
    } catch (error) {
      if (!isMounted.current) return;
      if (isNotAvailable(error)) {
        setConversations([]);
        setNextCursor(null);
        setLoadError(error);
      } else {
        setMoreError(describeSupervisionError(error));
      }
    } finally {
      isLoadingMoreRef.current = false;
      if (isMounted.current) setIsLoadingMore(false);
    }
  }

  if (isLoading) return <ActivityIndicator color={BrandColors.primary} style={{ marginTop: Spacing.lg }} />;

  if (loadError) {
    // Función apagada o sin acceso: no hay nada que reintentar.
    if (isNotAvailable(loadError)) {
      return (
        <ThemedText accessibilityRole="text" style={{ color: textMuted }}>
          {describeSupervisionError(loadError)}
        </ThemedText>
      );
    }
    return (
      <View style={styles.errorBox}>
        <ThemedText style={styles.errorText}>{describeSupervisionError(loadError)}</ThemedText>
        <Pressable onPress={() => load()} hitSlop={8}>
          <ThemedText style={styles.retry}>Reintentar</ThemedText>
        </Pressable>
      </View>
    );
  }

  return (
    <View style={styles.list}>
      {conversations.length === 0 ? (
        <ThemedText style={{ color: textMuted }}>@{childAlias} todavía no tiene conversaciones.</ThemedText>
      ) : null}

      {conversations.map((conversation) => (
        <Pressable
          key={conversation.id}
          onPress={() => onOpen(conversation)}
          accessibilityRole="button"
          accessibilityLabel={`Leer la conversación con @${conversation.counterpartAlias}`}
          style={({ pressed }) => [
            styles.row,
            { backgroundColor: surface, borderColor: border },
            pressed && { opacity: 0.7 },
          ]}
        >
          <View style={styles.avatar}>
            <ThemedText style={styles.avatarText}>{conversation.counterpartAlias.slice(0, 1).toUpperCase()}</ThemedText>
          </View>
          <View style={styles.rowText}>
            <ThemedText style={[styles.alias, { color: text }]} numberOfLines={1}>
              {/* «Chat con»: deja claro que es la otra persona del chat, no el hijo. */}
              Chat con @{conversation.counterpartAlias}
            </ThemedText>
            <ThemedText style={[styles.meta, { color: textMuted }]}>
              {conversationTypeLabel(conversation.conversationType)} ·{' '}
              {conversation.lastMessageAt
                ? `Última actividad ${formatDateTime(conversation.lastMessageAt)}`
                : 'Todavía sin mensajes'}
            </ThemedText>
          </View>
          <IconSymbol name="chevron.right" size={20} color={textMuted} />
        </Pressable>
      ))}

      {moreError ? <ThemedText style={styles.errorText}>{moreError}</ThemedText> : null}

      {nextCursor ? (
        <Pressable onPress={loadMore} disabled={isLoadingMore} style={styles.loadMore}>
          {isLoadingMore ? (
            <ActivityIndicator color={BrandColors.primary} />
          ) : (
            <ThemedText style={{ color: textMuted }}>Cargar más conversaciones</ThemedText>
          )}
        </Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  list: {
    gap: Spacing.sm,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.md,
    borderWidth: 1,
    borderRadius: Radius.md,
    padding: Spacing.md,
  },
  avatar: {
    width: 40,
    height: 40,
    borderRadius: Radius.full,
    backgroundColor: BrandColors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatarText: {
    color: '#ffffff',
    fontFamily: FontFamily.extraBold,
  },
  rowText: {
    flex: 1,
    minWidth: 0,
  },
  alias: {
    fontFamily: FontFamily.extraBold,
    fontSize: 16,
  },
  meta: {
    fontSize: 13,
    lineHeight: 18,
  },
  loadMore: {
    alignItems: 'center',
    paddingVertical: Spacing.sm,
  },
  errorBox: {
    gap: Spacing.xs,
  },
  errorText: {
    color: RiskColors.red,
  },
  retry: {
    color: BrandColors.primary,
    fontFamily: FontFamily.extraBold,
  },
});
