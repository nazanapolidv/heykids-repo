import { formatDateTime } from '../../format/formatDateTime';
import styles from './MessageBubble.module.scss';

interface MessageBubbleProps {
  body: string;
  // Qué lado ocupa la burbuja: "mine" a la derecha (celeste), el otro a la izquierda.
  sentByMe: boolean;
  createdAt: string;
  // Quién lo escribió, cuando el lector no es parte de la conversación y no
  // alcanza con el lado (supervisión). El chat del propio tutor no lo usa.
  senderLabel?: string;
}

export function MessageBubble({ body, sentByMe, createdAt, senderLabel }: MessageBubbleProps) {
  const time = formatDateTime(createdAt);

  return (
    <div className={`${styles.row} ${sentByMe ? styles.mine : styles.theirs}`}>
      <div className={styles.bubble}>
        {senderLabel && <span className={styles.sender}>{senderLabel}</span>}
        <p className={styles.body}>{body}</p>
        <span className={styles.time}>{time}</span>
      </div>
    </div>
  );
}
