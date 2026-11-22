import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { supervisionService } from '@/features/supervision/api/supervisionService';
import { ChildConversations } from '@/features/supervision/components/ChildConversations';
import { PrivacyCover } from '@/features/supervision/components/PrivacyCover';
import { SupervisedThreadModal } from '@/features/supervision/components/SupervisedThreadModal';
import { SupervisionNotice } from '@/features/supervision/components/SupervisionNotice';
import { useRequestedChild } from '@/features/supervision/hooks/useRequestedChild';
import { useScreenCaptureProtection } from '@/features/supervision/hooks/useScreenCaptureProtection';
import { describeSupervisionError } from '@/features/supervision/errors';
import type { SupervisedConversation } from '@/features/supervision/types';
import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, Radius, RiskColors, Spacing } from '@/shared/constants/theme';
import { useChildDirectory } from '@/shared/families/useChildDirectory';
import { useAppActive } from '@/shared/hooks/useAppActive';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Supervisión parental (R-03) en Mobile: el tutor lee las conversaciones de
// cada hijo, contra /v1/messaging/supervision/. Solo lectura, mismo criterio
// que el Web. Al volver a primer plano, o cuando un hilo avisa que se perdió
// el acceso, se revalidan los hijos y sus conversaciones: si se perdió una
// tutela, ese hijo (y su hilo abierto) desaparece de la pantalla.

// El hilo guarda su hijo: si ese hijo deja de estar (tutela perdida), el hilo
// sigue abierto para mostrar el aviso, ya sin contenido (lo descarta él).
interface OpenThread {
  childId: string;
  childAlias: string;
  conversation: SupervisedConversation;
  fromAlert: boolean;
}

// Apertura de la conversación de una alerta: mientras se pide, o por qué no se pudo.
type AlertOpening = { status: 'loading' } | { status: 'error'; message: string } | null;

