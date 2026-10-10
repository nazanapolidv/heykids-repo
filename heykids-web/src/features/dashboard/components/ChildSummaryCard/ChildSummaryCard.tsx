import { Link } from 'react-router-dom';
import styles from './ChildSummaryCard.module.scss';

interface ChildSummaryCardProps {
  childAlias: string;
  roleLabel: string;
  // null mientras no se pudieron cargar los conteos.
  activeContactsCount: number | null;
  activeBlocksCount: number | null;
}

function plural(count: number, singular: string, pluralForm: string) {
  return count === 1 ? `1 ${singular}` : `${count} ${pluralForm}`;
}

export function ChildSummaryCard({
  childAlias,
  roleLabel,
  activeContactsCount,
  activeBlocksCount,
}: ChildSummaryCardProps) {
  return (
    <div className={styles.card}>
      <h3 className={styles.name}>@{childAlias}</h3>
      <p className={styles.role}>{roleLabel}</p>
      <div className={styles.stats}>
        <span>
          {activeContactsCount === null ? '—' : plural(activeContactsCount, 'contacto activo', 'contactos activos')}
        </span>
        <span>
          {activeBlocksCount === null ? '—' : plural(activeBlocksCount, 'bloqueo activo', 'bloqueos activos')}
        </span>
      </div>
      <div className={styles.links}>
        <Link to="/dashboard/contacts" className={styles.link}>
          Contactos
        </Link>
        <Link to="/dashboard/family" className={styles.link}>
          Familia
        </Link>
      </div>
    </div>
  );
}
