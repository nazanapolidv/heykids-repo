import styles from './HeyKidsLogo.module.scss';

export function HeyKidsLogo({ size = 32 }: { size?: number }) {
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={styles.logo} aria-hidden>
      <circle cx="26" cy="32" r="20" fill="currentColor" opacity="0.55" />
      <circle cx="38" cy="32" r="20" fill="currentColor" />
      <path d="M28 34 Q38 44 48 34" stroke="white" strokeWidth="3" strokeLinecap="round" fill="none" />
    </svg>
  );
}
