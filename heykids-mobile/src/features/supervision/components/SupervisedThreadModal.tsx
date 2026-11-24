import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Modal, Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, RiskColors, Spacing } from '@/shared/constants/theme';
import { formatDateTime } from '@/shared/format/formatDateTime';
import { useAppActive } from '@/shared/hooks/useAppActive';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

import { supervisionService } from '../api/supervisionService';
import { conversationTypeLabel } from '../conversationTypeLabel';
import { describeSupervisionError, isNotAvailable } from '../errors';
import type { SupervisedConversation, SupervisedMessage } from '../types';
import { PrivacyCover } from './PrivacyCover';
import { SupervisionNotice } from './SupervisionNotice';

// Hilo de una conversación del hijo, de solo lectura (R-03). Los mensajes se
// muestran DESCIFRADOS, así que:
// - solo viven en el estado de este modal: sin caché, sin storage, sin logs;
// - no hay polling: se actualiza a pedido ("Actualizar") y al volver a primer
//   plano, para no seguir leyendo contenido sensible si nadie mira;
// - fuera de primer plano el contenido se tapa (ver PrivacyCover);
// - si se pierde el acceso (tutela revocada) se descarta todo lo mostrado;
// - cada conversación tiene su propio estado (key), así una respuesta tardía
//   de otra no puede llegar a esta.

const MAX_CATCH_UP_PAGES = 5;

function mergeMessages(current: SupervisedMessage[], incoming: SupervisedMessage[]): SupervisedMessage[] {
  const byId = new Map(current.map((message) => [message.id, message]));
  for (const message of incoming) byId.set(message.id, message);
  return Array.from(byId.values()).sort((a, b) => a.sequence - b.sequence);
}

interface SupervisedThreadModalProps {
  childId: string;
  childAlias: string;
  // null = cerrado.
  conversation: SupervisedConversation | null;
  onClose: () => void;
  // El servidor dijo que ya no hay acceso (404/403): quien lo abrió tiene que
  // revalidar lo que muestra detrás (hijos y conversaciones).
  onAccessLost?: () => void;
  // Se abrió desde una alerta: avisa que un mensaje bloqueado no está en el historial.
  fromAlert?: boolean;
}

export function SupervisedThreadModal({
  childId,
  childAlias,
  conversation,
  onClose,
  onAccessLost,
  fromAlert = false,
}: SupervisedThreadModalProps) {
  return (
    <Modal visible={conversation !== null} animationType="slide" onRequestClose={onClose}>
      {conversation ? (
        <SupervisedThread
          key={`${childId}:${conversation.id}`}
          childId={childId}
          childAlias={childAlias}
          summary={conversation}
          onClose={onClose}
          onAccessLost={onAccessLost}
          fromAlert={fromAlert}
        />
      ) : null}
    </Modal>
  );
}

interface SupervisedThreadProps {
  childId: string;
  childAlias: string;
  summary: SupervisedConversation;
  onClose: () => void;
  onAccessLost?: () => void;
  fromAlert: boolean;
}

