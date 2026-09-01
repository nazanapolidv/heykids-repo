import { Check, Eye } from 'lucide-react';
import { ALERT_REASON_LABELS } from '../../mockData';
import type { Alert, AlertStatus } from '../../types';
import styles from './AlertItem.module.scss';

const STATUS_LABELS: Record<AlertStatus, string> = {
  OPEN: 'Abierta',
  SEEN: 'Vista',
  RESOLVED: 'Resuelta',
};

interface AlertItemProps {
  alert: Alert;
  childName: string;
  onMarkSeen: (id: string) => void;
  onResolve: (id: string) => void;
}

export function AlertItem({ alert, childName, onMarkSeen, onResolve }: AlertItemProps) {
  const formattedDate = new Date(alert.createdAt).toLocaleString('es-AR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });

  return (
    <div className={styles.item}>
      <div className={styles.info}>
        <span className={`risk-badge risk-badge--${alert.severity.toLowerCase()}`}>
          {alert.severity === 'RED' ? 'Rojo' : 'Amarillo'}
        </span>
        <div>
          <div className={styles.reason}>
            {ALERT_REASON_LABELS[alert.reasonCode] ?? alert.reasonCode} · {childName}
          </div>
          <div className={styles.meta}>
            {formattedDate} · {STATUS_LABELS[alert.status]}
          </div>
        </div>
      </div>
      <div className={styles.actions}>
        {alert.status === 'OPEN' && (
          <button type="button" className={styles.actionButton} onClick={() => onMarkSeen(alert.id)}>
            <Eye size={14} /> Marcar vista
          </button>
        )}
        {alert.status !== 'RESOLVED' && (
          <button type="button" className={styles.actionButtonPrimary} onClick={() => onResolve(alert.id)}>
            <Check size={14} /> Resolver
          </button>
        )}
      </div>
    </div>
  );
}
