import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import styles from './StatTile.module.scss';

interface StatTileProps {
  icon: ReactNode;
  label: string;
  value: number | string;
  // Marca los números que todavía no vienen del backend (alertas, dispositivos).
  badge?: string;
  // Si se pasa, el tile completo es un link.
  to?: string;
}

export function StatTile({ icon, label, value, badge, to }: StatTileProps) {
  const content = (
    <>
      <span className={styles.icon}>{icon}</span>
      <div>
        <div className={styles.value}>{value}</div>
        <div className={styles.label}>{label}</div>
      </div>
      {badge && <span className={styles.badge}>{badge}</span>}
    </>
  );

  return to ? (
    <Link to={to} className={`${styles.tile} ${styles.tileLink}`}>
      {content}
    </Link>
  ) : (
    <div className={styles.tile}>{content}</div>
  );
}
