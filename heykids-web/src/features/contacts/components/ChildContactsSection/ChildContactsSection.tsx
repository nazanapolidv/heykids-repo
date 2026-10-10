import { useState } from 'react';
import type { SupervisedChild } from '../../types';
import { ChildContactsCard } from '../ChildContactsCard';
import styles from './ChildContactsSection.module.scss';

interface ChildContactsSectionProps {
  supervisedChildren: SupervisedChild[];
}

export function ChildContactsSection({ supervisedChildren }: ChildContactsSectionProps) {
  // Un contacto es una relación entre dos hijos y se muestra en la tarjeta de
  // cada uno: cuando se revoca desde una, hay que recargar todas, no solo esa.
  const [refreshToken, setRefreshToken] = useState(0);

  return (
    <section className={styles.section}>
      <h2 className={styles.title}>Contactos de tus hijos</h2>
      <p className={styles.subtitle}>
        Con quién se pueden comunicar tus hijos. Si revocás un contacto, deja de poder hablar con tu hijo hasta que se
        apruebe una solicitud nueva.
      </p>

      <div className={styles.list}>
        {supervisedChildren.length === 0 && <p className={styles.empty}>Todavía no agregaste ningún hijo.</p>}
        {supervisedChildren.map((child) => (
          <ChildContactsCard
            key={child.id}
            child={child}
            refreshToken={refreshToken}
            onRelationshipChanged={() => setRefreshToken((token) => token + 1)}
          />
        ))}
      </div>
    </section>
  );
}
