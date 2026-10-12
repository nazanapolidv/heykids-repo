import styles from './LoadingState.module.scss';

interface LoadingStateProps {
  // Qué se está cargando, si aporta ("Cargando tus hijos…").
  label?: string;
}

export function LoadingState({ label = 'Cargando…' }: LoadingStateProps) {
  return (
    <p className={styles.loading} role="status">
      {label}
    </p>
  );
}
