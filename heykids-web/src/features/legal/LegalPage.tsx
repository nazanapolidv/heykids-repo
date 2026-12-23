import { useEffect, type ReactNode } from 'react';
import { Link, NavLink } from 'react-router-dom';
import {
  ArrowLeft,
  Clock,
  Database,
  FileText,
  FlaskConical,
  KeyRound,
  Mail,
  MessageCircleWarning,
  ShieldCheck,
  Target,
  UserCheck,
  UserPlus,
  Users,
  type LucideIcon,
} from 'lucide-react';
import { HeyKidsLogo } from '../../shared/components/HeyKidsLogo';
import styles from './LegalPage.module.scss';

const email = 'nazareno.napoli@davinci.edu.ar';
const mail = <a href={`mailto:${email}`}>{email}</a>;

export type LegalKind = 'terms' | 'privacy' | 'safety';

interface Section {
  icon: LucideIcon;
  title: string;
  body: ReactNode;
}

interface LegalDoc {
  title: string;
  lead: string;
  showVersion: boolean;
  numbered: boolean;
  sections: Section[];
}

// Los textos son los de la versión de demostración académica (22/12/2026).
// Si cambian, se actualizan acá: el diseño se arma solo a partir de esta lista.
const DOCS: Record<LegalKind, LegalDoc> = {
  terms: {
    title: 'Términos y Condiciones',
    lead: 'Las reglas de uso de HeyKids! durante su etapa de prototipo académico.',
    showVersion: true,
    numbered: false,
    sections: [
      {
        icon: FileText,
        title: 'Uso de la plataforma',
        body: 'HeyKids! es un prototipo de mensajería infantil presentado como proyecto de tesis. Los adultos crean las cuentas de los chicos y administran sus vínculos. La versión Web del área infantil permite mostrar funciones previstas principalmente para la aplicación Android.',
      },
      {
        icon: UserCheck,
        title: 'Cuentas y responsabilidades',
        body: 'El tutor debe contar con autorización para crear y administrar la cuenta de un menor. Cada persona debe proteger sus credenciales y utilizar el servicio sin suplantar a otras ni compartir contenido que perjudique a terceros.',
      },
      {
        icon: Users,
        title: 'Supervisión y contactos',
        body: 'La mensajería entre chicos requiere relaciones aprobadas por sus tutores. Las personas adultas autorizadas pueden comunicarse con los menores para los que tengan autorización; esa autorización no les concede acceso de supervisión. Las funciones disponibles pueden variar durante esta etapa de demostración.',
      },
      {
        icon: Clock,
        title: 'Disponibilidad y consultas',
        body: (
          <>
            El prototipo puede cambiar o interrumpirse durante su evaluación académica. Para consultar sobre estas
            condiciones, escribí a {mail}.
          </>
        ),
      },
    ],
  },
  privacy: {
    title: 'Política de Privacidad',
    lead: 'Qué datos usa HeyKids!, para qué y quién puede acceder a ellos.',
    showVersion: true,
    numbered: false,
    sections: [
      {
        icon: Database,
        title: 'Datos utilizados',
        body: 'La plataforma utiliza correo electrónico y alias de adultos, alias y fecha de nacimiento de chicos, vínculos familiares, solicitudes de contacto, mensajes y registros necesarios para la seguridad y el funcionamiento del prototipo. Las contraseñas y los PIN son credenciales de acceso; no los envíes por correo.',
      },
      {
        icon: Target,
        title: 'Finalidad y acceso',
        body: 'Estos datos se usan para autenticar cuentas, administrar familias y contactos, permitir la mensajería, mostrar alertas y atender incidencias. El acceso depende del rol y de las autorizaciones vigentes. Los tutores pueden tener funciones de supervisión según la configuración activa del servicio; las personas adultas autorizadas no obtienen esa facultad por el solo hecho de poder comunicarse.',
      },
      {
        icon: KeyRound,
        title: 'Conservación y derechos',
        body: (
          <>
            El proyecto está en etapa de evaluación. Para consultar qué datos se conservan, solicitar acceso, corrección
            o eliminación, o comunicar una inquietud sobre privacidad, escribí a {mail}. Un tutor debe gestionar las
            consultas relativas a la cuenta de un menor.
          </>
        ),
      },
      {
        icon: FlaskConical,
        title: 'Uso de prueba',
        body: 'Para la defensa se usan cuentas ficticias. Evitá ingresar datos personales reales de menores durante la demostración.',
      },
    ],
  },
  safety: {
    title: 'Guía de seguridad para familias',
    lead: 'Cuatro pasos para acompañar a tus hijos en HeyKids!.',
    showVersion: false,
    numbered: true,
    sections: [
      {
        icon: UserPlus,
        title: 'Creá su cuenta',
        body: 'Creá la cuenta de cada hijo desde el panel del tutor y compartí su alias y PIN únicamente con él.',
      },
      {
        icon: Users,
        title: 'Revisá sus contactos',
        body: 'Revisá las solicitudes de contacto antes de aprobarlas y conversá con tu hijo sobre con quién se comunica.',
      },
      {
        icon: MessageCircleWarning,
        title: 'Actuá ante una situación incómoda',
        body: <>Si aparece una situación incómoda, usá las funciones de bloqueo y contactá al equipo en {mail}.</>,
      },
      {
        icon: ShieldCheck,
        title: 'Usá la app de Android',
        body: 'La aplicación Android es la experiencia principal prevista para los chicos; el acceso Web infantil se ofrece para mostrar el prototipo.',
      },
    ],
  },
};

