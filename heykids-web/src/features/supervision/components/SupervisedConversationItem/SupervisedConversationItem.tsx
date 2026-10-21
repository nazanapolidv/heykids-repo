import { Link } from 'react-router-dom';
import { ChevronRight } from 'lucide-react';
import { formatDateTime } from '../../../../shared/format/formatDateTime';
import { conversationTypeLabel } from '../../conversationTypeLabel';
import type { SupervisedConversation } from '../../types';
import styles from './SupervisedConversationItem.module.scss';

interface SupervisedConversationItemProps {
  childId: string;
  conversation: SupervisedConversation;
}

// Una fila por conversación del hijo. Como en la bandeja de chats, no trae el
// texto del último mensaje: solo con quién habla y cuándo fue la última vez.
export function SupervisedConversationItem({ childId, conversation }: SupervisedConversationItemProps) {
  const { id, conversation_type, counterpart_alias, last_message_at } = conversation;

  return (
    <Link to={`/dashboard/supervision/${childId}/${id}`} className={styles.item}>
      <span className={styles.avatar} aria-hidden="true">
        {counterpart_alias.slice(0, 1).toUpperCase()}
      </span>

      <span className={styles.text}>
        <span className={styles.alias}>@{counterpart_alias}</span>
        <span className={styles.meta}>
          {conversationTypeLabel(conversation_type)} ·{' '}
          {last_message_at ? `Última actividad ${formatDateTime(last_message_at)}` : 'Todavía sin mensajes'}
        </span>
      </span>

      <ChevronRight size={18} className={styles.chevron} />
    </Link>
  );
}
