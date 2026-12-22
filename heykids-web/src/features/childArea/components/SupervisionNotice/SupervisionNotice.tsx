import { Eye } from 'lucide-react';
import styles from './SupervisionNotice.module.scss';

// Aviso al chico (R-03 del roadmap, docs/m8-supervision.md §1.1): sus tutores
// pueden leer sus chats, y lo que habla con un tutor no es confidencial frente
// a los otros. Mismo texto que en la app. Aparece una vez en Chats (con
// «Entendido») y queda fijo en Perfil para volver a leerlo cuando quiera.

interface SupervisionNoticeProps {
  // Si se pasa, es el aviso de la primera vez: suma el botón para cerrarlo.
  onDismiss?: () => void;
}

export function SupervisionNotice({ onDismiss }: SupervisionNoticeProps) {
  return (
    <div className={styles.notice} role="note">
      <div className={styles.body}>
        <Eye size={18} className={styles.icon} aria-hidden="true" />
        <p>
          Tus tutores pueden leer tus chats: los que tenés con tus amigos y también los que tenés con cada tutor.
          {onDismiss ? ' Lo podés volver a ver en Perfil.' : ''}
        </p>
      </div>
      {onDismiss && (
        <button type="button" className={styles.button} onClick={onDismiss}>
          Entendido
        </button>
      )}
    </div>
  );
}
