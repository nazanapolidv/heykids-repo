import { useEffect, useState } from 'react';
import { ActivityIndicator, Modal, Pressable, StyleSheet, View } from 'react-native';
import QRCode from 'react-native-qrcode-svg';

import { contactsService } from '@/features/contacts/api/contactsService';
import type { DiscoveryToken } from '@/features/contacts/types';
import { ApiError } from '@/shared/api/apiClient';
import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, RiskColors, Shadows, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Muestra el QR propio para que otro chico lo escanee y mande una
// solicitud. Contrato real de M3: TTL 10 min, un solo uso, máximo un
// token ISSUED por vez (generar uno nuevo revoca el anterior).

interface MyQrModalProps {
  visible: boolean;
  onClose: () => void;
}

export function MyQrModal({ visible, onClose }: MyQrModalProps) {
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const textMuted = useThemeColor({}, 'textMuted');
  const background = useThemeColor({}, 'background');

  const [token, setToken] = useState<DiscoveryToken | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());

  async function generate() {
    setIsLoading(true);
    setError(null);
    try {
      const created = await contactsService.generateQr();
      setToken(created);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.');
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    if (visible) {
      generate();
    } else {
      setToken(null);
      setError(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visible]);

  useEffect(() => {
    if (!visible || !token) return;
    const interval = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(interval);
  }, [visible, token]);

  const remainingSeconds = token ? Math.max(0, Math.floor((new Date(token.expiresAt).getTime() - now) / 1000)) : 0;
  const isExpired = token !== null && remainingSeconds <= 0;
  const minutes = Math.floor(remainingSeconds / 60);
  const seconds = remainingSeconds % 60;

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <View style={styles.backdrop}>
        <View style={[styles.card, { backgroundColor: surface }, Shadows.card]}>
          <ThemedText style={[styles.title, { color: text }]}>Tu código QR</ThemedText>
          <ThemedText style={[styles.hint, { color: textMuted }]}>
            Mostrale esto a tu amigo para que te agregue como contacto.
          </ThemedText>

          <View style={[styles.qrBox, { backgroundColor: background }]}>
            {isLoading ? (
              <ActivityIndicator color={BrandColors.primary} />
            ) : error ? (
              <ThemedText style={styles.errorText}>{error}</ThemedText>
            ) : token && !isExpired ? (
              <QRCode value={token.rawToken} size={180} color={text} backgroundColor={background} />
            ) : token && isExpired ? (
              <ThemedText style={{ color: textMuted, textAlign: 'center' }}>Este código venció.</ThemedText>
            ) : null}
          </View>

          {token && !error ? (
            <ThemedText style={{ color: isExpired ? RiskColors.red : textMuted }}>
              {isExpired ? 'Generá uno nuevo' : `Vence en ${minutes}:${seconds.toString().padStart(2, '0')}`}
            </ThemedText>
          ) : null}

          <Pressable onPress={generate} disabled={isLoading} style={styles.secondaryButton}>
            <ThemedText style={{ color: BrandColors.primary, fontFamily: FontFamily.extraBold }}>
              Generar uno nuevo
            </ThemedText>
          </Pressable>

          <Pressable
            onPress={onClose}
            style={({ pressed }) => [styles.closeButton, pressed && { opacity: 0.7 }]}
          >
            <ThemedText style={{ color: '#ffffff', fontFamily: FontFamily.extraBold }}>Cerrar</ThemedText>
          </Pressable>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.5)',
    alignItems: 'center',
    justifyContent: 'center',
    padding: Spacing.lg,
  },
  card: {
    width: '100%',
    maxWidth: 340,
    borderRadius: Radius.xl,
    padding: Spacing.xl,
    alignItems: 'center',
    gap: Spacing.sm,
  },
  title: {
    fontFamily: FontFamily.extraBold,
    fontSize: 20,
  },
  hint: {
    fontSize: 13,
    textAlign: 'center',
  },
  qrBox: {
    width: 200,
    height: 200,
    borderRadius: Radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    marginVertical: Spacing.sm,
  },
  secondaryButton: {
    paddingVertical: Spacing.sm,
  },
  closeButton: {
    backgroundColor: BrandColors.brandOrange,
    borderRadius: Radius.full,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.xl,
    marginTop: Spacing.sm,
  },
  errorText: {
    color: RiskColors.red,
    textAlign: 'center',
    paddingHorizontal: Spacing.sm,
  },
});
