import { useState } from 'react';
import { Check, X } from 'lucide-react';
import styles from './DecisionButtons.module.scss';

interface DecisionButtonsProps {
  isBusy: boolean;
  approveLabel?: string;
  rejectLabel?: string;
  // Si se pasa, aprobar pide una confirmación con este texto (para lo que no se
  // puede deshacer, como aprobar una revocación).
  confirmApprove?: string;
  onApprove: () => void;
  onReject: () => void;
}

export function DecisionButtons({
  isBusy,
  approveLabel = 'Aprobar',
  rejectLabel = 'Rechazar',
  confirmApprove,
  onApprove,
  onReject,
}: DecisionButtonsProps) {
  const [isConfirming, setIsConfirming] = useState(false);

  function handleApprove() {
    if (confirmApprove && !isConfirming) {
      setIsConfirming(true);
      return;
    }
    setIsConfirming(false);
    onApprove();
  }

  if (isConfirming) {
    return (
      <div className={styles.confirm}>
        <span className={styles.confirmText}>{confirmApprove}</span>
        <button type="button" className={styles.button} onClick={() => setIsConfirming(false)}>
          Cancelar
        </button>
        <button type="button" className={styles.approve} onClick={handleApprove} disabled={isBusy}>
          {approveLabel}
        </button>
      </div>
    );
  }

  return (
    <div className={styles.actions}>
      <button type="button" className={styles.approve} onClick={handleApprove} disabled={isBusy}>
        <Check size={14} /> {approveLabel}
      </button>
      <button type="button" className={styles.button} onClick={onReject} disabled={isBusy}>
        <X size={14} /> {rejectLabel}
      </button>
    </div>
  );
}
