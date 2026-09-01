import { Link } from 'react-router-dom';
import styles from './ChildSummaryCard.module.scss';

interface ChildSummaryCardProps {
  childName: string;
  supervisionLevelLabel: string;
  openAlertsCount: number;
  activeDevicesCount: number;
}

export function ChildSummaryCard({
  childName,
  supervisionLevelLabel,
  openAlertsCount,
  activeDevicesCount,
}: ChildSummaryCardProps) {
  return (
    <div className={styles.card}>
      <h3 className={styles.name}>{childName}</h3>
      <p className={styles.level}>{supervisionLevelLabel}</p>
      <div className={styles.stats}>
        <span>{openAlertsCount === 1 ? '1 alerta abierta' : `${openAlertsCount} alertas abiertas`}</span>
        <span>
          {activeDevicesCount === 1 ? '1 dispositivo activo' : `${activeDevicesCount} dispositivos activos`}
        </span>
      </div>
      <div className={styles.links}>
        <Link to="/dashboard/supervision" className={styles.link}>
          Supervisión
        </Link>
        <Link to="/dashboard/alerts" className={styles.link}>
          Alertas
        </Link>
      </div>
    </div>
  );
}
