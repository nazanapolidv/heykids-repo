import type { ReactNode } from 'react';
import styles from './ChildCard.module.scss';

interface ChildCardProps {
  alias: string;
  birthDate: string;
  children?: ReactNode;
}

export function ChildCard({ alias, birthDate, children }: ChildCardProps) {
  return (
    <div className={styles.card}>
      <div className={styles.header}>
        <span className={styles.alias}>@{alias}</span>
        <span className={styles.birthDate}>Nacimiento: {birthDate}</span>
      </div>
      {children}
    </div>
  );
}
