import styles from './ChildCard.module.scss';

interface ChildCardProps {
  alias: string;
  birthDate: string;
}

export function ChildCard({ alias, birthDate }: ChildCardProps) {
  return (
    <div className={styles.card}>
      <span className={styles.alias}>@{alias}</span>
      <span className={styles.birthDate}>Nacimiento: {birthDate}</span>
    </div>
  );
}
