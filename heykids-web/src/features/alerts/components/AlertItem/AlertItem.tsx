import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, MessageCircle, ShieldAlert } from 'lucide-react';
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

// Una alerta del backend trae solo quién (subject_child_id), en qué conversación,
// cuándo y si ya se leyó. No hay motivo ni nivel de riesgo para mostrar, y no se
// inventan. «Ver conversación» sigue disponible aunque la alerta ya esté leída:
// leerla no la cierra. Abrirla NO la marca como leída.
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

        <div className={styles.actions}>
          {/* El hilo vuelve a pedir permiso de supervisión (M8): el id solo no da acceso. */}
          <Link
            to={`/dashboard/supervision/${alert.subject_child_id}/${alert.conversation_id}`}
            state={{ fromAlert: true }}
            className={`${styles.actionButton} ${styles.primaryAction}`}
          >
            <MessageCircle size={14} /> Ver conversación
          </Link>
          {isUnread && (
            <button type="button" className={styles.actionButton} onClick={handleMarkRead} disabled={isMarking}>
              <Check size={14} /> {isMarking ? 'Marcando…' : 'Marcar como leída'}
            </button>
          )}
        </div>
      </div>

      {error && <ErrorNotice message={error} />}
    </div>
  );
}
