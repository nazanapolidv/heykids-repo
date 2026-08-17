import { useState, type ChangeEventHandler } from 'react';
import { Lock, Eye, EyeOff } from 'lucide-react';
import fieldStyles from '../FormField/FormField.module.scss';
import styles from './PasswordField.module.scss';

interface PasswordFieldProps {
  id: string;
  label?: string;
  placeholder?: string;
  hint?: string;
  value: string;
  onChange: ChangeEventHandler<HTMLInputElement>;
  error?: string;
  autoComplete?: string;
  required?: boolean;
  minLength?: number;
}

export function PasswordField({
  id,
  label = 'Contraseña',
  placeholder = 'Mínimo 8 caracteres',
  hint,
  value,
  onChange,
  error,
  autoComplete,
  required,
  minLength,
}: PasswordFieldProps) {
  const [showPassword, setShowPassword] = useState(false);

  return (
    <div className={fieldStyles.field}>
      <label htmlFor={id} className={fieldStyles.label}>
        {label}
      </label>
      <div className={fieldStyles.inputWrap}>
        <span className={fieldStyles.icon}>
          <Lock size={16} />
        </span>
        <input
          id={id}
          type={showPassword ? 'text' : 'password'}
          placeholder={placeholder}
          className={`${fieldStyles.input} ${styles.input}`}
          value={value}
          onChange={onChange}
          autoComplete={autoComplete}
          required={required}
          minLength={minLength}
        />
        <button
          type="button"
          className={styles.toggle}
          onClick={() => setShowPassword((s) => !s)}
          aria-label={showPassword ? 'Ocultar contraseña' : 'Mostrar contraseña'}
        >
          {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
        </button>
      </div>
      {hint && !error && <p className={styles.hint}>{hint}</p>}
      {error && <p className={fieldStyles.error}>{error}</p>}
    </div>
  );
}
