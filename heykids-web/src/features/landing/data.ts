import { ShieldCheck, LayoutDashboard, Lock, KeyRound } from 'lucide-react';

export const pillars = [
  {
    icon: ShieldCheck,
    title: 'Filtro de palabras e intenciones',
    text: 'Contamos con un filtro avanzado que detecta palabras inapropiadas y posibles interacciones de riesgo, alertándote en tiempo real para que puedas intervenir si es necesario.',
  },
  {
    icon: LayoutDashboard,
    title: 'Dashboard para padres',
    text: 'Tenés un dashboard intuitivo donde podés ver toda la actividad de tus hijos desde con quién se comunican hasta cuántas horas pasan en la plataforma, todo en un formato fácil de entender.',
  },
  {
    icon: Lock,
    title: 'Seguridad',
    text: 'Contamos con medidas de seguridad avanzadas para proteger a los niños en todo momento. Desde la encriptación de mensajes hasta la detección de comportamientos sospechosos, tu tranquilidad es nuestra prioridad.',
  },
  {
    icon: KeyRound,
    title: 'Privacidad de información',
    text: 'Nos comprometemos con la privacidad de los datos de los niños, asegurando que su información personal esté protegida en todo momento.',
  },
];

export const testimonials = [
  {
    name: 'Laura G.',
    role: 'Madre de Sofía (10 años)',
    text: 'Saber que las alertas se activan con la palabra clave me da una tranquilidad enorme. Sofía disfruta y yo duermo en paz.',
  },
  {
    name: 'Martín P.',
    role: 'Padre de Tomás (8 años)',
    text: 'El dashboard es súper claro. Puedo ver exactamente con quién chatea mi hijo y explicarle a cuidar por sobre del hombro.',
  },
  {
    name: 'Dra. Elena R.',
    role: 'Psicóloga infantil',
    text: 'Una herramienta excelente para la iniciación paulatina a la vida digital. El filtro de intenciones previene el ciberbullying desde la raíz.',
  },
];

export const faqs = [
  {
    q: '¿Cómo funciona el Risk Engine?',
    a: 'Cada mensaje pasa por nuestro Risk Engine: se normaliza, se analiza contra reglas y palabras clave, y se calcula un score que también considera la reincidencia. Según el resultado, la interacción se clasifica en verde, amarillo o rojo, y se dispara una alerta al panel parental cuando corresponde.',
  },
  {
    q: '¿Los mensajes de mi hijo están protegidos?',
    a: 'Sí: viajan cifrados en tránsito y en almacenamiento para protegerlos de accesos externos no autorizados. El acceso al contenido está reservado al tutor correspondiente, según el nivel de supervisión que configures — no es un cifrado extremo a extremo, porque el objetivo del sistema es justamente permitir la supervisión parental.',
  },
  {
    q: '¿Qué pasa si se detecta una palabra inapropiada?',
    a: 'Antes de enviarse, el Risk Engine puede mostrarle a tu hijo una advertencia educativa (por ejemplo, "¿Estás seguro de que querés enviar este mensaje?"), dándole la opción de editarlo o continuar. Vos recibís una notificación en el panel parental con el contexto, y podés bloquear el contacto o revisar el historial.',
  },
];

// «Quiénes somos». null = dato que todavía no nos pasaron; la sección lo
// muestra marcado «a completar» en vez de inventarlo.
export const aboutUs: {
  institution: string | null;
  team: { name: string | null; role: string | null }[];
} = {
  institution: 'la Tecnicatura en Análisis de Sistemas de la Escuela da Vinci',
  team: [
    { name: 'Nazareno Napoli', role: 'Frontend' },
    { name: 'Nicolás Auger', role: 'Backend' },
  ],
};

// Motivos del formulario de contacto (alineados con los links de Soporte del footer).
export const CONTACT_REASONS = ['Consulta general', 'Soporte técnico', 'Denuncia o problema de seguridad'];
