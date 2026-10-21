import { Eye } from 'lucide-react';
import styles from './SupervisionNotice.module.scss';

// Aviso permanente (lo pide el contrato M8): con tutela vigente se puede leer
// TODO el historial de un hijo, también lo que habla con el otro tutor. Debe
// verse siempre que se muestre contenido supervisado, no solo una vez.
export function SupervisionNotice() {
  return (
    <div className={styles.notice} role="note">
      <Eye size={18} className={styles.icon} />
      <p className={styles.text}>
        Los tutores con tutela vigente de un hijo pueden leer todo su historial de conversaciones, incluidas las que
        mantiene con el otro tutor. Esta pantalla es solo de lectura: no se puede enviar, editar ni borrar mensajes.
      </p>
    </div>
  );
}
