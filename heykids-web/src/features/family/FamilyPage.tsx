import { useState } from 'react';
import { PageHeader } from '../../shared/components/PageHeader';
import { MOCK_CHILDREN_PROFILES } from '../../shared/mocks/family';
import { MOCK_SECONDARY_TUTORS } from './mockData';
import { ChildCard } from './components/ChildCard';
import styles from './FamilyPage.module.scss';

// Gestión administrativa de relaciones familiares: invitación de Tutores
// Secundarios por hijo, revocación de relaciones.
//
// Usa datos mock (ver mockData.ts) porque familyService todavía no tiene
// un endpoint real contra el cual pegar (ver memoria project-backend-state).

export function FamilyPage() {
  const [secondaryTutors, setSecondaryTutors] = useState(MOCK_SECONDARY_TUTORS);

  function invite(childId: string, email: string) {
    setSecondaryTutors((prev) => [...prev, { relationshipId: `rel-sec-${Date.now()}`, childId, email }]);
  }

  function revoke(relationshipId: string) {
    setSecondaryTutors((prev) => prev.filter((tutor) => tutor.relationshipId !== relationshipId));
  }

  return (
    <div>
      <PageHeader title="Familia" subtitle="Gestioná a tus hijos y a los tutores secundarios que invitaste." />
      <div className={styles.list}>
        {MOCK_CHILDREN_PROFILES.map((child) => (
          <ChildCard
            key={child.userId}
            childName={child.displayName}
            alias={child.alias}
            secondaryTutors={secondaryTutors
              .filter((tutor) => tutor.childId === child.userId)
              .map((tutor) => ({ relationshipId: tutor.relationshipId, email: tutor.email }))}
            onInvite={(email) => invite(child.userId, email)}
            onRevoke={revoke}
          />
        ))}
      </div>
    </div>
  );
}
