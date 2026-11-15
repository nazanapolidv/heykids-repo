import { aboutUs } from '../../data';
import styles from './AboutUs.module.scss';

// El texto del propósito sale del Manifiesto del proyecto (propósito y visión).
// Equipo e institución vienen de data.ts; si alguno falta se muestra marcado
// «a completar» en vez de inventarlo.

function Pending({ label }: { label: string }) {
  return <span className={styles.pending}>{label} (a completar)</span>;
}

export function AboutUs() {
  const { institution, team } = aboutUs;

  return (
    <section id="quienes-somos" className={styles.section}>
      <div className={styles.container}>
        <div className={styles.heading}>
          <h2>Quiénes somos</h2>
          <p>
            HeyKids! nace como proyecto de tesis de{' '}
            {institution ?? <Pending label="carrera y universidad" />}.
          </p>
        </div>

        <div className={styles.purpose}>
          <p>
            Las aplicaciones de mensajería que usan hoy los chicos no fueron pensadas para ellos: permiten hablar
            con desconocidos y no les dan a los adultos un control real. Por eso diseñamos un espacio cerrado, donde
            los chicos solo hablan con contactos que sus tutores aprobaron.
          </p>
          <p>
            Nuestra idea es que la seguridad no sea una función agregada, sino parte de cómo está construida la
            plataforma: los chicos se comunican en un entorno protegido y los tutores tienen visibilidad sobre lo
            que pasa.
          </p>
        </div>

        <ul className={styles.team}>
          {team.map((member, index) => (
            <li key={member.name ?? index} className={styles.member}>
              <div className={styles.avatar} aria-hidden="true">
                {member.name ? member.name.charAt(0) : '?'}
              </div>
              <p className={styles.name}>{member.name ?? <Pending label="Nombre" />}</p>
              <p className={styles.role}>{member.role ?? <Pending label="Rol en el proyecto" />}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
