import type { ReactNode } from 'react';
import { NavLink } from 'react-router-dom';
import styles from './ChildLayout.module.scss';

const NAV_ITEMS = [
  { to: '/chico', label: 'Chats', end: true },
  { to: '/chico/perfil', label: 'Perfil' },
];

// Marco del área del chico: solo dos secciones, en una fila arriba del contenido.
export function ChildLayout({ children }: { children: ReactNode }) {
  return (
    <div className={styles.wrapper}>
      <nav className={styles.nav} aria-label="Secciones">
        {NAV_ITEMS.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.end} className={styles.navLink}>
            {item.label}
          </NavLink>
        ))}
      </nav>
      <div>{children}</div>
    </div>
  );
}
