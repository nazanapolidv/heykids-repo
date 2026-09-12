import { ArrowLeftRight, Check, X } from 'lucide-react';
import styles from './ApprovalItem.module.scss';

interface ApprovalItemProps {
  childAlias: string;
  otherAlias: string;
  createdAt: string;
  isDeciding: boolean;
  onApprove: () => void;
  onReject: () => void;
}

function initialsOf(alias: string): string {
  return alias.slice(0, 2).toUpperCase();
}

export function ApprovalItem({ childAlias, otherAlias, createdAt, isDeciding, onApprove, onReject }: ApprovalItemProps) {
  const formattedDate = new Date(createdAt).toLocaleString('es-AR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });

  return (
    <div className={styles.item}>
      <div className={styles.pair}>
        <span className={styles.avatar}>{initialsOf(childAlias)}</span>
        <span className={styles.alias}>@{childAlias}</span>
        <ArrowLeftRight size={16} className={styles.connector} />
        <span className={styles.alias}>@{otherAlias}</span>
        <span className={styles.avatar}>{initialsOf(otherAlias)}</span>
      </div>

      <div className={styles.footer}>
        <span className={styles.meta}>Solicitud de contacto · {formattedDate}</span>
        <div className={styles.actions}>
          <button type="button" className={styles.rejectButton} onClick={onReject} disabled={isDeciding}>
            <X size={14} /> Rechazar
          </button>
          <button type="button" className={styles.approveButton} onClick={onApprove} disabled={isDeciding}>
            <Check size={14} /> Aprobar
          </button>
        </div>
      </div>
    </div>
  );
}
