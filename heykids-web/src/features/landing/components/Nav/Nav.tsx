import { Link } from 'react-router-dom';
import { Wordmark } from '../../../../shared/components/Wordmark';
import styles from './Nav.module.scss';

export function Nav() {
  return (
    <header className={styles.nav}>
      <div className={styles.bar}>
        <Wordmark />
        <nav className={styles.links}>
          <a href="#funciones">Funciones</a>
          <a href="#plataformas">Plataformas</a>
          <a href="#precios">Precios</a>
        </nav>
        <div className={styles.actions}>
          <Link to="/login" className={styles.loginLink}>
            Ingresar
          </Link>
          <Link to="/register" className={styles.ctaButton}>
            Registrarse
          </Link>
        </div>
      </div>
    </header>
  );
}
