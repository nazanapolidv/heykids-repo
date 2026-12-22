import { Link } from 'react-router-dom';
import styles from './LegalPage.module.scss';

const email = 'nazareno.napoli@davinci.edu.ar';

type Kind = 'terms' | 'privacy' | 'safety';

export function LegalPage({ kind }: { kind: Kind }) {
  return (
    <main className={styles.page}>
      <Link to="/">← Volver a HeyKids!</Link>
      {kind === 'terms' && (
        <article>
          <h1>Términos y Condiciones</h1>
          <p>Versión de demostración académica · 22 de diciembre de 2026</p>
          <h2>Uso de la plataforma</h2>
          <p>HeyKids! es un prototipo de mensajería infantil presentado como proyecto de tesis. Los adultos crean las cuentas de los chicos y administran sus vínculos. La versión Web del área infantil permite mostrar funciones previstas principalmente para la aplicación Android.</p>
          <h2>Cuentas y responsabilidades</h2>
          <p>El tutor debe contar con autorización para crear y administrar la cuenta de un menor. Cada persona debe proteger sus credenciales y utilizar el servicio sin suplantar a otras ni compartir contenido que perjudique a terceros.</p>
          <h2>Supervisión y contactos</h2>
          <p>La mensajería entre chicos requiere relaciones aprobadas por sus tutores. Las personas adultas autorizadas pueden comunicarse con los menores para los que tengan autorización; esa autorización no les concede acceso de supervisión. Las funciones disponibles pueden variar durante esta etapa de demostración.</p>
          <h2>Disponibilidad y consultas</h2>
          <p>El prototipo puede cambiar o interrumpirse durante su evaluación académica. Para consultar sobre estas condiciones, escribí a <a href={`mailto:${email}`}>{email}</a>.</p>
        </article>
      )}
      {kind === 'privacy' && (
        <article>
          <h1>Política de Privacidad</h1>
          <p>Versión de demostración académica · 22 de diciembre de 2026</p>
          <h2>Datos utilizados</h2>
          <p>La plataforma utiliza correo electrónico y alias de adultos, alias y fecha de nacimiento de chicos, vínculos familiares, solicitudes de contacto, mensajes y registros necesarios para la seguridad y el funcionamiento del prototipo. Las contraseñas y los PIN son credenciales de acceso; no los envíes por correo.</p>
          <h2>Finalidad y acceso</h2>
          <p>Estos datos se usan para autenticar cuentas, administrar familias y contactos, permitir la mensajería, mostrar alertas y atender incidencias. El acceso depende del rol y de las autorizaciones vigentes. Los tutores pueden tener funciones de supervisión según la configuración activa del servicio; las personas adultas autorizadas no obtienen esa facultad por el solo hecho de poder comunicarse.</p>
          <h2>Conservación y derechos</h2>
          <p>El proyecto está en etapa de evaluación. Para consultar qué datos se conservan, solicitar acceso, corrección o eliminación, o comunicar una inquietud sobre privacidad, escribí a <a href={`mailto:${email}`}>{email}</a>. Un tutor debe gestionar las consultas relativas a la cuenta de un menor.</p>
          <h2>Uso de prueba</h2>
          <p>Para la defensa se usan cuentas ficticias. Evitá ingresar datos personales reales de menores durante la demostración.</p>
        </article>
      )}
      {kind === 'safety' && (
        <article>
          <h1>Guía de seguridad para familias</h1>
          <p>Creá la cuenta de cada hijo desde el panel del tutor y compartí su alias y PIN únicamente con él. Revisá las solicitudes de contacto antes de aprobarlas y conversá con tu hijo sobre con quién se comunica.</p>
          <p>Si aparece una situación incómoda, usá las funciones de bloqueo y contactá al equipo en <a href={`mailto:${email}`}>{email}</a>. La aplicación Android es la experiencia principal prevista para los chicos; el acceso Web infantil se ofrece para mostrar el prototipo.</p>
        </article>
      )}
      <nav aria-label="Información del sitio" className={styles.links}>
        <Link to="/terminos">Términos y Condiciones</Link>
        <Link to="/privacidad">Política de Privacidad</Link>
        <Link to="/seguridad">Seguridad para familias</Link>
      </nav>
    </main>
  );
}
