import { useAuth } from '../auth/context/AuthContext';
import { PageHeader } from '../../shared/components/PageHeader';
import { ChangePinForm } from './components/ChangePinForm';
import { SupervisionNotice } from './components/SupervisionNotice';
import styles from './ChildProfilePage.module.scss';

// Perfil del chico: su alias, el aviso de supervisión fijo (R-03: en Chats
// sale solo la primera vez) y el cambio de PIN.
export function ChildProfilePage() {
  const { session } = useAuth();

  return (
    <div>
      <PageHeader title="Perfil" />

      <div className={styles.card}>
        <span className={styles.alias}>@{session?.alias}</span>
        <span className={styles.hint}>Este es tu alias: con esto te encuentran tus amigos.</span>
      </div>

      <SupervisionNotice />

      <ChangePinForm />
    </div>
  );
}
