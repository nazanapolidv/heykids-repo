import type { ReactNode } from 'react';
import { Check } from 'lucide-react';
import { HeyKidsLogo } from '../../../../shared/components/HeyKidsLogo';
import styles from './AuthBrandPanel.module.scss';

const DEFAULT_FEATURES = [
  'Comunicación 100% supervisada por vos',
  'Risk Engine con alertas en tiempo real',
  'Cifrado en tránsito y en reposo',
  'Sin publicidad',
];

interface AuthBrandPanelProps {
  title?: ReactNode;
  description?: string;
  features?: string[];
}

export function AuthBrandPanel({
  title = (
    <>
      Un mundo digital
      <br />
      seguro para los chicos.
    </>
  ),
  description = 'Supervisá la vida digital de tus hijos con tranquilidad, desde un solo panel.',
  features = DEFAULT_FEATURES,
}: AuthBrandPanelProps) {
  return (
    <aside className={styles.panel}>
      <HeyKidsLogo size={56} />
      <h1 className={styles.title}>{title}</h1>
      <p className={styles.description}>{description}</p>
      <ul className={styles.features}>
        {features.map((item) => (
          <li key={item}>
            <span className={styles.checkIcon}>
              <Check size={14} />
            </span>
            {item}
          </li>
        ))}
      </ul>
    </aside>
  );
}
