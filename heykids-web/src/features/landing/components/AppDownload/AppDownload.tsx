import { Download, Smartphone } from 'lucide-react';
import { useId, useState, type FormEvent } from 'react';
import { checkApkPassword, type ApkPasswordCheck } from '../../apkDownload';
import { ANDROID_APK_URL } from '../../config';
import styles from './AppDownload.module.scss';

interface AppDownloadProps {
  // Por defecto sale de VITE_ANDROID_APK_URL; se recibe por prop para poder probarlo.
  apkUrl?: string | null;
  // Arranca la descarga real; por prop para poder probarlo sin navegar.
  startDownload?: (url: string) => void;
}

const CHECK_ERRORS: Record<Exclude<ApkPasswordCheck, 'ok'>, string> = {
  'wrong-password': 'La contraseña no es correcta.',
  'too-many-attempts': 'Probaste muchas veces seguidas. Esperá un minuto y volvé a intentar.',
  unavailable: 'No pudimos iniciar la descarga. Probá de nuevo en un rato.',
};

function navigateTo(url: string) {
  window.location.assign(url);
}

// Descarga del APK de Android, protegida con una contraseña de descarga que
// controla el servidor (ver `apkDownload.ts`). El botón se ve igual que siempre;
// al tocarlo pide la contraseña. Sin link configurado no se ofrece una descarga
// rota: se muestra «Próximamente».
export function AppDownload({ apkUrl = ANDROID_APK_URL, startDownload = navigateTo }: AppDownloadProps) {
  const formId = useId();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState('');
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [started, setStarted] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!apkUrl || !password || checking) return;
    setChecking(true);
    setError(null);
    const result = await checkApkPassword(apkUrl, password);
    setChecking(false);
    if (result === 'ok') {
      setPassword('');
      setOpen(false);
      setStarted(true);
      startDownload(apkUrl);
      return;
    }
    setError(CHECK_ERRORS[result]);
  }

  function toggleForm() {
    setOpen((value) => !value);
    setError(null);
    setStarted(false);
  }

  return (
    <section id="descargar" className={styles.section}>
      <div className={styles.card}>
        <div className={styles.icon} aria-hidden="true">
          <Smartphone size={32} />
        </div>
        <div className={styles.body}>
          <h2>Descargá HeyKids! para Android</h2>
          <p>
            Los chicos chatean desde el teléfono con sus amigos y sus tutores. Los tutores también pueden entrar
            desde la app para leer las conversaciones y ver las alertas.
          </p>
          {apkUrl ? (
            <>
              <button
                type="button"
                className={styles.button}
                aria-expanded={open}
                aria-controls={formId}
                onClick={toggleForm}
              >
                <Download size={18} aria-hidden="true" /> Descargar APK
              </button>
              {open && (
                <form id={formId} className={styles.form} onSubmit={handleSubmit} noValidate>
                  <label className={styles.label} htmlFor={`${formId}-password`}>
                    Contraseña de descarga
                  </label>
                  <div className={styles.row}>
                    <input
                      id={`${formId}-password`}
                      className={styles.input}
                      type="password"
                      autoComplete="off"
                      autoFocus
                      value={password}
                      onChange={(event) => {
                        setPassword(event.target.value);
                        setError(null);
                      }}
                      aria-invalid={error ? true : undefined}
                      aria-describedby={error ? `${formId}-error` : undefined}
                    />
                    <button type="submit" className={styles.submit} disabled={!password || checking}>
                      {checking ? 'Verificando…' : 'Descargar'}
                    </button>
                  </div>
                  {error && (
                    <p id={`${formId}-error`} className={styles.error} role="alert">
                      {error}
                    </p>
                  )}
                </form>
              )}
              {started && (
                <p className={styles.success} role="status">
                  ¡Listo! La descarga empieza en un momento.
                </p>
              )}
              <p className={styles.note}>
                La descarga pide una contraseña. Como se instala por fuera de Google Play, Android también te va a
                pedir permiso para instalar apps de este origen.
              </p>
            </>
          ) : (
            <>
              <button type="button" className={styles.button} disabled>
                Próximamente
              </button>
              <p className={styles.note}>Estamos preparando la primera versión para descargar.</p>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
