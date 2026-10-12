import { Ban, Unlock } from 'lucide-react';
import { BLOCK_REASON_LABELS } from '../../blockReasons';
import { formatDateTime } from '../../../../shared/format/formatDateTime';
import type { ContactBlock } from '../../types';
import styles from './BlockItem.module.scss';

interface BlockItemProps {
  block: ContactBlock;
  childAlias: string;
  // Solo el PRIMARY vigente del hijo puede levantar el bloqueo.
  canResolve: boolean;
  isResolving: boolean;
  onResolve: () => void;
}

export function BlockItem({ block, childAlias, canResolve, isResolving, onResolve }: BlockItemProps) {
  const isActive = block.status === 'ACTIVE';

  return (
    <div className={styles.item}>
      <div className={styles.header}>
        <span className={`${styles.icon} ${isActive ? styles.iconActive : styles.iconResolved}`}>
          <Ban size={16} />
        </span>
        <span className={styles.title}>
          @{childAlias} bloqueó a @{block.blocked_alias}
        </span>
        <span className={`${styles.status} ${isActive ? styles.statusActive : styles.statusResolved}`}>
          {isActive ? 'Activo' : 'Resuelto'}
        </span>
      </div>

      <p className={styles.reason}>Motivo: {BLOCK_REASON_LABELS[block.reason] ?? block.reason}</p>

      <div className={styles.footer}>
        <span className={styles.meta}>
          Bloqueado {formatDateTime(block.created_at)}
          {block.resolved_at && ` · Levantado ${formatDateTime(block.resolved_at)}`}
        </span>

        {isActive && canResolve && (
          <button type="button" className={styles.resolveButton} onClick={onResolve} disabled={isResolving}>
            <Unlock size={14} /> {isResolving ? 'Levantando…' : 'Levantar bloqueo'}
          </button>
        )}
        {isActive && !canResolve && (
          <span className={styles.note}>Solo el tutor principal puede levantarlo.</span>
        )}
      </div>
    </div>
  );
}
