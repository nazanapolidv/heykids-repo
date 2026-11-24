import { useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';

import { describeError } from '@/shared/api/describeError';
import { ThemedText } from '@/shared/components/themed-text';
import { IconSymbol } from '@/shared/components/ui/icon-symbol';
import { BrandColors, FontFamily, Radius, RiskColors, Spacing } from '@/shared/constants/theme';
import { formatDateTime } from '@/shared/format/formatDateTime';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

import type { AlertSummary } from '../types';

interface AlertItemProps {
  alert: AlertSummary;
  // null si no se pudo resolver el alias del hijo.
  childAlias: string | null;
  onMarkRead: (alertId: string) => Promise<void>;
  // Lleva a Supervisión y abre la conversación de la alerta. Vale igual para
  // una alerta ya leída: leerla no la cierra, se puede volver a consultar.
  onOpenConversation: (childId: string, conversationId: string) => void;
}

// Una alerta trae solo quién, en qué conversación, cuándo y si ya se leyó. No hay motivo ni nivel de
// riesgo para mostrar, y no se inventan (sin semáforo rojo: el backend no
// informa gravedad). Mismos textos que el Web.
export function AlertItem({ alert, childAlias, onMarkRead, onOpenConversation }: AlertItemProps) {
  const surface = useThemeColor({}, 'surface');
  const text = useThemeColor({}, 'text');
  const border = useThemeColor({}, 'border');
  const textMuted = useThemeColor({}, 'textMuted');
  const [isMarking, setIsMarking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isUnread = alert.readAt === null;

  async function handleMarkRead() {
    setError(null);
    setIsMarking(true);
    try {
      await onMarkRead(alert.alertId);
    } catch (e) {
      setError(describeError(e));
    } finally {
      setIsMarking(false);
    }
  }

  return (
    <View style={styles.wrapper}>
      <View
        style={[
          styles.item,
          { backgroundColor: surface, borderColor: isUnread ? BrandColors.primary : border },
        ]}
      >
        <View style={styles.top}>
          <View style={[styles.icon, { backgroundColor: isUnread ? 'rgba(41,198,232,0.15)' : border }]}>
            <IconSymbol name="bell.fill" size={20} color={isUnread ? BrandColors.primaryDark : textMuted} />
          </View>

          <View style={styles.text}>
            <View style={styles.titleRow}>
              <ThemedText style={[styles.title, { color: text }]}>
                Alerta sobre {childAlias ? `@${childAlias}` : 'uno de tus hijos'}
              </ThemedText>
              {isUnread ? (
                <View style={styles.badge}>
                  <ThemedText style={styles.badgeText}>Sin leer</ThemedText>
                </View>
              ) : null}
            </View>
            <ThemedText style={[styles.meta, { color: textMuted }]}>
              Ocurrió el {formatDateTime(alert.eventAt)}
              {alert.readAt ? ` · Leída el ${formatDateTime(alert.readAt)}` : ''}
            </ThemedText>
          </View>
        </View>

        <View style={styles.actions}>
          {/* Supervisión vuelve a pedir permiso (M8): el id solo no da acceso. */}
          <Pressable
            onPress={() => onOpenConversation(alert.subjectChildId, alert.conversationId)}
            accessibilityRole="button"
            accessibilityLabel={`Ver la conversación de la alerta sobre ${childAlias ? `@${childAlias}` : 'este hijo'}`}
            style={({ pressed }) => [
              styles.actionButton,
              { borderColor: BrandColors.primary },
              pressed && { opacity: 0.7 },
            ]}
          >
            <ThemedText style={[styles.actionLabel, { color: BrandColors.primaryDark }]}>Ver conversación</ThemedText>
          </Pressable>

          {isUnread ? (
            <Pressable
              onPress={handleMarkRead}
              disabled={isMarking}
              accessibilityRole="button"
              style={({ pressed }) => [
                styles.actionButton,
                styles.markButton,
                { borderColor: border },
                pressed && { opacity: 0.7 },
              ]}
            >
              {isMarking ? (
                <ActivityIndicator color={BrandColors.primary} />
              ) : (
                <ThemedText style={[styles.actionLabel, { color: text }]}>Marcar como leída</ThemedText>
              )}
            </Pressable>
          ) : null}
        </View>
      </View>

      {error ? <ThemedText style={styles.errorText}>{error}</ThemedText> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrapper: {
    gap: Spacing.xs,
  },
  // Dos filas: arriba ícono + texto, abajo los botones.
  item: {
    gap: Spacing.md,
    borderWidth: 1,
    borderRadius: Radius.md,
    padding: Spacing.md,
  },
  top: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.md,
  },
  icon: {
    width: 40,
    height: 40,
    borderRadius: Radius.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  text: {
    flex: 1,
    minWidth: 0,
    gap: 2,
  },
  titleRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: Spacing.sm,
  },
  title: {
    fontFamily: FontFamily.extraBold,
    fontSize: 15,
    lineHeight: 20,
  },
  badge: {
    borderRadius: Radius.full,
    backgroundColor: BrandColors.primary,
    paddingVertical: 2,
    paddingHorizontal: Spacing.sm,
  },
  badgeText: {
    color: '#ffffff',
    fontFamily: FontFamily.extraBold,
    fontSize: 11,
    lineHeight: 14,
  },
  meta: {
    fontSize: 13,
    lineHeight: 18,
  },
  // Si no entran los dos en una línea, el segundo baja.
  actions: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'flex-end',
    gap: Spacing.sm,
  },
  actionButton: {
    borderWidth: 2,
    borderRadius: Radius.full,
    paddingVertical: Spacing.xs,
    paddingHorizontal: Spacing.md,
    alignItems: 'center',
  },
  markButton: {
    minWidth: 150,
  },
  actionLabel: {
    fontFamily: FontFamily.bold,
    fontSize: 12,
  },
  errorText: {
    color: RiskColors.red,
    fontSize: 13,
  },
});
