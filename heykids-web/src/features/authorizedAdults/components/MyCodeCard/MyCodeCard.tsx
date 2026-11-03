import { useState } from 'react';
import { Copy } from 'lucide-react';
import styles from './MyCodeCard.module.scss';

interface MyCodeCardProps {
  alias: string;
  code: string;
}

type CopyState = 'idle' | 'copied' | 'failed';

// El backend todavía no busca adultos por alias, así que para autorizar a alguien
// el tutor necesita su id de cuenta: acá cada adulto ve el suyo para pasarlo.
export function MyCodeCard({ alias, code }: MyCodeCardProps) {
  const [copyState, setCopyState] = useState<CopyState>('idle');

  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopyState('copied');
    } catch {
      // Sin permiso de portapapeles: el código queda a la vista para copiarlo a mano.
      setCopyState('failed');
    }
  }

  return (
    <section className={styles.card} aria-label="Tu código de adulto">
      <h2 className={styles.title}>Tu código de adulto</h2>
      <p className={styles.text}>
        Si un tutor quiere autorizarte para chatear con su hijo, pasale este código. Sirve para eso y nada más.
      </p>
      <div className={styles.row}>
        <span className={styles.alias}>@{alias}</span>
        <code className={styles.code}>{code}</code>
        <button type="button" className={styles.copy} onClick={copy}>
          <Copy size={14} /> {copyState === 'copied' ? 'Copiado' : 'Copiar'}
        </button>
      </div>
      {copyState === 'failed' && (
        <p className={styles.fail} role="status">
          No pudimos copiarlo solo. Seleccioná el código y copialo a mano.
        </p>
      )}
    </section>
  );
}
