import { Link } from 'react-router-dom';
import { Wordmark } from '../../../../shared/components/Wordmark';
import styles from './Nav.module.scss';

// Estado de la sesión del tutor. Lo resuelve app/ (LandingRoute) porque las
// features no se importan entre sí: la landing no conoce el AuthContext.
// 'restoring': todavía no se sabe si hay sesión (recarga de página); no se
// muestran botones para no ofrecer "Ingresar" a alguien que ya está adentro.
export type NavSessionStatus = 'restoring' | 'guest' | 'authenticated';

interface NavProps {
  sessionStatus: NavSessionStatus;
  onLogout: () => void;
}

export function Nav({ sessionStatus, onLogout }: NavProps) {
  return (
    <header className={styles.nav}>
      <div className={styles.bar}>
        <Wordmark />
        <nav className={styles.links}>
          <a href="#funciones">Funciones</a>
          <a href="#plataformas">Plataformas</a>
          <a href="#descargar">Descargar</a>
          <a href="#precios">Precios</a>
          <a href="#quienes-somos">Quiénes somos</a>
          <a href="#contacto">Contacto</a>
        </nav>
        <div className={styles.actions}>
          {sessionStatus === 'guest' && (
            <>
              <Link to="/login" className={styles.loginLink}>
                Ingresar
              </Link>
              <Link to="/register" className={styles.ctaButton}>
                Registrarse
              </Link>
            </>
          )}
          {sessionStatus === 'authenticated' && (
            <>
              <button type="button" className={styles.loginLink} onClick={onLogout}>
                Cerrar sesión
              </button>
              <Link to="/dashboard" className={styles.ctaButton}>
                Ir al panel
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
