import styles from './MessageBubble.module.scss';

interface MessageBubbleProps {
  body: string;
  sentByMe: boolean;
  createdAt: string;
}

export function MessageBubble({ body, sentByMe, createdAt }: MessageBubbleProps) {
  const time = new Date(createdAt).toLocaleString('es-AR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });

  return (
    <div className={`${styles.row} ${sentByMe ? styles.mine : styles.theirs}`}>
      <div className={styles.bubble}>
        <p className={styles.body}>{body}</p>
        <span className={styles.time}>{time}</span>
      </div>
    </div>
  );
}
