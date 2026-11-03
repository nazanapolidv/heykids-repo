import styles from './ConfirmPanel.module.scss';

interface ConfirmPanelProps {
  // Qué va a pasar, en lenguaje de tutor. Estas acciones no se deshacen solas.
  message: string;
  confirmLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
  isBusy: boolean;
  // Lo que respondió el backend si la acción falló (409, 403…); el panel queda
  // abierto para que el tutor lo lea.
  error?: string | null;
}

// Confirmación en línea para acciones estructurales de la Familia (transferir
// la tutela principal, archivar, salir). Es solo presentación: quien la usa
// decide cuándo se muestra y qué hace al confirmar.
export function ConfirmPanel({ message, confirmLabel, onConfirm, onCancel, isBusy, error }: ConfirmPanelProps) {
  return (
    <div className={styles.panel} role="alertdialog" aria-label="Confirmar acción">
      <p className={styles.message}>{message}</p>
      {error && (
        <p className={styles.error} role="alert">
          {error}
        </p>
      )}
      <div className={styles.actions}>
        <button type="button" className={styles.confirm} onClick={onConfirm} disabled={isBusy}>
          {isBusy ? 'Procesando…' : confirmLabel}
        </button>
        <button type="button" className={styles.cancel} onClick={onCancel} disabled={isBusy}>
          Cancelar
        </button>
      </div>
    </div>
  );
}
