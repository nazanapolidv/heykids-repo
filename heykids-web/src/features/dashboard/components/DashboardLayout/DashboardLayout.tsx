import { useEffect, useRef, type ReactNode } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import styles from './DashboardLayout.module.scss';

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Resumen', end: true },
  { to: '/dashboard/supervision', label: 'Supervisión' },
  { to: '/dashboard/alerts', label: 'Alertas' },
  { to: '/dashboard/contacts', label: 'Contactos' },
  { to: '/dashboard/adults', label: 'Adultos autorizados' },
  { to: '/dashboard/chat', label: 'Chat' },
  { to: '/dashboard/family', label: 'Familia' },
];

interface DashboardLayoutProps {
  children: ReactNode;
  chatOnly?: boolean;
  // Secciones del menú (por ruta) que tienen novedades para mostrar.
  badges?: Record<string, boolean>;
}

export function DashboardLayout({ children, badges = {}, chatOnly = false }: DashboardLayoutProps) {
  const navRef = useRef<HTMLElement>(null);
  const { pathname } = useLocation();

  // En el celular el menú es una fila deslizable: si se entra directo a una
  // sección del final (un enlace, recargar), la marcada quedaría fuera de la
  // pantalla. 'nearest' no mueve nada si ya se ve, ni desplaza la página.
  useEffect(() => {
    const active = navRef.current?.querySelector<HTMLElement>('a.active');
    active?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
  }, [pathname]);

  return (
    <div className={styles.wrapper}>
      <nav className={styles.nav} ref={navRef} aria-label="Secciones del panel">
        {(chatOnly ? NAV_ITEMS.filter((item) => item.to === '/dashboard/chat') : NAV_ITEMS).map((item) => (
          <NavLink key={item.to} to={item.to} end={item.end} className={styles.navLink}>
            {item.label}
            {badges[item.to] && <span className={styles.newTag}>Nuevo</span>}
          </NavLink>
        ))}
      </nav>
      <div className={styles.content}>{children}</div>
    </div>
  );
}
