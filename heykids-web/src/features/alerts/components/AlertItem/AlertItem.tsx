import { useState } from 'react';
import { Check, ShieldAlert } from 'lucide-react';
import { describeError } from '../../../../shared/api/describeError';
import { ErrorNotice } from '../../../../shared/components/ErrorNotice';
import { formatDateTime } from '../../../../shared/format/formatDateTime';
import type { AlertSummary } from '../../types';
import styles from './AlertItem.module.scss';

interface AlertItemProps {
  alert: AlertSummary;
  // null si no se pudo resolver el alias del hijo (ver useChildAliases).
  childAlias: string | null;
  onMarkRead: (alertId: string) => Promise<void>;
}

// Una alerta del backend trae solo quién (subject_child_id), cuándo y si ya se
// leyó. No hay motivo ni nivel de riesgo para mostrar, y no se inventan.
export function AlertItem({ alert, childAlias, onMarkRead }: AlertItemProps) {
  const [isMarking, setIsMarking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isUnread = alert.read_at === null;

  async function handleMarkRead() {
    setError(null);
    setIsMarking(true);
    try {
      await onMarkRead(alert.alert_id);
    } catch (e) {
      setError(describeError(e));
    } finally {
      setIsMarking(false);
    }
  }

  return (
    <div className={styles.wrapper}>
      <div className={`${styles.item} ${isUnread ? styles.unread : ''}`}>
        <span className={styles.icon} aria-hidden="true">
          <ShieldAlert size={20} />
        </span>

        <div className={styles.text}>
          <span className={styles.title}>
            Alerta sobre {childAlias ? `@${childAlias}` : 'uno de tus hijos'}
            {isUnread && <span className={styles.newBadge}>Sin leer</span>}
          </span>
          <span className={styles.meta}>
            Ocurrió el {formatDateTime(alert.event_at)}
            {alert.read_at && ` · Leída el ${formatDateTime(alert.read_at)}`}
          </span>
        </div>

        {isUnread && (
          <button type="button" className={styles.actionButton} onClick={handleMarkRead} disabled={isMarking}>
            <Check size={14} /> {isMarking ? 'Marcando…' : 'Marcar como leída'}
          </button>
        )}
      </div>

      {error && <ErrorNotice message={error} />}
    </div>
  );
}
