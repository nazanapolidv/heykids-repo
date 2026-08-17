import { UserRound } from 'lucide-react';
import { testimonials } from '../../data';
import styles from './Testimonials.module.scss';

export function Testimonials() {
  return (
    <section className={styles.section}>
      <div className={styles.container}>
        <div className={styles.heading}>
          <h2>Así imaginamos la experiencia en familia</h2>
          <p>
            HeyKids! está en etapa de desarrollo (MVP académico). Estos son ejemplos ilustrativos de{' '}
            <span className={styles.highlight}>cómo esperamos que se sienta usarlo</span>, no testimonios reales.
          </p>
        </div>
        <div className={styles.grid}>
          {testimonials.map((t) => (
            <div className={styles.card} key={t.name}>
              <div className={styles.author}>
                <div className={styles.avatar}>
                  <UserRound size={20} />
                </div>
                <div>
                  <div className={styles.name}>{t.name}</div>
                  <div className={styles.role}>{t.role}</div>
                </div>
              </div>
              <p className={styles.quote}>&ldquo;{t.text}&rdquo;</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
