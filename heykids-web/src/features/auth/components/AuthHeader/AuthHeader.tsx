import { Link } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { Wordmark } from '../../../../shared/components/Wordmark';
import styles from './AuthHeader.module.scss';

export function AuthHeader() {
  return (
    <header className={styles.header}>
      <Link to="/" className={styles.logoLink}>
        <Wordmark />
      </Link>
      <Link to="/" className={styles.backLink}>
        <ArrowLeft size={16} />
        Volver al inicio
      </Link>
    </header>
  );
}
