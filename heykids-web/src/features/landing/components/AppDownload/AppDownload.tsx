import { Download, Smartphone } from 'lucide-react';
import { ANDROID_APK_URL } from '../../config';
import styles from './AppDownload.module.scss';

interface AppDownloadProps {
  // Por defecto sale de VITE_ANDROID_APK_URL; se recibe por prop para poder probarlo.
  apkUrl?: string | null;
}

// Descarga directa del APK de Android. Sin link configurado no se ofrece una
// descarga rota: se muestra «Próximamente».
export function AppDownload({ apkUrl = ANDROID_APK_URL }: AppDownloadProps) {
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
              <a className={styles.button} href={apkUrl} download>
                <Download size={18} aria-hidden="true" /> Descargar APK
              </a>
              <p className={styles.note}>
                Como se instala por fuera de Google Play, Android te va a pedir permiso para instalar apps de
                este origen.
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
