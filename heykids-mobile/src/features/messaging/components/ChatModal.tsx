import { useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  TextInput,
  View,
} from 'react-native';

import { messagingService, type ConversationChannel } from '@/features/messaging/api/messagingService';
import type { MessageItem } from '@/features/messaging/types';
import { ApiError } from '@/shared/api/apiClient';
import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, RiskColors, Shadows, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Chat 1:1 real contra M4 (docs/m4-messaging.md). El cifrado es transparente
// del lado del backend — acá solo viaja texto plano por HTTPS. Todavía sin
// WebSocket (fase 2): los mensajes nuevos se traen por polling con el
// cursor `after` del último mensaje propio, tal como está pensado el
// catch-up del contrato real.

const POLL_INTERVAL_MS = 4000;
const MAX_BODY_LENGTH = 2000;

interface ChatModalProps {
  visible: boolean;
  conversationId: string | null;
  counterpartAlias: string;
  communicationEnabled: boolean;
  // 'child' = CHILD↔CHILD (M4); 'adult' = CHILD↔tutor (M4.5).
  channel?: ConversationChannel;
  onClose: () => void;
}

function mergeNewMessages(existing: MessageItem[], incoming: MessageItem[]): MessageItem[] {
  if (incoming.length === 0) return existing;
  const knownIds = new Set(existing.map((m) => m.id));
  const fresh = incoming.filter((m) => !knownIds.has(m.id));
  if (fresh.length === 0) return existing;
  return [...existing, ...fresh].sort((a, b) => a.sequence - b.sequence);
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

export function ChatModal({
  visible,
  conversationId,
  counterpartAlias,
  communicationEnabled,
  channel = 'child',
  onClose,
}: ChatModalProps) {
  const background = useThemeColor({}, 'background');
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [hasMoreOlder, setHasMoreOlder] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingOlder, setIsLoadingOlder] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [body, setBody] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);

  const scrollRef = useRef<ScrollView>(null);

  useEffect(() => {
    if (!visible || !conversationId) return;

    let cancelled = false;
    setMessages([]);
    setError(null);
    setIsLoading(true);

    messagingService
      .listMessages(conversationId, { channel })
      .then((page) => {
        if (cancelled) return;
        setMessages(page.results);
        setHasMoreOlder(page.hasMore);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.');
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [visible, conversationId, channel]);

  useEffect(() => {
    if (!visible || !conversationId) return;

    const interval = setInterval(() => {
      setMessages((current) => {
        const latestCursor = current[current.length - 1]?.cursor;
        messagingService
          .listMessages(conversationId, { channel, ...(latestCursor ? { after: latestCursor } : {}) })
          .then((page) => {
            if (page.results.length === 0) return;
            setMessages((prev) => mergeNewMessages(prev, page.results));
          })
          .catch(() => {
            // Un poll fallido no debe interrumpir el chat — se reintenta solo.
          });
        return current;
      });
    }, POLL_INTERVAL_MS);

    return () => clearInterval(interval);
  }, [visible, conversationId, channel]);

  useEffect(() => {
    if (messages.length > 0) {
      requestAnimationFrame(() => scrollRef.current?.scrollToEnd({ animated: true }));
    }
  }, [messages.length]);

  async function handleLoadOlder() {
    if (!conversationId || !hasMoreOlder || isLoadingOlder || messages.length === 0) return;
    setIsLoadingOlder(true);
    try {
      const page = await messagingService.listMessages(conversationId, { before: messages[0].cursor, channel });
      setMessages((prev) => {
        const knownIds = new Set(prev.map((m) => m.id));
        const older = page.results.filter((m) => !knownIds.has(m.id));
        return [...older, ...prev].sort((a, b) => a.sequence - b.sequence);
      });
      setHasMoreOlder(page.hasMore);
    } catch {
      // Si falla traer historial viejo, se puede reintentar con el botón.
    } finally {
      setIsLoadingOlder(false);
    }
  }

  async function handleSend() {
    const trimmed = body.trim();
    if (!conversationId || !trimmed || isSending) return;

    setSendError(null);
    setIsSending(true);
    try {
      const sent = await messagingService.sendMessage(conversationId, trimmed, channel);
      setMessages((prev) => mergeNewMessages(prev, [sent]));
      setBody('');
    } catch (err) {
      setSendError(err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.');
    } finally {
      setIsSending(false);
    }
  }

  function handleClose() {
    setBody('');
    setSendError(null);
    onClose();
  }

  return (
    <Modal visible={visible} animationType="slide" onRequestClose={handleClose}>
      <KeyboardAvoidingView
        style={[styles.container, { backgroundColor: background }]}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      >
        <View style={[styles.header, { borderColor: border }]}>
          <Pressable onPress={handleClose} hitSlop={12}>
            <ThemedText style={{ color: BrandColors.primary, fontFamily: FontFamily.extraBold }}>Volver</ThemedText>
          </Pressable>
          <ThemedText style={[styles.headerTitle, { color: text }]}>@{counterpartAlias}</ThemedText>
          <View style={{ width: 48 }} />
        </View>

        {isLoading ? (
          <ActivityIndicator color={BrandColors.primary} style={{ marginTop: Spacing.xl }} />
        ) : error ? (
          <ThemedText style={[styles.errorText, { marginTop: Spacing.xl }]}>{error}</ThemedText>
        ) : (
          <ScrollView ref={scrollRef} contentContainerStyle={styles.messagesList}>
            {hasMoreOlder ? (
              <Pressable onPress={handleLoadOlder} disabled={isLoadingOlder} style={styles.loadOlder}>
                {isLoadingOlder ? (
                  <ActivityIndicator color={BrandColors.primary} />
                ) : (
                  <ThemedText style={{ color: textMuted }}>Cargar mensajes anteriores</ThemedText>
                )}
              </Pressable>
            ) : null}

            {messages.length === 0 ? (
              <ThemedText style={{ color: textMuted, textAlign: 'center', marginTop: Spacing.xl }}>
                Todavía no hay mensajes. ¡Escribí el primero!
              </ThemedText>
            ) : (
              messages.map((message) => (
                <View
                  key={message.id}
                  style={[
                    styles.bubble,
                    message.sentByMe
                      ? [styles.bubbleMine, { backgroundColor: BrandColors.brandOrange }]
                      : [styles.bubbleTheirs, { backgroundColor: surface }],
                  ]}
                >
                  <ThemedText style={{ color: message.sentByMe ? '#ffffff' : text }}>{message.body}</ThemedText>
                  <ThemedText
                    style={[
                      styles.bubbleTime,
                      { color: message.sentByMe ? 'rgba(255,255,255,0.75)' : textMuted },
                    ]}
                  >
                    {formatTime(message.createdAt)}
                  </ThemedText>
                </View>
              ))
            )}
          </ScrollView>
        )}

        {sendError ? <ThemedText style={[styles.errorText, styles.sendErrorText]}>{sendError}</ThemedText> : null}

        {!communicationEnabled ? (
          <View style={[styles.composerRow, { borderColor: border }]}>
            <ThemedText style={{ color: textMuted, flex: 1, textAlign: 'center' }}>
              Ya no podés comunicarte con este contacto.
            </ThemedText>
          </View>
        ) : (
          <View style={[styles.composerRow, { borderColor: border }]}>
            <TextInput
              value={body}
              onChangeText={setBody}
              editable={!isSending}
              placeholder="Escribí un mensaje..."
              placeholderTextColor={textMuted}
              multiline
              maxLength={MAX_BODY_LENGTH}
              style={[styles.composerInput, { backgroundColor: surface, color: text }]}
            />
            <Pressable
              onPress={handleSend}
              disabled={isSending || body.trim().length === 0}
              style={[
                styles.sendButton,
                (isSending || body.trim().length === 0) && styles.sendButtonDisabled,
                Shadows.ctaGlow,
              ]}
            >
              {isSending ? (
                <ActivityIndicator color="#ffffff" />
              ) : (
                <ThemedText style={{ color: '#ffffff', fontFamily: FontFamily.extraBold }}>Enviar</ThemedText>
              )}
            </Pressable>
          </View>
        )}
      </KeyboardAvoidingView>
    </Modal>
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
    paddingHorizontal: Spacing.lg,
    paddingTop: Spacing.xl,
    paddingBottom: Spacing.md,
    borderBottomWidth: 1,
  },
  headerTitle: {
    fontFamily: FontFamily.extraBold,
    fontSize: 16,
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
  bubbleMine: {
    alignSelf: 'flex-end',
    borderBottomRightRadius: Radius.sm,
  },
  bubbleTheirs: {
    alignSelf: 'flex-start',
    borderBottomLeftRadius: Radius.sm,
  },
  bubbleTime: {
    fontSize: 11,
    alignSelf: 'flex-end',
  },
  composerRow: {
    flexDirection: 'row',
    alignItems: 'flex-end',
    gap: Spacing.sm,
    padding: Spacing.md,
    borderTopWidth: 1,
  },
  composerInput: {
    flex: 1,
    borderRadius: Radius.md,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.md,
    fontFamily: FontFamily.regular,
    fontSize: 16,
    maxHeight: 120,
  },
  sendButton: {
    backgroundColor: BrandColors.brandOrange,
    borderRadius: Radius.full,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.lg,
    justifyContent: 'center',
  },
  sendButtonDisabled: {
    opacity: 0.5,
  },
  errorText: {
    color: RiskColors.red,
    textAlign: 'center',
    paddingHorizontal: Spacing.lg,
  },
  sendErrorText: {
    paddingTop: Spacing.xs,
  },
});
