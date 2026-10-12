import { useState } from 'react';
import { UserMinus } from 'lucide-react';
import { formatDateTime } from '../../../../shared/format/formatDateTime';
import type { ContactRelationship } from '../../types';
import styles from './ContactRelationshipItem.module.scss';

interface ContactRelationshipItemProps {
  relationship: ContactRelationship;
  // Solo el PRIMARY vigente del hijo puede revocar.
  canRevoke: boolean;
  isRevoking: boolean;
  onRevoke: () => void;
}

export function ContactRelationshipItem({ relationship, canRevoke, isRevoking, onRevoke }: ContactRelationshipItemProps) {
  const [isConfirming, setIsConfirming] = useState(false);
  const isActive = relationship.status === 'ACTIVE';

  function confirm() {
    setIsConfirming(false);
    onRevoke();
  }

  return (
    <div className={styles.item}>
      <div className={styles.info}>
        <span className={styles.alias}>@{relationship.other_alias}</span>
        <span className={`${styles.status} ${isActive ? styles.statusActive : styles.statusRevoked}`}>
          {isActive ? 'Activo' : 'Revocado'}
        </span>
        <span className={styles.meta}>
          Desde {formatDateTime(relationship.created_at)}
          {relationship.revoked_at && ` · Revocado ${formatDateTime(relationship.revoked_at)}`}
        </span>
      </div>

      {isActive && canRevoke && !isConfirming && (
        <button
          type="button"
          className={styles.revokeButton}
          onClick={() => setIsConfirming(true)}
          disabled={isRevoking}
        >
          <UserMinus size={14} /> {isRevoking ? 'Revocando…' : 'Revocar contacto'}
        </button>
      )}

      {isActive && canRevoke && isConfirming && (
        <div className={styles.confirm}>
          <span className={styles.confirmText}>
            ¿Revocar? Para volver a hablar, tu hijo tendrá que enviar otra solicitud.
          </span>
          <button type="button" className={styles.cancelButton} onClick={() => setIsConfirming(false)}>
            Cancelar
          </button>
          <button type="button" className={styles.confirmButton} onClick={confirm}>
            Revocar
          </button>
        </div>
      )}

      {isActive && !canRevoke && <span className={styles.note}>Solo el tutor principal puede revocarlo.</span>}
    </div>
  );
}
