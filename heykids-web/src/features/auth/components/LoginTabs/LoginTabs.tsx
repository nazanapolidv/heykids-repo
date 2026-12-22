import styles from './LoginTabs.module.scss';

export type LoginRole = 'tutor' | 'child';

interface LoginTabsProps {
  value: LoginRole;
  onChange: (role: LoginRole) => void;
}

const TABS: { role: LoginRole; label: string }[] = [
  { role: 'tutor', label: 'Soy tutor' },
  { role: 'child', label: 'Soy chico' },
];

// Elige con qué cuenta se entra: tutor (email + contraseña) o chico (alias + PIN).
export function LoginTabs({ value, onChange }: LoginTabsProps) {
  return (
    <div className={styles.tabs} role="tablist" aria-label="Tipo de cuenta">
      {TABS.map((tab) => (
        <button
          key={tab.role}
          type="button"
          role="tab"
          aria-selected={value === tab.role}
          className={`${styles.tab} ${value === tab.role ? styles.active : ''}`}
          onClick={() => onChange(tab.role)}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}
