import { useEffect, useRef } from 'react';
import { Sparkles, X } from 'lucide-react';
import { POST_MVP_FEATURES } from './postMvpFeatures';
import styles from './PremiumModal.module.scss';

interface PremiumModalProps {
  onClose: () => void;
}

export function PremiumModal({ onClose }: PremiumModalProps) {
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const previousFocus = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    closeRef.current?.focus();
    document.body.style.overflow = 'hidden';
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') onClose();
    }
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.body.style.overflow = previousOverflow;
      previousFocus?.focus();
    };
  }, [onClose]);

  return (
    <div className={styles.overlay} onClick={onClose}>
      <div
        className={styles.dialog}
        role="dialog"
        aria-modal="true"
        aria-labelledby="premium-modal-title"
        onClick={(event) => event.stopPropagation()}
      >
        <button ref={closeRef} type="button" className={styles.close} onClick={onClose} aria-label="Cerrar">
          <X size={20} />
        </button>

        <div className={styles.header}>
          <span className={styles.badge}>
            <Sparkles size={14} /> Próximamente
          </span>
          <h3 id="premium-modal-title">Lo que trae Premium</h3>
          <p>
            Estas funciones quedaron fuera de la primera versión de HeyKids! y son las próximas en las que vamos a
            trabajar.
          </p>
        </div>

        <ul className={styles.list}>
          {POST_MVP_FEATURES.map((feature) => (
            <li key={feature.title}>
              <strong>{feature.title}</strong>
              <span>{feature.text}</span>
            </li>
          ))}
        </ul>

        <div className={styles.footer}>
          <p>Premium todavía no se puede contratar.</p>
          <button type="button" className={styles.okButton} onClick={onClose}>
            Entendido
          </button>
        </div>
      </div>
    </div>
  );
}
