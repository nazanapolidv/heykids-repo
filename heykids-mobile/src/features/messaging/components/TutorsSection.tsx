import { useFocusEffect } from '@react-navigation/native';
import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';

import { messagingService } from '@/features/messaging/api/messagingService';
import { ChatModal } from '@/features/messaging/components/ChatModal';
import type { AdultCounterpart } from '@/features/messaging/types';
import { ApiError } from '@/shared/api/apiClient';
import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, RiskColors, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// "Mis tutores": los adultos con los que el chico puede chatear (M4.5).
// La lista sale de GET /messaging/adult-counterparts/ — nunca del endpoint
// administrativo de Families. Si todavía no hay conversación, se crea al
// tocar al tutor (resolve); el backend revalida la autorización al enviar.

function formatLastMessageAt(iso: string): string {
  return new Date(iso).toLocaleString([], { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}

interface ActiveChat {
  conversationId: string;
  alias: string;
  communicationEnabled: boolean;
}

export function TutorsSection() {
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  const [tutors, setTutors] = useState<AdultCounterpart[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const isLoadingMoreRef = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [openingAdultId, setOpeningAdultId] = useState<string | null>(null);
  const [openError, setOpenError] = useState<string | null>(null);
  const [activeChat, setActiveChat] = useState<ActiveChat | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const page = await messagingService.listAdultCounterparts();
      setTutors(page.results);
      setNextCursor(page.nextCursor);
      setHasMore(page.hasMore);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.');
    } finally {
      setIsLoading(false);
    }
  }, []);

  // Las tabs quedan montadas: refrescar cada vez que "Chats" recupera el foco.
  useFocusEffect(
    useCallback(() => {
      load();
    }, [load])
  );

  async function loadMore() {
    // La guarda real es la ref: `isLoadingMore` es estado y dos llamadas antes
    // del siguiente render lo ven en false las dos (página repetida).
    if (!hasMore || isLoadingMoreRef.current || !nextCursor) return;
    isLoadingMoreRef.current = true;
    setIsLoadingMore(true);
    try {
      const page = await messagingService.listAdultCounterparts(nextCursor);
      setTutors((prev) => [...prev, ...page.results]);
      setNextCursor(page.nextCursor);
      setHasMore(page.hasMore);
    } catch {
      // Se puede reintentar con el mismo botón.
    } finally {
      isLoadingMoreRef.current = false;
      setIsLoadingMore(false);
    }
  }

  async function handlePress(tutor: AdultCounterpart) {
    if (openingAdultId) return;
    setOpenError(null);

    if (tutor.conversationId) {
      setActiveChat({
        conversationId: tutor.conversationId,
        alias: tutor.alias,
        communicationEnabled: tutor.communicationEnabled,
      });
      return;
    }

    if (!tutor.communicationEnabled) return;

    setOpeningAdultId(tutor.adultId);
    try {
      const conversation = await messagingService.resolveAdultConversation(tutor.adultId);
      setActiveChat({ conversationId: conversation.id, alias: tutor.alias, communicationEnabled: true });
    } catch (err) {
      setOpenError(err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.');
    } finally {
      setOpeningAdultId(null);
    }
  }

  function subtitle(tutor: AdultCounterpart): string {
    if (!tutor.communicationEnabled) return 'Por ahora no podés chatear con esta persona';
    if (tutor.lastMessageAt) return formatLastMessageAt(tutor.lastMessageAt);
    return 'Tocá para escribirle';
  }

  return (
    <View style={styles.section}>
      <ThemedText type="defaultSemiBold">Mis tutores</ThemedText>

      {isLoading ? (
        <ActivityIndicator color={BrandColors.primary} />
      ) : error ? (
        <ThemedText style={styles.errorText}>{error}</ThemedText>
      ) : tutors.length === 0 ? (
        <ThemedText style={{ color: textMuted }}>Todavía no tenés tutores vinculados.</ThemedText>
      ) : (
        <>
          {tutors.map((tutor) => {
            const isOpening = openingAdultId === tutor.adultId;
            const isDisabled = !tutor.communicationEnabled && !tutor.conversationId;
            return (
              <Pressable
                key={tutor.adultId}
                onPress={() => handlePress(tutor)}
                disabled={isDisabled || openingAdultId !== null}
                style={[
                  styles.row,
                  { backgroundColor: surface, borderColor: border },
                  isDisabled && styles.rowDisabled,
                ]}
              >
                <View style={{ flex: 1 }}>
                  <ThemedText style={[styles.alias, { color: text }]}>@{tutor.alias}</ThemedText>
                  <ThemedText style={{ color: textMuted, fontSize: 13 }}>{subtitle(tutor)}</ThemedText>
                </View>
                {isOpening ? <ActivityIndicator color={BrandColors.primary} /> : null}
              </Pressable>
            );
          })}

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

      {openError ? <ThemedText style={styles.errorText}>{openError}</ThemedText> : null}

      <ChatModal
        visible={activeChat !== null}
        conversationId={activeChat?.conversationId ?? null}
        counterpartAlias={activeChat?.alias ?? ''}
        communicationEnabled={activeChat?.communicationEnabled ?? false}
        channel="adult"
        onClose={() => {
          setActiveChat(null);
          load();
        }}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  section: {
    gap: Spacing.sm,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    borderWidth: 1,
    borderRadius: Radius.md,
    padding: Spacing.md,
  },
  rowDisabled: {
    opacity: 0.55,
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
