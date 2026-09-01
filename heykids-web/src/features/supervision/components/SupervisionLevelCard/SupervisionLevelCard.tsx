import { SUPERVISION_LEVEL_INFO } from '../../mockData';
import type { SupervisionLevel } from '../../types';
import styles from './SupervisionLevelCard.module.scss';

const LEVELS: SupervisionLevel[] = ['FULL', 'MODERATE', 'EXCEPTIONS'];

interface SupervisionLevelCardProps {
  childName: string;
  level: SupervisionLevel;
  onChange: (level: SupervisionLevel) => void;
}

export function SupervisionLevelCard({ childName, level, onChange }: SupervisionLevelCardProps) {
  return (
    <div className={styles.card}>
      <h3 className={styles.name}>{childName}</h3>
      <div className={styles.options}>
        {LEVELS.map((option) => {
          const isActive = option === level;
          return (
            <button
              key={option}
              type="button"
              className={`${styles.option} ${isActive ? styles.optionActive : ''}`}
              onClick={() => onChange(option)}
              aria-pressed={isActive}
            >
              {SUPERVISION_LEVEL_INFO[option].label}
            </button>
          );
        })}
      </div>
      <p className={styles.description}>{SUPERVISION_LEVEL_INFO[level].description}</p>
    </div>
  );
}
