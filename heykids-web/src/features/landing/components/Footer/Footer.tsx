import { Wordmark } from '../../../../shared/components/Wordmark';
import { Link } from 'react-router-dom';
import styles from './Footer.module.scss';

export function Footer() {
  return (
    <footer className={styles.footer}>
      <div className={styles.container}>
        <div>
          <Wordmark />
          <p className={styles.tagline}>
            La primera plataforma de mensajería diseñada desde cero con psicología infantil y seguridad avanzada.
          </p>
        </div>
        <div>
          <h4>Legal</h4>
          <ul>
            <li>
              <Link to="/terminos">Términos y Condiciones</Link>
            </li>
            <li>
              <Link to="/privacidad">Política de Privacidad</Link>
            </li>
            <li>
              <Link to="/seguridad">Guía de Seguridad para Padres</Link>
            </li>
          </ul>
        </div>
        <div>
          <h4>Soporte</h4>
          <ul>
            <li>
              <a href="#preguntas">Centro de Ayuda</a>
            </li>
            <li>
              <a href="#contacto">Contacto Técnico</a>
            </li>
            <li>
              <a href="#contacto">Denuncias / Consultas</a>
            </li>
          </ul>
        </div>
      </div>
      <div className={styles.bottom}>© 2026 HeyKids!</div>
    </footer>
  );
}
