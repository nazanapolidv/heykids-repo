import { Wordmark } from '../../../../shared/components/Wordmark';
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
              <a href="#">Términos y Condiciones</a>
            </li>
            <li>
              <a href="#">Política de Privacidad</a>
            </li>
            <li>
              <a href="#">Guía de Seguridad para Padres</a>
            </li>
          </ul>
        </div>
        <div>
          <h4>Soporte</h4>
          <ul>
            <li>
              <a href="#">Centro de Ayuda</a>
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
