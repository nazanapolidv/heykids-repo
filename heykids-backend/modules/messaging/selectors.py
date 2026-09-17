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


def message_cursor_anchor_exists(
    *,
    conversation_id,
    sequence,
    message_id,
) -> bool:
    """
    Comprueba que el cursor señale una posición real e inmutable
    de la Conversation.
    """

    return Message.objects.filter(
        conversation_id=conversation_id,
        sequence=sequence,
        pk=message_id,
    ).exists()


def list_message_models_page(
    *,
    conversation_id,
    limit,
    before_sequence=None,
    after_sequence=None,
):
    """
    Página keyset cruda de Message.

    Devuelve limit + 1 elementos para poder calcular has_more.

    El resultado de este selector:
    - initial/before: viene DESC y la fachada lo invierte.
    - after: viene ASC.
    """

    queryset = (
        Message.objects
        .filter(
            conversation_id=conversation_id,
        )
        .select_related(
            "conversation_key",
        )
    )

    if before_sequence is not None:
        queryset = (
            queryset
            .filter(
                sequence__lt=before_sequence,
            )
            .order_by(
                "-sequence",
                "-id",
            )
        )
    elif after_sequence is not None:
        queryset = (
            queryset
            .filter(
                sequence__gt=after_sequence,
            )
            .order_by(
                "sequence",
                "id",
            )
        )
    else:
        # GET /messages/ sin cursor devuelve los últimos N.
        queryset = queryset.order_by(
            "-sequence",
            "-id",
        )

    return list(
        queryset[: limit + 1]
    )


def get_message_model(
    *,
    conversation_id,
    message_id,
):
    """
    Selector crudo de un Message exacto dentro
    de una Conversation.
    """

    return (
        Message.objects
        .filter(
            conversation_id=conversation_id,
            pk=message_id,
        )
        .select_related(
            "conversation_key",
        )
        .first()
    )


def list_conversation_models_page_for_child(
    *,
    child_id,
    limit,
    cursor_has_messages=None,
    cursor_sort_at=None,
    cursor_conversation_id=None,
):
    """
    Página keyset del inbox.

    Orden:
        has_messages DESC
        sort_at DESC
        conversation_id DESC

    El inbox es live: el cursor representa una posición de
    orden, no un snapshot persistente.
    """

    message_exists = Message.objects.filter(
        conversation_id=OuterRef("pk"),
    )

    queryset = (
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
    )

    if cursor_has_messages is not None:
        if cursor_has_messages:
            queryset = queryset.filter(
                Q(
                    has_messages_value=False
                )
                | Q(
                    has_messages_value=True,
                    sort_at_value__lt=cursor_sort_at,
                )
                | Q(
                    has_messages_value=True,
                    sort_at_value=cursor_sort_at,
                    pk__lt=cursor_conversation_id,
                )
            )
        else:
            queryset = queryset.filter(
                Q(
                    has_messages_value=False,
                    sort_at_value__lt=cursor_sort_at,
                )
                | Q(
                    has_messages_value=False,
                    sort_at_value=cursor_sort_at,
                    pk__lt=cursor_conversation_id,
                )
            )

    return list(
        queryset
        .order_by(
            F(
                "has_messages_value"
            ).desc(),
            F(
                "sort_at_value"
            ).desc(),
            F("id").desc(),
        )[: limit + 1]
    )
