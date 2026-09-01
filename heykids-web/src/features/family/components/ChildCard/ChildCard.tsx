import { useState, type FormEvent } from 'react';
import { UserPlus, X } from 'lucide-react';
import styles from './ChildCard.module.scss';

interface SecondaryTutor {
  relationshipId: string;
  email: string;
}

interface ChildCardProps {
  childName: string;
  alias?: string;
  secondaryTutors: SecondaryTutor[];
  onInvite: (email: string) => void;
  onRevoke: (relationshipId: string) => void;
}

export function ChildCard({ childName, alias, secondaryTutors, onInvite, onRevoke }: ChildCardProps) {
  const [email, setEmail] = useState('');

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!email.trim()) return;
    onInvite(email.trim());
    setEmail('');
  }

  return (
    <div className={styles.card}>
      <div className={styles.header}>
        <h3 className={styles.name}>{childName}</h3>
        {alias && <span className={styles.alias}>{alias}</span>}
      </div>

      <div className={styles.tutors}>
        {secondaryTutors.length === 0 && <p className={styles.empty}>Sin tutores secundarios todavía.</p>}
        {secondaryTutors.map((tutor) => (
          <div key={tutor.relationshipId} className={styles.tutorRow}>
            <span>{tutor.email}</span>
            <button
              type="button"
              className={styles.revokeButton}
              onClick={() => onRevoke(tutor.relationshipId)}
              aria-label="Revocar tutor secundario"
            >
              <X size={14} />
            </button>
          </div>
        ))}
      </div>

      <form className={styles.inviteForm} onSubmit={handleSubmit}>
        <input
          type="email"
          placeholder="email@ejemplo.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className={styles.input}
        />
        <button type="submit" className={styles.inviteButton}>
          <UserPlus size={14} /> Invitar
        </button>
      </form>
    </div>
  );
}
