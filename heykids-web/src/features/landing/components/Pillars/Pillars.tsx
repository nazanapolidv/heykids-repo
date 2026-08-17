import { pillars } from '../../data';
import styles from './Pillars.module.scss';

export function Pillars() {
  return (
    <section id="funciones" className={styles.section}>
      <div className={styles.container}>
        <div className={styles.heading}>
          <h2>
            Nuestros pilares de <span className={styles.highlight}>seguridad</span>
          </h2>
          <p>
            Diseñamos cada aspecto de la plataforma pensando en la tranquilidad de los padres y el bienestar
            digital de los niños.
          </p>
        </div>
        <div className={styles.grid}>
          {pillars.map(({ icon: Icon, title, text }) => (
            <div className={styles.card} key={title}>
              <div className={styles.iconWrap}>
                <Icon size={20} />
              </div>
              <h3>{title}</h3>
              <p>{text}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
