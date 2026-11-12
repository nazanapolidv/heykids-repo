import { useFocusEffect } from '@react-navigation/native';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { useAuth } from '@/features/auth/context/AuthContext';
import { ChatModal } from '@/features/messaging/components/ChatModal';
import { SupervisionNotice } from '@/features/messaging/components/SupervisionNotice';
import { TutorsSection } from '@/features/messaging/components/TutorsSection';
import { useSupervisionNoticeSeen } from '@/features/messaging/hooks/useSupervisionNoticeSeen';
import { useMessagingRealtime } from '@/features/messaging/realtime/MessagingRealtimeProvider';
import { messagingService } from '@/features/messaging/api/messagingService';
import type { ConversationSummary } from '@/features/messaging/types';
import { ApiError } from '@/shared/api/apiClient';
import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, RiskColors, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Lista de conversaciones real contra M4 (docs/m4-messaging.md). Para
// empezar un chat nuevo hay que ir a Contactos y tocar "Chatear" en un
// contacto activo — acá solo se listan las que ya existen.

function formatLastMessageAt(iso: string | null): string {
  if (!iso) return 'Sin mensajes todavía';
  return new Date(iso).toLocaleString([], { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}

export default function ChatsScreen() {
  const background = useThemeColor({}, 'background');
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const isLoadingMoreRef = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [activeConversation, setActiveConversation] = useState<ConversationSummary | null>(null);

  const { subscribe: subscribeToMessages } = useMessagingRealtime();
  const { session } = useAuth();
  const { shouldShow: noticeShouldShow, markSeen: markNoticeSeen } = useSupervisionNoticeSeen(session?.user.id);

  // `silent` evita el spinner cuando se refresca por un evento en vivo.
  const load = useCallback(async (silent = false) => {
    if (!silent) setIsLoading(true);
    setError(null);
    try {
      const page = await messagingService.listConversations();
      setConversations(page.results);
      setNextCursor(page.nextCursor);
      setHasMore(page.hasMore);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.');
    } finally {
      setIsLoading(false);
    }
  }, []);

  // Las tabs quedan montadas en memoria — sin esto, volver a "Chats" desde
  // otra tab nunca vería una conversación nueva creada mientras tanto.
  useFocusEffect(
    useCallback(() => {
      load();
    }, [load])
  );

  // Un mensaje nuevo (o una conversación nueva) actualiza la lista sin
  // esperar a que el chico salga y vuelva a entrar. Se agrupan ráfagas.
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | null = null;
    const off = subscribeToMessages(() => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        void load(true);
      }, 400);
    });
    return () => {
      off();
      if (timer) clearTimeout(timer);
    };
  }, [subscribeToMessages, load]);

  async function loadMore() {
    // La guarda real es la ref: `isLoadingMore` es estado y dos llamadas antes
    // del siguiente render lo ven en false las dos (página repetida).
    if (!hasMore || isLoadingMoreRef.current || !nextCursor) return;
    isLoadingMoreRef.current = true;
    setIsLoadingMore(true);
    try {
      const page = await messagingService.listConversations(nextCursor);
      setConversations((prev) => [...prev, ...page.results]);
      setNextCursor(page.nextCursor);
      setHasMore(page.hasMore);
    } finally {
      isLoadingMoreRef.current = false;
      setIsLoadingMore(false);
    }
  }

  return (
    <>
      <ScrollView style={{ backgroundColor: background }} contentContainerStyle={styles.container}>
        <ThemedText type="title">Chats</ThemedText>

        {/* Solo la primera vez; después queda en Perfil (R-03). */}
        {noticeShouldShow ? <SupervisionNotice onDismiss={markNoticeSeen} /> : null}

        <TutorsSection />

        <ThemedText type="defaultSemiBold">Mis amigos</ThemedText>

        {isLoading ? (
          <ActivityIndicator color={BrandColors.primary} style={{ marginTop: Spacing.xl }} />
        ) : error ? (
          <ThemedText style={styles.errorText}>{error}</ThemedText>
        ) : conversations.length === 0 ? (
          <ThemedText style={{ color: textMuted }}>
            Todavía no tenés conversaciones. Andá a Contactos y empezá a chatear con alguien.
          </ThemedText>
        ) : (
          <>
            {conversations.map((conversation) => (
              <Pressable
                key={conversation.id}
                onPress={() => setActiveConversation(conversation)}
                style={[styles.row, { backgroundColor: surface, borderColor: border }]}
              >
                <View style={{ flex: 1 }}>
                  <ThemedText style={[styles.alias, { color: text }]}>@{conversation.counterpartAlias}</ThemedText>
                  <ThemedText style={{ color: textMuted, fontSize: 13 }}>
                    {conversation.communicationEnabled
                      ? formatLastMessageAt(conversation.lastMessageAt)
                      : 'Ya no podés comunicarte con este contacto'}
                  </ThemedText>
                </View>
              </Pressable>
            ))}

            {hasMore ? (
              <Pressable onPress={loadMore} disabled={isLoadingMore} style={styles.loadMore}>
                {isLoadingMore ? (
                  <ActivityIndicator color={BrandColors.primary} />
                ) : (
                  <ThemedText style={{ color: textMuted }}>Cargar más</ThemedText>
                )}
              </Pressable>
            ) : null}
          </>
        )}
      </ScrollView>

      <ChatModal
        visible={activeConversation !== null}
        conversationId={activeConversation?.id ?? null}
        counterpartAlias={activeConversation?.counterpartAlias ?? ''}
        communicationEnabled={activeConversation?.communicationEnabled ?? false}
        onClose={() => {
          setActiveConversation(null);
          load();
        }}
      />
    </>
  );
}

const styles = StyleSheet.create({
  container: {
    padding: Spacing.lg,
    gap: Spacing.md,
  },
  row: {
    borderWidth: 1,
    borderRadius: Radius.md,
    padding: Spacing.md,
  },
  alias: {
    fontFamily: FontFamily.extraBold,
    fontSize: 16,
  },
  loadMore: {
    alignItems: 'center',
    paddingVertical: Spacing.sm,
  },
  errorText: {
    color: RiskColors.red,
  },
});
