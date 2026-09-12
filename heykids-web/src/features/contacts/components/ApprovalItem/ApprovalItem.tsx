import { Check, X } from 'lucide-react';
import type { ContactApproval } from '../../types';
import styles from './ApprovalItem.module.scss';

interface ApprovalItemProps {
  approval: ContactApproval;
  onApprove: (id: string) => void;
  onReject: (id: string) => void;
  isDeciding: boolean;
}

export function ApprovalItem({ approval, onApprove, onReject, isDeciding }: ApprovalItemProps) {
  const formattedDate = new Date(approval.created_at).toLocaleString('es-AR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });

  return (
    <div className={styles.item}>
      <div className={styles.info}>
        <div className={styles.pair}>
          @{approval.child_alias} ↔ @{approval.other_alias}
        </div>
        <div className={styles.meta}>Solicitud {formattedDate}</div>
      </div>
      <div className={styles.actions}>
        <button
          type="button"
          className={styles.rejectButton}
          onClick={() => onReject(approval.id)}
          disabled={isDeciding}
        >
          <X size={14} /> Rechazar
        </button>
        <button
          type="button"
          className={styles.approveButton}
          onClick={() => onApprove(approval.id)}
          disabled={isDeciding}
        >
          <Check size={14} /> Aprobar
        </button>
      </div>
    </div>
  );
}
