import { PhoneMockup } from '../PhoneMockup';
import styles from './Hero.module.scss';

export function Hero() {
  return (
    <section className={styles.hero}>
      <div className={styles.grid}>
        <div>
          <h1 className={styles.title}>
            Mensajería <span className={styles.highlight}>segura</span> para ellos, tranquilidad para vos.
          </h1>
          <p className={styles.subtitle}>
            La plataforma diseñada para que los más chicos se conecten, aprendan y jueguen en un entorno digital
            100% supervisado por vos.
          </p>
          <div className={styles.actions}>
            <a href="#contacto" className={styles.primaryButton}>
              Demo gratis
            </a>
            <a href="#funciones" className={styles.secondaryButton}>
              Ver funciones
            </a>
          </div>
        </div>
        <div className={styles.mockup}>
          <PhoneMockup />
        </div>
      </div>
    </section>
  );
}
