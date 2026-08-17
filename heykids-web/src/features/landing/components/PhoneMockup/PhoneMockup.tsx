import { ShieldCheck } from 'lucide-react';
import styles from './PhoneMockup.module.scss';

export function PhoneMockup() {
  return (
    <div className={styles.wrap}>
      <div className={styles.frame}>
        <div className={styles.screen}>
          <div className={styles.statusBar}>
            <span>9:41</span>
            <span>••• 🔋</span>
          </div>
          <div className={styles.chatHeader}>
            <span>Mamá 💛</span>
          </div>
          <div className={styles.chatBody}>
            <div className={styles.bubbleIn}>¡Hola! ¿Cómo te fue en la escuela?</div>
            <div className={styles.bubbleOut}>¡Súper! Saqué un 10 en mate 🥳</div>
            <div className={styles.bubbleIn}>¡Qué orgullo! Te busco 4pm ❤️</div>
            <div className={styles.bubbleOut}>🐶 🐱 ⭐</div>
          </div>
          <div className={styles.inputBar}>
            <div className={styles.inputField}>Escribí un mensaje…</div>
            <div className={styles.sendButton}>➤</div>
          </div>
        </div>
      </div>
      <div className={styles.badgeShield}>
        <ShieldCheck size={16} /> 100% supervisado
      </div>
      <div className={styles.badgeAd}>✨ Sin publicidad</div>
    </div>
  );
}
