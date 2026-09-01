import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Wordmark } from '../Wordmark';
import styles from './AppLayout.module.scss';

interface AppLayoutProps {
  children: ReactNode;
  // Slot para acciones a la derecha del header (ej. LogoutButton). AppLayout
  // no conoce features/auth — quien lo instancia (app/AppRouter) decide qué
  // va acá, así shared/ no depende de ninguna feature.
  headerEnd?: ReactNode;
}

export function AppLayout({ children, headerEnd }: AppLayoutProps) {
  return (
    <div className={styles.layout}>
      <header className={styles.header}>
        <Link to="/" className={styles.logo}>
          <Wordmark />
        </Link>
        {headerEnd}
      </header>
      <main className={styles.main}>{children}</main>
    </div>
  );
}
