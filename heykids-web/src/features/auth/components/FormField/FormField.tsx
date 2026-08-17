import type { ReactNode, InputHTMLAttributes } from 'react';
import styles from './FormField.module.scss';

interface FormFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  icon: ReactNode;
  label: string;
  error?: string;
}

export function FormField({ icon, label, error, id, ...inputProps }: FormFieldProps) {
  return (
    <div className={styles.field}>
      <label htmlFor={id} className={styles.label}>
        {label}
      </label>
      <div className={styles.inputWrap}>
        <span className={styles.icon}>{icon}</span>
        <input id={id} className={styles.input} {...inputProps} />
      </div>
      {error && <p className={styles.error}>{error}</p>}
    </div>
  );
}
