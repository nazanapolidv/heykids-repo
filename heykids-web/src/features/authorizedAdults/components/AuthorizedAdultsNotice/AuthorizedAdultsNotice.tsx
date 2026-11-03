import { ShieldCheck } from 'lucide-react';
import styles from './AuthorizedAdultsNotice.module.scss';

// Aviso permanente de cómo funciona la autorización: qué hace falta para
// activarla y qué puede (y qué no) un adulto autorizado. Es el diseño aprobado de
// M4.5 §5.4-5.5 y lo que hace el backend; no promete nada más.
export function AuthorizedAdultsNotice() {
  return (
    <div className={styles.notice} role="note">
      <ShieldCheck size={18} className={styles.icon} />
      <p className={styles.text}>
        Un adulto autorizado puede chatear solo con el hijo para el que lo autorizás, y no puede supervisar a nadie.
        Autorizarlo necesita tres cosas: que el adulto acepte, que apruebe el tutor principal y que apruebe otro tutor
        secundario. Cualquier tutor puede suspenderlo al instante. Los tutores pueden leer esas conversaciones desde
        Supervisión.
      </p>
    </div>
  );
}
