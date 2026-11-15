import { Info, Send } from 'lucide-react';
import { CONTACT_REASONS } from '../../data';
import styles from './Contact.module.scss';

// Formulario de contacto. Todavía NO existe un endpoint en el backend para
// recibir estos mensajes (pedido a Nico): mientras tanto el formulario se
// muestra deshabilitado y lo dice, en vez de simular un envío que no llega.

export function Contact() {
  return (
    <section id="contacto" className={styles.section}>
      <div className={styles.container}>
        <div className={styles.heading}>
          <h2>Contacto</h2>
          <p>¿Tenés una consulta, encontraste un problema o querés hacer una denuncia? Escribinos.</p>
        </div>

        <form className={styles.form} onSubmit={(event) => event.preventDefault()} aria-describedby="contacto-aviso">
          <div id="contacto-aviso" className={styles.notice} role="note">
            <Info size={18} aria-hidden="true" />
            <p>El formulario todavía no está habilitado: muy pronto vas a poder enviarnos tu mensaje desde acá.</p>
          </div>

          <fieldset className={styles.fields} disabled>
            <div className={styles.row}>
              <label className={styles.field}>
                <span>Nombre</span>
                <input name="name" type="text" autoComplete="name" required maxLength={100} />
              </label>
              <label className={styles.field}>
                <span>Email</span>
                <input name="email" type="email" autoComplete="email" required maxLength={254} />
              </label>
            </div>
            <label className={styles.field}>
              <span>Motivo</span>
              <select name="reason" defaultValue={CONTACT_REASONS[0]}>
                {CONTACT_REASONS.map((reason) => (
                  <option key={reason}>{reason}</option>
                ))}
              </select>
            </label>
            <label className={styles.field}>
              <span>Mensaje</span>
              <textarea name="message" rows={5} required maxLength={2000} />
            </label>
            <button type="submit" className={styles.submit}>
              <Send size={16} aria-hidden="true" /> Enviar mensaje
            </button>
          </fieldset>
        </form>
      </div>
    </section>
  );
}
