import { Info } from 'lucide-react';
import styles from './PreviewNotice.module.scss';

interface PreviewNoticeProps {
  // Qué falta para que la sección sea real (ej. "las alertas del Risk Engine").
  pending: string;
}

// Aviso para las secciones que todavía muestran datos de ejemplo: evita que un
// tutor real tome por verdadero lo que ve o crea que una acción (revocar un
// dispositivo, cambiar un nivel) llegó al servidor.
export function PreviewNotice({ pending }: PreviewNoticeProps) {
  return (
    <div className={styles.notice} role="note">
      <Info size={18} className={styles.icon} />
      <p className={styles.text}>
        <strong>Vista previa con datos de ejemplo.</strong> Todavía no está conectada a {pending}: lo que ves no
        corresponde a tus hijos y los cambios que hagas acá no se guardan.
      </p>
    </div>
  );
}
