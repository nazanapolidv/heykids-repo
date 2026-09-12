import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Alert, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import { contactsService } from '@/features/contacts/api/contactsService';
import type { Contact, ContactRequestHistoryItem, ContactRequestStatus } from '@/features/contacts/types';
import { ApiError } from '@/shared/api/apiClient';
import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, RiskColors, Shadows, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Contactos reales contra el backend de M3 — discovery/solicitud por alias,
// contactos activos con bloqueo. QR queda para más adelante (necesita
// cámara). Aprobar/rechazar/desbloquear/revocar son IsAdult — no van acá.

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

  const [contacts, setContacts] = useState<Contact[]>([]);
  const [sent, setSent] = useState<ContactRequestHistoryItem[]>([]);
  const [received, setReceived] = useState<ContactRequestHistoryItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const [contactsPage, sentPage, receivedPage] = await Promise.all([
        contactsService.listContacts(),
        contactsService.listSentRequests(),
        contactsService.listReceivedRequests(),
      ]);
      setContacts(contactsPage.results);
      setSent(sentPage.results);
      setReceived(receivedPage.results);
    } catch (err) {
      setLoadError(err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.');
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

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
      await loadAll();
    } catch (err) {
      setRequestError(err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.');
    } finally {
      setIsRequesting(false);
    }
  }

  async function handleCancel(requestId: string) {
    try {
      await contactsService.cancelRequest(requestId);
      await loadAll();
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
            await loadAll();
          } catch (err) {
            Alert.alert('No se pudo bloquear', err instanceof ApiError ? err.message : 'Probá de nuevo.');
          }
        },
      },
    ]);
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
      </View>

      {isLoading ? (
        <ActivityIndicator color={BrandColors.primary} style={{ marginTop: Spacing.xl }} />
      ) : loadError ? (
        <ThemedText style={styles.errorText}>{loadError}</ThemedText>
      ) : (
        <>
          <View style={styles.section}>
            <ThemedText type="defaultSemiBold">Mis contactos</ThemedText>
            {contacts.length === 0 ? (
              <ThemedText style={{ color: textMuted }}>Todavía no tenés contactos.</ThemedText>
            ) : (
              contacts.map((contact) => (
                <View key={contact.id} style={[styles.row, { borderColor: border }]}>
                  <View style={{ flex: 1 }}>
                    <ThemedText type="defaultSemiBold">@{contact.alias}</ThemedText>
                    <ThemedText style={{ color: contact.communicationEnabled ? RiskColors.green : RiskColors.red, fontSize: 13 }}>
                      {contact.communicationEnabled ? 'Podés hablar' : 'Comunicación deshabilitada'}
                    </ThemedText>
                  </View>
                  <Pressable onPress={() => handleBlock(contact)}>
                    <ThemedText style={{ color: RiskColors.red }}>Bloquear</ThemedText>
                  </Pressable>
                </View>
              ))
            )}
          </View>

          <View style={styles.section}>
            <ThemedText type="defaultSemiBold">Solicitudes enviadas</ThemedText>
            {sent.length === 0 ? (
              <ThemedText style={{ color: textMuted }}>No enviaste solicitudes.</ThemedText>
            ) : (
              sent.map((req) => (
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
          </View>

          <View style={styles.section}>
            <ThemedText type="defaultSemiBold">Solicitudes recibidas</ThemedText>
            {received.length === 0 ? (
              <ThemedText style={{ color: textMuted }}>No recibiste solicitudes.</ThemedText>
            ) : (
              received.map((req) => (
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
          </View>
        </>
      )}
    </ScrollView>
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
  errorText: {
    color: RiskColors.red,
  },
});