export default function SupervisionScreen() {
  const background = useThemeColor({}, 'background');
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');

  const { children, isLoading, error, reload } = useChildDirectory();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [openThread, setOpenThread] = useState<OpenThread | null>(null);
  // Sube para volver a montar la lista del hijo (sin datos viejos).
  const [listVersion, setListVersion] = useState(0);
  const isActive = useAppActive(reload);
  // Android: sin capturas ni vista previa en el selector de apps (FLAG_SECURE).
  useScreenCaptureProtection();

  const handleAccessLost = useCallback(() => {
    void reload();
    setListVersion((version) => version + 1);
  }, [reload]);

  const selected = children.find((child) => child.id === selectedId) ?? children[0] ?? null;

  const [alertOpening, setAlertOpening] = useState<AlertOpening>(null);
  // Cada elección de hijo invalida una apertura desde alerta que siga en curso.
  const openingToken = useRef(0);
  const childrenRef = useRef(children);
  childrenRef.current = children;

  const selectChild = useCallback((childId: string) => {
    openingToken.current += 1;
    setAlertOpening(null);
    setOpenThread(null);
    setSelectedId(childId);
  }, []);

  // Desde una alerta: ese hijo queda elegido y se abre su conversación. Se
  // pide a la supervisión de M8, que vuelve a validar el permiso: el id de la
  // alerta solo no da acceso. Si falla, queda la lista de chats de ese hijo.
  const openRequested = useCallback(
    async (childId: string, conversationId: string | null) => {
      selectChild(childId);
      if (!conversationId) return;
      const token = openingToken.current;
      setAlertOpening({ status: 'loading' });
      try {
        const conversation = await supervisionService.getConversation(childId, conversationId);
        if (token !== openingToken.current) return;
        const childAlias = childrenRef.current.find((child) => child.id === childId)?.alias ?? '';
        setAlertOpening(null);
        setOpenThread({ childId, childAlias, conversation, fromAlert: true });
      } catch (error) {
        if (token !== openingToken.current) return;
        setAlertOpening({
          status: 'error',
          message: `No se pudo abrir la conversación de esa alerta. ${describeSupervisionError(error)}`,
        });
      }
    },
    [selectChild]
  );

  const { notFound: requestedNotFound, clearNotFound } = useRequestedChild(children, isLoading, openRequested);

  function pickChild(childId: string) {
    clearNotFound();
    selectChild(childId);
  }

  return (
    <View style={styles.screen}>
      <ScrollView style={{ backgroundColor: background }} contentContainerStyle={styles.container}>
        <View style={styles.header}>
          <ThemedText type="title">Supervisión</ThemedText>
          <ThemedText style={{ color: textMuted }}>Leé las conversaciones de tus hijos.</ThemedText>
        </View>

        <SupervisionNotice />

        {isLoading ? (
          <ActivityIndicator color={BrandColors.primary} style={{ marginTop: Spacing.lg }} />
        ) : error ? (
          <View style={styles.errorBox}>
            <ThemedText style={styles.errorText}>{error}</ThemedText>
            <Pressable onPress={reload} hitSlop={8}>
              <ThemedText style={styles.link}>Reintentar</ThemedText>
            </Pressable>
          </View>
        ) : !selected ? (
          <ThemedText style={{ color: textMuted }}>
            Todavía no tenés hijos a cargo. Las cuentas de los hijos se crean desde HeyKids! en la web.
          </ThemedText>
        ) : (
          <>
            {requestedNotFound ? (
              <ThemedText style={styles.errorText}>
                Ya no tenés acceso a los chats del hijo de esa alerta. Elegí otro hijo para ver sus chats.
              </ThemedText>
            ) : null}

            {alertOpening?.status === 'loading' ? (
              <View style={styles.opening}>
                <ActivityIndicator color={BrandColors.primary} />
                <ThemedText style={{ color: textMuted }}>Abriendo la conversación de la alerta…</ThemedText>
              </View>
            ) : alertOpening?.status === 'error' ? (
              <ThemedText style={styles.errorText}>{alertOpening.message}</ThemedText>
            ) : null}

            {/* Siempre visible, aunque haya un solo hijo: dice de quién son los chats. */}
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips}>
              {children.map((child) => {
                const active = child.id === selected.id;
                return (
                  <Pressable
                    key={child.id}
                    onPress={() => pickChild(child.id)}
                    accessibilityRole="button"
                    accessibilityState={{ selected: active }}
                    style={[
                      styles.chip,
                      { borderColor: active ? BrandColors.primary : border, backgroundColor: surface },
                      active && { backgroundColor: BrandColors.primary },
                    ]}
                  >
                    <ThemedText style={[styles.chipLabel, { color: active ? '#ffffff' : text }]}>
                      @{child.alias}
                    </ThemedText>
                  </Pressable>
                );
              })}
            </ScrollView>

            {/* key: cada hijo con su propio estado (ver ChildConversations). */}
            <ChildConversations
              key={`${selected.id}:${listVersion}`}
              childId={selected.id}
              childAlias={selected.alias}
              onOpen={(conversation) =>
                setOpenThread({ childId: selected.id, childAlias: selected.alias, conversation, fromAlert: false })
              }
            />
          </>
        )}
      </ScrollView>

      {!isActive ? <PrivacyCover /> : null}

      <SupervisedThreadModal
        childId={openThread?.childId ?? ''}
        childAlias={openThread?.childAlias ?? ''}
        conversation={openThread?.conversation ?? null}
        onClose={() => setOpenThread(null)}
        onAccessLost={handleAccessLost}
        fromAlert={openThread?.fromAlert ?? false}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  container: {
    padding: Spacing.lg,
    paddingTop: Spacing.xl,
    gap: Spacing.md,
  },
  header: {
    gap: Spacing.xs,
  },
  chips: {
    gap: Spacing.sm,
  },
  chip: {
    borderWidth: 2,
    borderRadius: Radius.full,
    paddingVertical: Spacing.xs,
    paddingHorizontal: Spacing.md,
  },
  chipLabel: {
    fontFamily: FontFamily.extraBold,
    fontSize: 14,
  },
  errorBox: {
    gap: Spacing.xs,
  },
  opening: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
  },
  errorText: {
    color: RiskColors.red,
  },
  link: {
    color: BrandColors.primary,
    fontFamily: FontFamily.extraBold,
  },
});