const TABS: { to: string; label: string }[] = [
  { to: '/terminos', label: 'Términos' },
  { to: '/privacidad', label: 'Privacidad' },
  { to: '/seguridad', label: 'Guía de seguridad para familias' },
];

export function LegalPage({ kind }: { kind: LegalKind }) {
  const doc = DOCS[kind];

  // Al pasar de un documento a otro desde las pestañas, empezar desde arriba.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [kind]);

  return (
    <div className={styles.page}>
      <header className={styles.topbar}>
        <div className={styles.topbarInner}>
          <Link to="/" className={styles.brand} aria-label="HeyKids!, ir al inicio">
            <HeyKidsLogo size={34} />
            <span>
              HeyKids<span className={styles.bang}>!</span>
            </span>
          </Link>
          <Link to="/" className={styles.back}>
            <ArrowLeft size={16} /> Volver al inicio
          </Link>
        </div>
      </header>

      <section className={styles.hero}>
        <div className={styles.heroInner}>
          <h1>{doc.title}</h1>
          <p className={styles.lead}>{doc.lead}</p>
          {doc.showVersion && (
            <p className={styles.version}>Versión de demostración académica · 22 de diciembre de 2026</p>
          )}
        </div>
      </section>

      <main className={styles.main}>
        <nav aria-label="Información del sitio" className={styles.tabs}>
          {TABS.map((tab) => (
            <NavLink key={tab.to} to={tab.to} className={({ isActive }) => (isActive ? styles.tabActive : styles.tab)}>
              {tab.label}
            </NavLink>
          ))}
        </nav>

        <article className={styles.card}>
          {doc.sections.map((section, index) => (
            <section key={section.title} className={styles.section}>
              <div className={styles.icon} aria-hidden>
                {doc.numbered ? <span className={styles.step}>{index + 1}</span> : <section.icon size={22} />}
              </div>
              <div>
                <h2>{section.title}</h2>
                <p>{section.body}</p>
              </div>
            </section>
          ))}
        </article>

        <aside className={styles.contact}>
          <div className={styles.contactIcon} aria-hidden>
            <Mail size={22} />
          </div>
          <div className={styles.contactText}>
            <h2>¿Tenés dudas?</h2>
            <p>Escribinos a {email}.</p>
          </div>
          <a href={`mailto:${email}`} className={styles.contactButton}>
            Escribir un mail
          </a>
        </aside>
      </main>

      <footer className={styles.footer}>© 2026 HeyKids!</footer>
    </div>
  );
}
