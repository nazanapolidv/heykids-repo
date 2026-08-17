import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Wordmark } from '../Wordmark';
import styles from './AppLayout.module.scss';

export function AppLayout({ children }: { children: ReactNode }) {
  return (
    <div className={styles.layout}>
      <header className={styles.header}>
        <Link to="/" className={styles.logo}>
          <Wordmark />
        </Link>
      </header>
      <main className={styles.main}>{children}</main>
    </div>
  );
}
