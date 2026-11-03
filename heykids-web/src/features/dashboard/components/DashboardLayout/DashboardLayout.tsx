import type { ReactNode } from 'react';
import { NavLink } from 'react-router-dom';
import styles from './DashboardLayout.module.scss';

// preview: la sección todavía muestra datos de ejemplo (ver PreviewNotice).
const NAV_ITEMS = [
  { to: '/dashboard', label: 'Resumen', end: true },
  { to: '/dashboard/supervision', label: 'Supervisión' },
  { to: '/dashboard/alerts', label: 'Alertas' },
  { to: '/dashboard/contacts', label: 'Contactos' },
  { to: '/dashboard/adults', label: 'Adultos autorizados' },
  { to: '/dashboard/chat', label: 'Chat' },
  { to: '/dashboard/family', label: 'Familia' },
  { to: '/dashboard/devices', label: 'Dispositivos', preview: true },
];

interface DashboardLayoutProps {
  children: ReactNode;
  // Secciones del menú (por ruta) que tienen novedades para mostrar.
  badges?: Record<string, boolean>;
}

export function DashboardLayout({ children, badges = {} }: DashboardLayoutProps) {
  return (
    <div className={styles.wrapper}>
      <nav className={styles.nav}>
        {NAV_ITEMS.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.end} className={styles.navLink}>
            {item.label}
            {item.preview && <span className={styles.previewTag}>Ejemplo</span>}
            {badges[item.to] && <span className={styles.newTag}>Nuevo</span>}
          </NavLink>
        ))}
      </nav>
      <div className={styles.content}>{children}</div>
    </div>
  );
}
