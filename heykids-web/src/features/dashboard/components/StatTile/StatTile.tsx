import type { ReactNode } from 'react';
import styles from './StatTile.module.scss';

interface StatTileProps {
  icon: ReactNode;
  label: string;
  value: number | string;
}

export function StatTile({ icon, label, value }: StatTileProps) {
  return (
    <div className={styles.tile}>
      <span className={styles.icon}>{icon}</span>
      <div>
        <div className={styles.value}>{value}</div>
        <div className={styles.label}>{label}</div>
      </div>
    </div>
  );
}
