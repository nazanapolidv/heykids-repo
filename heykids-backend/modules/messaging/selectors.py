from django.db.models import (
    DateTimeField,
    Exists,
    F,
    Max,
    OuterRef,
    Q,
)
from django.db.models.functions import Coalesce

from modules.messaging.models import (
    Conversation,
    Message,
)


def conversation_scope_q(*, child_id):
    """
    Scope persistente de una Conversation para un participante.

    No evalúa autorización actual de Contacts.
    """

    return (
        Q(pair__child_a_id=child_id)
        | Q(pair__child_b_id=child_id)
    )


def get_conversation_model_for_child(
    *,
    child_id,
    conversation_id,
):
    """
    Selector crudo.

    Devuelve el modelo Conversation sólo si child_id participa
    en su ContactPair histórico.
    """

    return (
        Conversation.objects
        .filter(
            conversation_scope_q(
                child_id=child_id,
            ),
            pk=conversation_id,
        )
        .select_related(
            "pair",
            "pair__child_a",
            "pair__child_b",
        )
        .first()
    )


def list_conversation_models_for_child(
    *,
    child_id,
):
    """
    Selector crudo de Conversations históricamente accesibles.

    Orden M4:
        has_messages DESC
        sort_at DESC
        id DESC

    sort_at:
        último mensaje si existe;
        created_at de Conversation si está vacía.
    """

    message_exists = Message.objects.filter(
        conversation_id=OuterRef("pk"),
    )

    return (
        Conversation.objects
        .filter(
            conversation_scope_q(
                child_id=child_id,
            )
        )
        .select_related(
            "pair",
            "pair__child_a",
            "pair__child_b",
        )
        .annotate(
            last_message_at_value=Max(
                "messages__created_at"
            ),
            has_messages_value=Exists(
                message_exists
            ),
        )
        .annotate(
            sort_at_value=Coalesce(
                "last_message_at_value",
                "created_at",
                output_field=DateTimeField(),
            )
        )
        .order_by(
            F("has_messages_value").desc(),
            F("sort_at_value").desc(),
            F("id").desc(),
        )
    )


def get_last_message_at(
    *,
    conversation_id,
):
    return (
        Message.objects
        .filter(
            conversation_id=conversation_id,
        )
        .aggregate(
            value=Max("created_at")
        )
        ["value"]
    )


def list_message_models(
    *,
    conversation_id,
):
    """
    Selector crudo de Message.

    No descifra contenido ni evalúa autorización actual.
    """

    return (
        Message.objects
        .filter(
            conversation_id=conversation_id,
        )
        .select_related(
            "conversation_key",
        )
        .order_by(
            "sequence",
            "id",
        )
    )
