import styles from './ErrorNotice.module.scss';

interface ErrorNoticeProps {
  message: string;
  // Si se pasa, aparece el botón "Reintentar". Va en los errores de carga; los
  // errores de una acción puntual (aprobar, revocar) no lo necesitan.
  onRetry?: () => void;
}

export function ErrorNotice({ message, onRetry }: ErrorNoticeProps) {
  return (
    <div className={styles.notice} role="alert">
      <p className={styles.message}>{message}</p>
      {onRetry && (
        <button type="button" className={styles.retryButton} onClick={onRetry}>
          Reintentar
        </button>
      )}
    </div>
  );
}
