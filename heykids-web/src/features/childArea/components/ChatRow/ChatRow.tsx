import { ChevronRight } from 'lucide-react';
import styles from './ChatRow.module.scss';

interface ChatRowProps {
  alias: string;
  subtitle: string;
  onOpen: () => void;
  // Sin chat posible ni historial para leer: la fila se ve pero no se abre.
  disabled?: boolean;
  isOpening?: boolean;
}

// Una fila de la lista de chats del chico (un tutor o un amigo).
export function ChatRow({ alias, subtitle, onOpen, disabled = false, isOpening = false }: ChatRowProps) {
  return (
    <button
      type="button"
      className={styles.row}
      onClick={onOpen}
      disabled={disabled || isOpening}
      aria-label={`Abrir chat con @${alias}`}
    >
      <span className={styles.avatar} aria-hidden="true">
        {alias.slice(0, 1).toUpperCase()}
      </span>
      <span className={styles.text}>
        <span className={styles.alias}>@{alias}</span>
        <span className={styles.meta}>{isOpening ? 'Abriendo…' : subtitle}</span>
      </span>
      {!disabled && <ChevronRight size={18} className={styles.chevron} />}
    </button>
  );
}
