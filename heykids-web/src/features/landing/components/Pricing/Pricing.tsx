import { useCallback, useState } from 'react';
import { Check } from 'lucide-react';
import { PremiumModal } from './PremiumModal';
import styles from './Pricing.module.scss';

const FREE_FEATURES = ['Comunicación de texto supervisada', 'Risk Engine con alertas en tiempo real', 'Dashboard parental estándar'];
const PREMIUM_FEATURES = [
  'Mensajes de audio con transcripción',
  'Envío de imágenes con moderación automática',
  'Herramientas de supervisión avanzada',
];

export function Pricing() {
  const [isPremiumOpen, setIsPremiumOpen] = useState(false);
  const closePremium = useCallback(() => setIsPremiumOpen(false), []);

  return (
    <section id="precios" className={styles.section}>
      <div className={styles.container}>
        <div className={styles.heading}>
          <h2>Elegí el plan ideal para tu familia</h2>
          <p>La comunicación básica es gratis. Premium suma audio, imágenes y control avanzado.</p>
        </div>
        <div className={styles.grid}>
          <div className={styles.card}>
            <h3>Free</h3>
            <div className={styles.price}>
              <span className={styles.amount}>$0</span>
              <span className={styles.period}>/mes</span>
            </div>
            <p className={styles.description}>Comunicación segura sin costo, pensada para empezar sin fricción.</p>
            <ul className={styles.features}>
              {FREE_FEATURES.map((f) => (
                <li key={f}>
                  <Check size={16} /> {f}
                </li>
              ))}
            </ul>
            <button className={styles.freeButton}>Comenzar gratis</button>
          </div>
          <div className={`${styles.card} ${styles.premiumCard}`}>
            <div className={styles.badge}>MÁS ELEGIDO</div>
            <h3>Premium</h3>
            <div className={styles.price}>
              <span className={`${styles.amount} ${styles.amountPremium}`}>US$4</span>
              <span className={styles.period}>/mes</span>
            </div>
            <p className={styles.description}>Desbloquea audio, imágenes y herramientas de supervisión avanzada.</p>
            <ul className={styles.features}>
              {PREMIUM_FEATURES.map((f) => (
                <li key={f}>
                  <Check size={16} /> {f}
                </li>
              ))}
            </ul>
            <button type="button" className={styles.premiumButton} onClick={() => setIsPremiumOpen(true)}>
              Obtener Premium
            </button>
          </div>
        </div>
        <p className={styles.paymentNote}>
          Pagá como quieras: tarjeta, saldo en cuenta o QR con Mercado Pago o MODO — sin depender de tarjetas
          internacionales.
        </p>
      </div>
      {isPremiumOpen && <PremiumModal onClose={closePremium} />}
    </section>
  );
}
