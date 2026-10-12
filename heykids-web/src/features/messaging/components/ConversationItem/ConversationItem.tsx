import { Link } from 'react-router-dom';
import { ChevronRight } from 'lucide-react';
import { formatDateTime } from '../../../../shared/format/formatDateTime';
import type { AdultConversationSummary } from '../../types';
import styles from './ConversationItem.module.scss';

interface ConversationItemProps {
  conversation: AdultConversationSummary;
  // Hay actividad posterior a la última vez que el tutor abrió el chat.
  hasNewActivity?: boolean;
}

export function ConversationItem({ conversation, hasNewActivity = false }: ConversationItemProps) {
  const { conversation_id, child_alias, communication_enabled, last_message_at } = conversation;

  return (
    <Link
      to={`/dashboard/chat/${conversation_id}`}
      state={{ childAlias: child_alias }}
      className={styles.item}
    >
      <span className={styles.avatar} aria-hidden="true">
        {child_alias.slice(0, 1).toUpperCase()}
      </span>

      <span className={styles.text}>
        <span className={styles.alias}>@{child_alias}</span>
        <span className={styles.meta}>
          {last_message_at ? `Última actividad ${formatDateTime(last_message_at)}` : 'Todavía sin mensajes'}
        </span>
      </span>

      {hasNewActivity && <span className={styles.newBadge}>Nuevo</span>}
      {!communication_enabled && <span className={styles.badge}>Comunicación deshabilitada</span>}
      <ChevronRight size={18} className={styles.chevron} />
    </Link>
  );
}
