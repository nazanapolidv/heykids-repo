import { useState } from 'react';
import { ActivityIndicator, Alert, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import { contactsService } from '@/features/contacts/api/contactsService';
import { describeAliasRequestError } from '@/features/contacts/aliasRequestError';
import { MyQrModal } from '@/features/contacts/components/MyQrModal';
import { ScanQrModal } from '@/features/contacts/components/ScanQrModal';
import { usePaginatedList } from '@/features/contacts/hooks/usePaginatedList';
import type { Contact, ContactRequestHistoryItem, ContactRequestStatus } from '@/features/contacts/types';
import { messagingService } from '@/features/messaging/api/messagingService';
import { ChatModal } from '@/features/messaging/components/ChatModal';
import type { ConversationSummary } from '@/features/messaging/types';
import { ApiError } from '@/shared/api/apiClient';
import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, RiskColors, Shadows, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Contactos reales contra el backend de M3 — discovery/solicitud por alias
// o QR, contactos activos con bloqueo. Aprobar/rechazar/desbloquear/
// revocar son IsAdult — no van acá.

const STATUS_LABELS: Record<ContactRequestStatus, string> = {
  PENDING: 'Pendiente',
  APPROVED: 'Aprobada',
  REJECTED: 'Rechazada',
  CANCELLED: 'Cancelada',
};

export default function ContactsScreen() {
  const background = useThemeColor({}, 'background');
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  const [alias, setAlias] = useState('');
  const [isRequesting, setIsRequesting] = useState(false);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [requestSuccess, setRequestSuccess] = useState<string | null>(null);
  const [isMyQrVisible, setIsMyQrVisible] = useState(false);
  const [isScanVisible, setIsScanVisible] = useState(false);
  const [activeConversation, setActiveConversation] = useState<ConversationSummary | null>(null);
  const [resolvingContactId, setResolvingContactId] = useState<string | null>(null);

  const contactsList = usePaginatedList<Contact>((page) => contactsService.listContacts(page));
  const sentList = usePaginatedList<ContactRequestHistoryItem>((page) => contactsService.listSentRequests(page));
  const receivedList = usePaginatedList<ContactRequestHistoryItem>((page) =>
    contactsService.listReceivedRequests(page)
  );

  const isLoading = contactsList.isLoading || sentList.isLoading || receivedList.isLoading;
  const loadError = contactsList.error ?? sentList.error ?? receivedList.error;

  async function handleSendRequest() {
    // El alias no lleva "@" — es solo una convención visual al mostrarlo.
    const target = alias.trim().replace(/^@+/, '').toLowerCase();
    if (!target || isRequesting) return;

    setRequestError(null);
    setRequestSuccess(null);
    setIsRequesting(true);
    try {
      const created = await contactsService.requestByAlias(target);
      setRequestSuccess(`Solicitud enviada a @${created.targetAlias}.`);
      setAlias('');
      await sentList.reload();
    } catch (err) {
      setRequestError(describeAliasRequestError(err));
    } finally {
      setIsRequesting(false);
    }
  }

  async function handleCancel(requestId: string) {
    try {
      await contactsService.cancelRequest(requestId);
      await sentList.reload();
    } catch (err) {
      Alert.alert('No se pudo cancelar', err instanceof ApiError ? err.message : 'Probá de nuevo.');
    }
  }

  function handleBlock(contact: Contact) {
    Alert.alert(`¿Bloquear a @${contact.alias}?`, 'No vas a poder comunicarte con esta persona.', [
      { text: 'Cancelar', style: 'cancel' },
      {
        text: 'Bloquear',
        style: 'destructive',
        onPress: async () => {
          try {
            await contactsService.blockContact(contact.id, 'NOT_SPECIFIED');
            await contactsList.reload();
          } catch (err) {
            Alert.alert('No se pudo bloquear', err instanceof ApiError ? err.message : 'Probá de nuevo.');
          }
        },
      },
    ]);
  }

  function handleQrRequestSent(targetAlias: string) {
    setRequestSuccess(`Solicitud enviada a @${targetAlias}.`);
    sentList.reload();
  }

  async function handleChat(contact: Contact) {
    if (resolvingContactId) return;
    setResolvingContactId(contact.id);
    try {
      const conversation = await messagingService.resolveConversation(contact.id);
      setActiveConversation(conversation);
    } catch (err) {
      Alert.alert('No se pudo abrir el chat', err instanceof ApiError ? err.message : 'Probá de nuevo.');
    } finally {
      setResolvingContactId(null);
    }
  }

  return (
    <ScrollView style={{ backgroundColor: background }} contentContainerStyle={styles.container}>
      <ThemedText type="title">Contactos</ThemedText>

      <View style={styles.section}>
        <ThemedText type="defaultSemiBold">Agregar contacto</ThemedText>
        <View style={styles.addRow}>
          <TextInput
            value={alias}
            onChangeText={setAlias}
            editable={!isRequesting}
            placeholder="sofi24"
            placeholderTextColor={textMuted}
            autoCapitalize="none"
            autoCorrect={false}
            style={[styles.aliasInput, { backgroundColor: surface, borderColor: border, color: text }]}
          />
          <Pressable
            onPress={handleSendRequest}
            disabled={isRequesting || alias.trim().length === 0}
            style={({ pressed }) => [
              styles.sendButton,
              (isRequesting || alias.trim().length === 0) && styles.sendButtonDisabled,
              pressed && { opacity: 0.7 },
            ]}
          >
            {isRequesting ? <ActivityIndicator color="#ffffff" /> : <ThemedText style={styles.sendLabel}>Enviar</ThemedText>}
          </Pressable>
        </View>
        {requestError ? <ThemedText style={styles.errorText}>{requestError}</ThemedText> : null}
        {requestSuccess ? <ThemedText style={{ color: RiskColors.green }}>{requestSuccess}</ThemedText> : null}

        <View style={styles.qrRow}>
          <Pressable
            onPress={() => setIsScanVisible(true)}
            style={[styles.qrButton, { borderColor: BrandColors.primary }]}
          >
            <ThemedText style={{ color: BrandColors.primary, fontFamily: FontFamily.extraBold }}>
              Escanear QR
            </ThemedText>
          </Pressable>
          <Pressable
            onPress={() => setIsMyQrVisible(true)}
            style={[styles.qrButton, { borderColor: BrandColors.primary }]}
          >
            <ThemedText style={{ color: BrandColors.primary, fontFamily: FontFamily.extraBold }}>
              Mi código QR
            </ThemedText>
          </Pressable>
        </View>
      </View>

      {isLoading ? (
        <ActivityIndicator color={BrandColors.primary} style={{ marginTop: Spacing.xl }} />
      ) : loadError ? (
        <ThemedText style={styles.errorText}>{loadError}</ThemedText>
      ) : (
        <>
          <View style={styles.section}>
            <ThemedText type="defaultSemiBold">Mis contactos</ThemedText>
            {contactsList.items.length === 0 ? (
              <ThemedText style={{ color: textMuted }}>Todavía no tenés contactos.</ThemedText>
            ) : (
              contactsList.items.map((contact) => (
                <View key={contact.id} style={[styles.row, { borderColor: border }]}>
                  <View style={{ flex: 1 }}>
                    <ThemedText type="defaultSemiBold">@{contact.alias}</ThemedText>
                    <ThemedText style={{ color: contact.communicationEnabled ? RiskColors.green : RiskColors.red, fontSize: 13 }}>
                      {contact.communicationEnabled ? 'Podés hablar' : 'Comunicación deshabilitada'}
                    </ThemedText>
                  </View>
                  <View style={styles.rowActions}>
                    {contact.communicationEnabled ? (
                      <Pressable
                        onPress={() => handleChat(contact)}
                        disabled={resolvingContactId === contact.id}
                        style={[styles.chatButton, { backgroundColor: BrandColors.brandOrange }]}
                      >
                        {resolvingContactId === contact.id ? (
                          <ActivityIndicator color="#ffffff" size="small" />
                        ) : (
                          <ThemedText style={{ color: '#ffffff', fontFamily: FontFamily.extraBold, fontSize: 13 }}>
                            Chatear
                          </ThemedText>
                        )}
                      </Pressable>
                    ) : null}
                    <Pressable onPress={() => handleBlock(contact)}>
                      <ThemedText style={{ color: RiskColors.red }}>Bloquear</ThemedText>
                    </Pressable>
                  </View>
                </View>
              ))
            )}
            <LoadMoreButton list={contactsList} textMuted={textMuted} />
          </View>

          <View style={styles.section}>
            <ThemedText type="defaultSemiBold">Solicitudes enviadas</ThemedText>
            {sentList.items.length === 0 ? (
              <ThemedText style={{ color: textMuted }}>No enviaste solicitudes.</ThemedText>
            ) : (
              sentList.items.map((req) => (
                <View key={req.id} style={[styles.row, { borderColor: border }]}>
                  <View style={{ flex: 1 }}>
                    <ThemedText type="defaultSemiBold">@{req.otherAlias}</ThemedText>
                    <ThemedText style={{ color: textMuted, fontSize: 13 }}>{STATUS_LABELS[req.status]}</ThemedText>
                  </View>
                  {req.status === 'PENDING' ? (
                    <Pressable onPress={() => handleCancel(req.id)}>
                      <ThemedText style={{ color: textMuted }}>Cancelar</ThemedText>
                    </Pressable>
                  ) : null}
                </View>
              ))
            )}
            <LoadMoreButton list={sentList} textMuted={textMuted} />
          </View>

          <View style={styles.section}>
            <ThemedText type="defaultSemiBold">Solicitudes recibidas</ThemedText>
            {receivedList.items.length === 0 ? (
              <ThemedText style={{ color: textMuted }}>No recibiste solicitudes.</ThemedText>
            ) : (
              receivedList.items.map((req) => (
                <View key={req.id} style={[styles.row, { borderColor: border }]}>
                  <View style={{ flex: 1 }}>
                    <ThemedText type="defaultSemiBold">@{req.otherAlias}</ThemedText>
                    <ThemedText style={{ color: textMuted, fontSize: 13 }}>
                      {req.status === 'PENDING' ? 'Tu tutor la tiene que aprobar' : STATUS_LABELS[req.status]}
                    </ThemedText>
                  </View>
                </View>
              ))
            )}
            <LoadMoreButton list={receivedList} textMuted={textMuted} />
          </View>
        </>
      )}

      <MyQrModal visible={isMyQrVisible} onClose={() => setIsMyQrVisible(false)} />
      <ScanQrModal
        visible={isScanVisible}
        onClose={() => setIsScanVisible(false)}
        onRequestSent={handleQrRequestSent}
      />
      <ChatModal
        visible={activeConversation !== null}
        conversationId={activeConversation?.id ?? null}
        counterpartAlias={activeConversation?.counterpartAlias ?? ''}
        communicationEnabled={activeConversation?.communicationEnabled ?? false}
        onClose={() => {
          setActiveConversation(null);
          contactsList.reload();
        }}
      />
    </ScrollView>
  );
}

interface LoadMoreButtonProps {
  list: { hasMore: boolean; isLoadingMore: boolean; loadMore: () => Promise<void> };
  textMuted: string;
}

function LoadMoreButton({ list, textMuted }: LoadMoreButtonProps) {
  if (!list.hasMore) return null;

  return (
    <Pressable onPress={list.loadMore} disabled={list.isLoadingMore} style={styles.loadMore}>
      {list.isLoadingMore ? (
        <ActivityIndicator color={BrandColors.primary} />
      ) : (
        <ThemedText style={{ color: textMuted }}>Cargar más</ThemedText>
      )}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  container: {
    padding: Spacing.lg,
    gap: Spacing.lg,
  },
  section: {
    gap: Spacing.sm,
  },
  addRow: {
    flexDirection: 'row',
    gap: Spacing.sm,
  },
  qrRow: {
    flexDirection: 'row',
    gap: Spacing.sm,
    marginTop: Spacing.xs,
  },
  qrButton: {
    flex: 1,
    borderWidth: 1.5,
    borderRadius: Radius.full,
    paddingVertical: Spacing.sm,
    alignItems: 'center',
  },
  aliasInput: {
    flex: 1,
    borderWidth: 1,
    borderRadius: Radius.md,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.md,
    fontFamily: FontFamily.regular,
    fontSize: 16,
  },
  sendButton: {
    backgroundColor: BrandColors.brandOrange,
    borderRadius: Radius.full,
    paddingHorizontal: Spacing.lg,
    justifyContent: 'center',
    ...Shadows.ctaGlow,
  },
  sendButtonDisabled: {
    opacity: 0.5,
  },
  sendLabel: {
    color: '#ffffff',
    fontFamily: FontFamily.extraBold,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingVertical: Spacing.sm,
    borderBottomWidth: 1,
  },
  rowActions: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.md,
  },
  chatButton: {
    borderRadius: Radius.full,
    paddingVertical: Spacing.xs,
    paddingHorizontal: Spacing.md,
  },
  loadMore: {
    alignItems: 'center',
    paddingVertical: Spacing.sm,
  },
  errorText: {
    color: RiskColors.red,
  },
});
