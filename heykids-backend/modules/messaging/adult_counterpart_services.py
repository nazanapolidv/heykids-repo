"""Listado CHILD-only de contrapartes adultas para Messaging.

Una conversación histórica pertenece al menor incluso tras una revocación.
Este listado es informativo y no sustituye el gate de autorización del SEND.
"""

from dataclasses import dataclass
from uuid import UUID

from django.core import signing
from django.db.models import Max

from modules.accounts.models import User, UserType
from modules.common.locking import authorization_transaction
from modules.contacts.adult_models import (
    AdultContactRelationship,
    AdultContactRelationshipStatus,
)
from modules.families.models import GuardianRelationship, RelationshipStatus
from modules.messaging.authorization import current_communication_authorization
from modules.messaging.exceptions import (
    ConversationScopeError,
    InvalidCursorError,
)
from modules.messaging.models import Conversation, ConversationType
from modules.messaging.pagination import ConversationPage


ADULT_COUNTERPART_PAGE_SIZE = 50
_CURSOR_VERSION = 1
_CURSOR_SALT = "heykids.messaging.adult-counterpart-list.v1"


@dataclass(frozen=True)
class AdultCounterpartView:
    adult_id: UUID
    alias: str
    conversation_id: UUID | None
    communication_enabled: bool
    last_message_at: object | None


def _encode_cursor(*, child_id, last_adult_id):
    return signing.dumps(
        {
            "v": _CURSOR_VERSION,
            "child_id": str(child_id),
            "last_adult_id": str(last_adult_id),
        },
        salt=_CURSOR_SALT,
        serializer=signing.JSONSerializer,
        compress=False,
    )


def _decode_cursor(cursor, *, child_id):
    if not isinstance(cursor, str) or not cursor:
        raise InvalidCursorError("Cursor inválido.")
    try:
        data = signing.loads(
            cursor,
            salt=_CURSOR_SALT,
            serializer=signing.JSONSerializer,
        )
        if not isinstance(data, dict) or set(data) != {
            "v", "child_id", "last_adult_id",
        }:
            raise ValueError
        if type(data["v"]) is not int or data["v"] != _CURSOR_VERSION:
            raise ValueError
        if data["child_id"] != str(child_id):
            raise ValueError
        last_adult_id = UUID(data["last_adult_id"])
        if str(last_adult_id) != data["last_adult_id"]:
            raise ValueError
    except (
        signing.BadSignature, TypeError, ValueError, AttributeError, KeyError,
    ) as exc:
        raise InvalidCursorError("Cursor inválido.") from exc
    return last_adult_id


def get_adult_counterpart_page(*, child, cursor=None):
    """Contrapartes actuales + históricas con conversación; sin efectos de escritura.

    Orden estable por UUID adulto; keyset no equivale a snapshot. El permiso
    mostrado se verifica de nuevo para cada operación posterior de Messaging.
    """
    if not isinstance(child, User) or child.pk is None:
        raise ConversationScopeError("El actor no posee acceso a Messaging.")

    position = _decode_cursor(cursor, child_id=child.pk) if cursor else None

    with authorization_transaction():
        current_child = User.objects.filter(
            pk=child.pk,
            user_type=UserType.CHILD,
            is_active=True,
        ).first()
        if current_child is None:
            raise ConversationScopeError("El actor no posee acceso a Messaging.")

        # Las relaciones revocadas/suspendidas sin conversación histórica NO
        # constituyen por sí mismas información descubrible por el menor.
        candidate_ids = set(GuardianRelationship.objects.filter(
            child_id=current_child.pk,
            status=RelationshipStatus.ACTIVE,
        ).values_list("guardian_id", flat=True))
        candidate_ids.update(AdultContactRelationship.objects.filter(
            child_id=current_child.pk,
            status=AdultContactRelationshipStatus.ACTIVE,
        ).values_list("adult_id", flat=True))
        historical_adult_ids = set(Conversation.objects.filter(
            child_id=current_child.pk,
            conversation_type=ConversationType.CHILD_ADULT,
        ).values_list("adult_id", flat=True))
        candidate_ids.update(historical_adult_ids)

        # La consulta por ID evita enumerar adultos no vinculados. No se usa
        # una consulta por alias/email ni se publica la existencia de ajenos.
        adults = User.objects.filter(
            pk__in=candidate_ids,
            user_type=UserType.ADULT,
        ).order_by("pk")
        if position is not None:
            adults = adults.filter(pk__gt=position)

        # Todo candidato tiene un vínculo vigente de tutela/contacto o una
        # Conversation propia; se muestra disabled si el permiso efectivo cayó.
        selected = []
        for adult in adults.iterator(chunk_size=100):
            authorization = current_communication_authorization(
                child_id=current_child.pk,
                counterpart_id=adult.pk,
            )
            enabled = (
                authorization is not None
                and authorization.authorization_type in {
                    "GUARDIAN_RELATIONSHIP", "ADULT_CONTACT_RELATIONSHIP",
                }
                and authorization.child_id == current_child.pk
                and authorization.counterpart_id == adult.pk
            )
            # Sin autorización efectiva NI conversación propia, una relación
            # ACTIVE obsoleta no habilita descubrir identidad o alias adulto.
            if not enabled and adult.pk not in historical_adult_ids:
                continue
            selected.append((adult, enabled))
            if len(selected) > ADULT_COUNTERPART_PAGE_SIZE:
                break

        has_more = len(selected) > ADULT_COUNTERPART_PAGE_SIZE
        selected = selected[:ADULT_COUNTERPART_PAGE_SIZE]
        selected_ids = [adult.pk for adult, _ in selected]
        conversations = {
            item["adult_id"]: item
            for item in Conversation.objects.filter(
                child_id=current_child.pk,
                adult_id__in=selected_ids,
                conversation_type=ConversationType.CHILD_ADULT,
            ).annotate(
                last_message_at=Max("messages__created_at"),
            ).values("adult_id", "id", "last_message_at")
        }

        results = tuple(
            AdultCounterpartView(
                adult_id=adult.pk,
                alias=adult.alias,
                conversation_id=(
                    conversations[adult.pk]["id"]
                    if adult.pk in conversations else None
                ),
                communication_enabled=enabled,
                last_message_at=(
                    conversations[adult.pk]["last_message_at"]
                    if adult.pk in conversations else None
                ),
            )
            for adult, enabled in selected
        )
        next_cursor = (
            _encode_cursor(child_id=current_child.pk, last_adult_id=selected[-1][0].pk)
            if has_more and selected else None
        )
        return ConversationPage(
            results=results,
            next_cursor=next_cursor,
            has_more=has_more,
        )
