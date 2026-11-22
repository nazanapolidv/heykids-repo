import { router } from 'expo-router';
import { useMemo } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { AlertItem } from '@/features/alerts/components/AlertItem';
import { useAlerts } from '@/features/alerts/context/AlertsContext';
import { ThemedText } from '@/shared/components/themed-text';
import { BrandColors, FontFamily, RiskColors, Spacing } from '@/shared/constants/theme';
import { useChildDirectory } from '@/shared/families/useChildDirectory';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Bandeja de alertas del tutor (RF-08), contra GET /v1/alerts/ (M7). El estado
// vive en AlertsContext, compartido con el contador de la pestaña.
//
// El backend solo informa sobre qué hijo, cuándo y si ya se leyó: no hay
// motivo, nivel de riesgo ni texto del mensaje (por privacidad, a propósito).
// Tampoco dice que se haya notificado a nadie: una alerta registrada no es
// una alerta entregada. Mismos textos que el Web.

export default function AlertsScreen() {
  const background = useThemeColor({}, 'background');
  const textMuted = useThemeColor({}, 'textMuted');
  const { alerts, isLoading, loadError, hasMore, isLoadingMore, moreError, unreadCount, reload, loadMore, markRead } =
    useAlerts();
  // El alias es un dato de apoyo: si no se puede leer, la alerta se muestra igual.
  const { children } = useChildDirectory();
  const aliases = useMemo(() => new Map(children.map((child) => [child.id, child.alias])), [children]);

  const subtitle =
    unreadCount > 0
      ? `${unreadCount}${hasMore ? '+' : ''} sin leer · del aviso más reciente al más antiguo.`
      : 'Avisos sobre la actividad de tus hijos, del más reciente al más antiguo.';

  return (
    <ScrollView style={{ backgroundColor: background }} contentContainerStyle={styles.container}>
      <View style={styles.header}>
        <ThemedText type="title">Alertas</ThemedText>
        <ThemedText style={{ color: textMuted }}>{subtitle}</ThemedText>
      </View>

      <ThemedText style={[styles.note, { color: textMuted }]}>
        Por privacidad, acá solo ves que se registró una alerta, cuándo ocurrió y sobre qué hijo o hija. No se muestra
        el contenido de los mensajes.
      </ThemedText>

      {isLoading ? (
        <ActivityIndicator color={BrandColors.primary} style={{ marginTop: Spacing.lg }} />
      ) : loadError ? (
        <View style={styles.errorBox}>
          <ThemedText style={styles.errorText}>{loadError}</ThemedText>
          <Pressable onPress={reload} hitSlop={8}>
            <ThemedText style={styles.link}>Reintentar</ThemedText>
          </Pressable>
        </View>
      ) : (
        <>
          {alerts.length === 0 ? (
            <ThemedText style={{ color: textMuted }}>
              No tenés alertas. Cuando se registre una, la vas a ver acá.
            </ThemedText>
          ) : null}

          {alerts.map((alert) => (
            <AlertItem
              key={alert.alertId}
              alert={alert}
              childAlias={aliases.get(alert.subjectChildId) ?? null}
              onMarkRead={markRead}
              onOpenConversation={(childId, conversationId) =>
                router.navigate({ pathname: '/tutor', params: { childId, conversationId } })
              }
            />
          ))}

          {moreError ? <ThemedText style={styles.errorText}>{moreError}</ThemedText> : null}

          {hasMore ? (
            <Pressable onPress={loadMore} disabled={isLoadingMore} style={styles.loadMore}>
              {isLoadingMore ? (
                <ActivityIndicator color={BrandColors.primary} />
              ) : (
                <ThemedText style={{ color: textMuted }}>Cargar más alertas</ThemedText>
              )}
            </Pressable>
          ) : null}
        </>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    padding: Spacing.lg,
    paddingTop: Spacing.xl,
    gap: Spacing.md,
  },
  header: {
    gap: Spacing.xs,
  },
  note: {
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
  link: {
    color: BrandColors.primary,
    fontFamily: FontFamily.extraBold,
  },
});
