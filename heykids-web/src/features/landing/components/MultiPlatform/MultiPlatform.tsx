import { Smartphone, Monitor } from 'lucide-react';
import { HeyKidsLogo } from '../../../../shared/components/HeyKidsLogo';
import styles from './MultiPlatform.module.scss';

export function MultiPlatform() {
  return (
    <div className={styles.wrap}>
      <div className={styles.panel}>
        <div className={styles.grid}>
          <div className={styles.column}>
            <div className={styles.webFrame}>
              <div className={styles.webScreen}>
                <div className={styles.webChrome}>
                  <span className={styles.dotRed} />
                  <span className={styles.dotOrange} />
                  <span className={styles.dotTeal} />
                </div>
                <div className={styles.webBody}>
                  <div className={styles.webBrand}>
                    <HeyKidsLogo size={20} />
                    <span>Panel Parental</span>
                  </div>
                  <div className={styles.webStats}>
                    <div className={styles.stat}>
                      <div className={styles.statLabel}>Msjs</div>
                      <div className={styles.statValue}>124</div>
                    </div>
                    <div className={styles.stat}>
                      <div className={styles.statLabel}>Alertas</div>
                      <div className={`${styles.statValue} ${styles.statOrange}`}>2</div>
                    </div>
                    <div className={styles.stat}>
                      <div className={styles.statLabel}>Contactos</div>
                      <div className={`${styles.statValue} ${styles.statTeal}`}>7</div>
                    </div>
                  </div>
                  <div className={styles.webBars}>
                    <div className={styles.barCyan} />
                    <div className={styles.barMuted} />
                    <div className={styles.barMuted} />
                  </div>
                </div>
              </div>
            </div>
            <div className={styles.caption}>
              <Monitor size={16} /> App Web
            </div>
          </div>
          <div className={styles.column}>
            <div className={styles.phoneFrame}>
              <div className={styles.phoneScreen}>
                <div className={styles.phoneHeader}>
                  <HeyKidsLogo size={20} />
                </div>
                <div className={styles.phoneBody}>
                  <div className={styles.msgWhite} style={{ width: '80%' }} />
                  <div className={`${styles.msgCyan} ${styles.msgRight}`} style={{ width: '65%' }} />
                  <div className={styles.msgWhite} style={{ width: '75%' }} />
                  <div className={`${styles.msgOrange} ${styles.msgRight}`} style={{ width: '50%' }} />
                  <div className={styles.msgWhite} style={{ width: '65%' }} />
                </div>
              </div>
            </div>
            <div className={styles.caption}>
              <Smartphone size={16} /> Mobile
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