function SupervisedThread({ childId, childAlias, summary, onClose, onAccessLost, fromAlert }: SupervisedThreadProps) {
  const background = useThemeColor({}, 'background');
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  const conversationId = summary.id;
  const [conversation, setConversation] = useState<SupervisedConversation>(summary);
  const [messages, setMessages] = useState<SupervisedMessage[]>([]);
  const [olderCursor, setOlderCursor] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingOlder, setIsLoadingOlder] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  const isMounted = useRef(true);
  const scrollRef = useRef<ScrollView>(null);
  const messagesRef = useRef<SupervisedMessage[]>([]);
  const isRefreshingRef = useRef(false);

  useEffect(() => {
    isMounted.current = true;
    return () => {
      isMounted.current = false;
    };
  }, []);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  const lastMessageId = messages[messages.length - 1]?.id;
  useEffect(() => {
    if (lastMessageId) requestAnimationFrame(() => scrollRef.current?.scrollToEnd({ animated: false }));
  }, [lastMessageId]);

  const onAccessLostRef = useRef(onAccessLost);
  useEffect(() => {
    onAccessLostRef.current = onAccessLost;
  }, [onAccessLost]);

  // Perdió el acceso (o la función se apagó): no puede quedar contenido a la vista.
  const dropContent = useCallback((error: unknown) => {
    setMessages([]);
    setOlderCursor(null);
    setLoadError(error);
    if (isNotAvailable(error)) onAccessLostRef.current?.();
  }, []);

  const load = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const [detail, page] = await Promise.all([
        supervisionService.getConversation(childId, conversationId),
        supervisionService.listMessages(childId, conversationId),
      ]);
      if (!isMounted.current) return;
      setConversation(detail);
      setMessages(page.results);
      setOlderCursor(page.hasMore ? page.nextCursor : null);
    } catch (error) {
      if (isMounted.current) dropContent(error);
    } finally {
      if (isMounted.current) setIsLoading(false);
    }
  }, [childId, conversationId, dropContent]);

  useEffect(() => {
    load();
  }, [load]);

  async function loadOlder() {
    if (!olderCursor || isLoadingOlder) return;
    setHistoryError(null);
    setIsLoadingOlder(true);
    try {
      const page = await supervisionService.listMessages(childId, conversationId, { before: olderCursor });
      if (!isMounted.current) return;
      setMessages((prev) => mergeMessages(prev, page.results));
      setOlderCursor(page.hasMore ? page.nextCursor : null);
    } catch (error) {
      if (!isMounted.current) return;
      if (isNotAvailable(error)) dropContent(error);
      else setHistoryError(describeSupervisionError(error));
    } finally {
      if (isMounted.current) setIsLoadingOlder(false);
    }
  }

  // Trae lo que llegó después del último mensaje que se ve (hasta N páginas).
  // También confirma que el acceso sigue vigente: un 404 descarta todo.
  const refresh = useCallback(async () => {
    if (isRefreshingRef.current) return;
    isRefreshingRef.current = true;
    setRefreshError(null);
    setIsRefreshing(true);
    try {
      const current = messagesRef.current;
      let cursor = current[current.length - 1]?.cursor;
      for (let i = 0; i < MAX_CATCH_UP_PAGES; i++) {
        const result = await supervisionService.listMessages(childId, conversationId, cursor ? { after: cursor } : {});
        if (!isMounted.current) return;
        if (result.results.length === 0) break;
        setMessages((prev) => mergeMessages(prev, result.results));
        cursor = result.results[result.results.length - 1].cursor;
        if (!result.hasMore) break;
      }
    } catch (error) {
      if (!isMounted.current) return;
      if (isNotAvailable(error)) dropContent(error);
      else setRefreshError(describeSupervisionError(error));
    } finally {
      isRefreshingRef.current = false;
      if (isMounted.current) setIsRefreshing(false);
    }
  }, [childId, conversationId, dropContent]);

  const isActive = useAppActive(
    useCallback(() => {
      // Si no hay nada cargado (falló o se perdió el acceso) no se revalida
      // solo: el tutor decide si reintenta.
      if (messagesRef.current.length > 0) void refresh();
    }, [refresh])
  );

  const childLabel = `@${childAlias}`;
  const counterpartLabel = `@${conversation.counterpartAlias}`;

  return (
    <View style={[styles.container, { backgroundColor: background }]}>
      <View style={[styles.header, { borderColor: border }]}>
        <Pressable onPress={onClose} hitSlop={12} accessibilityRole="button">
          <ThemedText style={styles.back}>Volver</ThemedText>
        </Pressable>
        <View style={styles.headerText}>
          <ThemedText style={[styles.headerTitle, { color: text }]} numberOfLines={1}>
            Chat con {counterpartLabel}
          </ThemedText>
          <ThemedText style={[styles.headerSubtitle, { color: textMuted }]} numberOfLines={2}>
            {conversationTypeLabel(conversation.conversationType)} · de {childLabel}
          </ThemedText>
        </View>
        <View style={{ width: 48 }} />
      </View>

      <SupervisionNotice variant="thread" />

      {/* M8.8: si la alerta salió de un envío bloqueado, ese mensaje no está en el historial. */}
      {fromAlert ? (
        <ThemedText accessibilityRole="text" style={[styles.alertNote, { color: text }]}>
          Esta es la conversación donde se registró la alerta. Si el mensaje que la originó fue bloqueado, no aparece en
          el historial.
        </ThemedText>
      ) : null}

      {isLoading ? (
        <ActivityIndicator color={BrandColors.primary} style={{ marginTop: Spacing.xl }} />
      ) : loadError !== null ? (
        <View style={styles.statusBox}>
          {isNotAvailable(loadError) ? (
            <ThemedText style={{ color: textMuted, textAlign: 'center' }}>
              {describeSupervisionError(loadError)}
            </ThemedText>
          ) : (
            <>
              <ThemedText style={[styles.errorText, { textAlign: 'center' }]}>
                {describeSupervisionError(loadError)}
              </ThemedText>
              <Pressable onPress={load} hitSlop={8}>
                <ThemedText style={styles.link}>Reintentar</ThemedText>
              </Pressable>
            </>
          )}
        </View>
      ) : (
        <>
          <ScrollView ref={scrollRef} contentContainerStyle={styles.messagesList}>
            {olderCursor ? (
              <Pressable onPress={loadOlder} disabled={isLoadingOlder} style={styles.loadOlder}>
                {isLoadingOlder ? (
                  <ActivityIndicator color={BrandColors.primary} />
                ) : (
                  <ThemedText style={{ color: textMuted }}>Cargar mensajes anteriores</ThemedText>
                )}
              </Pressable>
            ) : null}
            {historyError ? <ThemedText style={styles.errorText}>{historyError}</ThemedText> : null}

            {messages.length === 0 ? (
              <ThemedText style={{ color: textMuted, textAlign: 'center', marginTop: Spacing.xl }}>
                Todavía no hay mensajes en esta conversación.
              </ThemedText>
            ) : (
              messages.map((message) => {
                // El hijo a la derecha, la otra persona a la izquierda.
                const fromChild = message.senderId === childId;
                return (
                  <View
                    key={message.id}
                    style={[
                      styles.bubble,
                      fromChild
                        ? [styles.bubbleChild, { backgroundColor: BrandColors.primaryDark }]
                        : [styles.bubbleOther, { backgroundColor: surface, borderColor: border }],
                    ]}
                  >
                    <ThemedText style={[styles.sender, { color: fromChild ? 'rgba(255,255,255,0.85)' : textMuted }]}>
                      {fromChild ? childLabel : counterpartLabel}
                    </ThemedText>
                    <ThemedText style={{ color: fromChild ? '#ffffff' : text }}>{message.body}</ThemedText>
                    <ThemedText
                      style={[styles.bubbleTime, { color: fromChild ? 'rgba(255,255,255,0.75)' : textMuted }]}
                    >
                      {formatDateTime(message.createdAt)}
                    </ThemedText>
                  </View>
                );
              })
            )}
          </ScrollView>

          {refreshError ? (
            <ThemedText style={[styles.errorText, styles.refreshError]}>{refreshError}</ThemedText>
          ) : null}

          <View style={[styles.toolbar, { borderColor: border }]}>
            <Pressable
              onPress={refresh}
              disabled={isRefreshing}
              accessibilityRole="button"
              style={({ pressed }) => [styles.refreshButton, pressed && { opacity: 0.7 }]}
            >
              {isRefreshing ? (
                <ActivityIndicator color={BrandColors.primary} />
              ) : (
                <ThemedText style={styles.link}>Actualizar</ThemedText>
              )}
            </Pressable>
            <ThemedText style={[styles.hint, { color: textMuted }]}>
              No se actualiza solo: tocá para ver mensajes nuevos.
            </ThemedText>
          </View>
        </>
      )}

      {!isActive ? <PrivacyCover /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.sm,
    paddingHorizontal: Spacing.lg,
    paddingTop: Spacing.xl,
    paddingBottom: Spacing.md,
    borderBottomWidth: 1,
  },
  back: {
    color: BrandColors.primary,
    fontFamily: FontFamily.extraBold,
  },
  headerText: {
    flex: 1,
    alignItems: 'center',
    minWidth: 0,
  },
  headerTitle: {
    fontFamily: FontFamily.extraBold,
    fontSize: 16,
  },
  headerSubtitle: {
    fontSize: 12,
    lineHeight: 16,
    textAlign: 'center',
  },
  alertNote: {
    marginHorizontal: Spacing.lg,
    marginTop: Spacing.sm,
    padding: Spacing.sm,
    borderRadius: Radius.md,
    borderWidth: 1,
    borderColor: 'rgba(41,198,232,0.3)',
    backgroundColor: 'rgba(41,198,232,0.08)',
    fontSize: 13,
    lineHeight: 18,
  },
  statusBox: {
    alignItems: 'center',
    gap: Spacing.sm,
    padding: Spacing.xl,
  },
  messagesList: {
    padding: Spacing.lg,
    gap: Spacing.sm,
  },
  loadOlder: {
    alignItems: 'center',
    paddingVertical: Spacing.sm,
  },
  bubble: {
    maxWidth: '80%',
    borderRadius: Radius.lg,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.md,
    gap: 2,
  },
  bubbleChild: {
    alignSelf: 'flex-end',
    borderBottomRightRadius: Radius.sm,
  },
  bubbleOther: {
    alignSelf: 'flex-start',
    borderBottomLeftRadius: Radius.sm,
    borderWidth: 1,
  },
  sender: {
    fontSize: 12,
    lineHeight: 16,
    fontFamily: FontFamily.extraBold,
  },
  bubbleTime: {
    fontSize: 11,
    lineHeight: 14,
    alignSelf: 'flex-end',
  },
  toolbar: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.md,
    padding: Spacing.md,
    borderTopWidth: 1,
  },
  refreshButton: {
    borderWidth: 2,
    borderColor: BrandColors.primary,
    borderRadius: Radius.full,
    paddingVertical: Spacing.xs,
    paddingHorizontal: Spacing.md,
    minWidth: 110,
    alignItems: 'center',
  },
  hint: {
    flex: 1,
    fontSize: 12,
    lineHeight: 16,
  },
  link: {
    color: BrandColors.primary,
    fontFamily: FontFamily.extraBold,
  },
  errorText: {
    color: RiskColors.red,
  },
  refreshError: {
    paddingHorizontal: Spacing.lg,
  },
});
