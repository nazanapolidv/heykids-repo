import { MultiPlatform } from '../MultiPlatform';
import styles from './PlatformSection.module.scss';

export function PlatformSection() {
  return (
    <section id="plataformas" className={styles.section}>
      <div className={styles.container}>
        <div className={styles.heading}>
          <h2>
            Acceso <span className={styles.highlight}>multiplataforma</span> para toda la familia
          </h2>
          <p>
            Nuestra plataforma es accesible desde cualquier dispositivo, ya sea smartphone, tablet o computadora.
            Los niños pueden disfrutar de su experiencia digital segura desde donde quieran, mientras que los
            padres pueden supervisar y gestionar la experiencia desde la comodidad de su hogar o en movimiento.
          </p>
        </div>
        <div className={styles.showcase}>
          <MultiPlatform />
        </div>
      </div>
    </section>
  );
}
