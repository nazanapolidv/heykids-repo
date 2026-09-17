import { CameraView, useCameraPermissions } from 'expo-camera';
import { useState } from 'react';
import { ActivityIndicator, Modal, Pressable, StyleSheet, View } from 'react-native';

import { contactsService } from '@/features/contacts/api/contactsService';
import { ApiError } from '@/shared/api/apiClient';
import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, RiskColors, Spacing } from '@/shared/constants/theme';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Escanea el QR de otro chico y manda la solicitud de contacto. Resolver
// el QR no lo consume (contrato M3 §4.4) — por eso primero mostramos a
// quién corresponde y recién mandamos la request si el chico confirma.

interface ScanQrModalProps {
  visible: boolean;
  onClose: () => void;
  onRequestSent: (alias: string) => void;
}

type ScanState =
  | { step: 'scanning' }
  | { step: 'resolving' }
  | { step: 'confirming'; alias: string; rawToken: string }
  | { step: 'requesting'; alias: string; rawToken: string }
  | { step: 'error'; message: string };

export function ScanQrModal({ visible, onClose, onRequestSent }: ScanQrModalProps) {
  const [permission, requestPermission] = useCameraPermissions();
  const [state, setState] = useState<ScanState>({ step: 'scanning' });

  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const textMuted = useThemeColor({}, 'textMuted');

  function handleClose() {
    setState({ step: 'scanning' });
    onClose();
  }

  async function handleScanned(rawToken: string) {
    if (state.step !== 'scanning') return;
    setState({ step: 'resolving' });
    try {
      const profile = await contactsService.resolveQr(rawToken);
      setState({ step: 'confirming', alias: profile.alias, rawToken });
    } catch (err) {
      setState({
        step: 'error',
        message: err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.',
      });
    }
  }

  async function handleConfirm() {
    if (state.step !== 'confirming') return;
    const { alias, rawToken } = state;
    setState({ step: 'requesting', alias, rawToken });
    try {
      await contactsService.requestByQr(rawToken);
      onRequestSent(alias);
      handleClose();
    } catch (err) {
      setState({
        step: 'error',
        message: err instanceof ApiError ? err.message : 'No pudimos conectar. Probá de nuevo.',
      });
    }
  }

  return (
    <Modal visible={visible} animationType="slide" onRequestClose={handleClose}>
      <View style={[styles.container, { backgroundColor: '#000000' }]}>
        {!permission ? (
          <View style={styles.centered}>
            <ActivityIndicator color={BrandColors.primary} />
          </View>
        ) : !permission.granted ? (
          <View style={styles.centered}>
            <ThemedText style={styles.permissionText}>
              Necesitamos permiso de cámara para escanear el código QR.
            </ThemedText>
            <Pressable onPress={requestPermission} style={styles.primaryButton}>
              <ThemedText style={{ color: '#ffffff', fontFamily: FontFamily.extraBold }}>Permitir cámara</ThemedText>
            </Pressable>
          </View>
        ) : (
          <>
            {state.step === 'scanning' ? (
              <CameraView
                style={styles.camera}
                facing="back"
                barcodeScannerSettings={{ barcodeTypes: ['qr'] }}
                onBarcodeScanned={(result) => handleScanned(result.data)}
              />
            ) : (
              <View style={[styles.overlayCard, { backgroundColor: surface }]}>
                {state.step === 'resolving' || state.step === 'requesting' ? (
                  <ActivityIndicator color={BrandColors.primary} />
                ) : state.step === 'confirming' ? (
                  <>
                    <ThemedText style={[styles.overlayTitle, { color: text }]}>¿Agregar a @{state.alias}?</ThemedText>
                    <View style={styles.overlayRow}>
                      <Pressable
                        onPress={() => setState({ step: 'scanning' })}
                        style={[styles.overlayButton, { borderColor: textMuted, borderWidth: 1 }]}
                      >
                        <ThemedText style={{ color: textMuted }}>Cancelar</ThemedText>
                      </Pressable>
                      <Pressable
                        onPress={handleConfirm}
                        style={[styles.overlayButton, { backgroundColor: BrandColors.brandOrange }]}
                      >
                        <ThemedText style={{ color: '#ffffff', fontFamily: FontFamily.extraBold }}>
                          Enviar solicitud
                        </ThemedText>
                      </Pressable>
                    </View>
                  </>
                ) : state.step === 'error' ? (
                  <>
                    <ThemedText style={styles.errorText}>{state.message}</ThemedText>
                    <Pressable onPress={() => setState({ step: 'scanning' })} style={styles.overlayButton}>
                      <ThemedText style={{ color: BrandColors.primary, fontFamily: FontFamily.extraBold }}>
                        Escanear de nuevo
                      </ThemedText>
                    </Pressable>
                  </>
                ) : null}
              </View>
            )}
          </>
        )}

        <Pressable onPress={handleClose} style={styles.closeButton}>
          <ThemedText style={{ color: '#ffffff', fontFamily: FontFamily.extraBold }}>Cerrar</ThemedText>
        </Pressable>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
  },
  camera: {
    flex: 1,
  },
  centered: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: Spacing.lg,
    padding: Spacing.xl,
  },
  permissionText: {
    color: '#ffffff',
    textAlign: 'center',
  },
  primaryButton: {
    backgroundColor: BrandColors.brandOrange,
    borderRadius: Radius.full,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.xl,
  },
  overlayCard: {
    position: 'absolute',
    bottom: Spacing.xl * 2,
    left: Spacing.lg,
    right: Spacing.lg,
    borderRadius: Radius.xl,
    padding: Spacing.xl,
    alignItems: 'center',
    gap: Spacing.md,
  },
  overlayTitle: {
    fontFamily: FontFamily.extraBold,
    fontSize: 18,
    textAlign: 'center',
  },
  overlayRow: {
    flexDirection: 'row',
    gap: Spacing.md,
  },
  overlayButton: {
    borderRadius: Radius.full,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.lg,
    alignItems: 'center',
  },
  errorText: {
    color: RiskColors.red,
    textAlign: 'center',
  },
  closeButton: {
    position: 'absolute',
    top: Spacing.xl,
    right: Spacing.lg,
    backgroundColor: 'rgba(0,0,0,0.5)',
    borderRadius: Radius.full,
    paddingVertical: Spacing.xs,
    paddingHorizontal: Spacing.md,
  },
});
