from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class MessageView:
    id: UUID
    conversation_id: UUID
    sequence: int
    body: str
    sent_by_me: bool
    client_message_id: UUID | None
    created_at: datetime


@dataclass(frozen=True)
class ConversationView:
    id: UUID
    counterpart_alias: str
    communication_enabled: bool
    created_at: datetime
    last_message_at: datetime | None
