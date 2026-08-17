import { HeyKidsLogo } from '../HeyKidsLogo';
import styles from './Wordmark.module.scss';

export function Wordmark() {
  return (
    <div className={styles.wordmark}>
      <HeyKidsLogo size={36} />
      <span className={styles.text}>
        HeyKids<span className={styles.bang}>!</span>
      </span>
    </div>
  );
}
