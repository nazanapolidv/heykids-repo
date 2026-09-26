import hmac
from dataclasses import dataclass
from uuid import UUID

from django.db import transaction

from modules.accounts.models import User
from modules.messaging.models import (
    Conversation,
    Message,
)
from modules.moderation.dto import (
    ModerationEvaluation,
)
from modules.moderation.engine import combine_detections
from modules.moderation.enums import DeliveryDecision
from modules.moderation.exceptions import (
    ModerationIdempotencyConflictError,
    ModerationStateError,
    ModerationValidationError,
)
from modules.moderation.fingerprints import (
    EnvFingerprintKeyProvider,
    FINGERPRINT_KEY_BYTES,
    FingerprintKeyProvider,
    build_body_fingerprint,
)
from modules.moderation.models import (
    ModerationDecision,
    ModerationSignal,
)


@dataclass(frozen=True)
class ModerationDecisionResult:
    decision: ModerationDecision
    created: bool


def _canonical_uuid(value, *, field_name: str) -> UUID:
    try:
        return UUID(str(value))
    except (
        TypeError,
        ValueError,
        AttributeError,
    ) as exc:
        raise ModerationValidationError(
            f"{field_name} debe ser un UUID válido."
        ) from exc


def _provider_or_default(
    key_provider: FingerprintKeyProvider | None,
) -> FingerprintKeyProvider:
    if key_provider is not None:
        return key_provider

    return EnvFingerprintKeyProvider()


def _validate_context(
    *,
    conversation,
    sender,
):
    if (
        not isinstance(conversation, Conversation)
        or conversation.pk is None
    ):
        raise ModerationValidationError(
            "conversation debe ser una Conversation persistida."
        )

    if (
        not isinstance(sender, User)
        or sender.pk is None
    ):
        raise ModerationValidationError(
            "sender debe ser un User persistido."
        )


def _canonical_evaluation(
    evaluation,
) -> ModerationEvaluation:
    if not isinstance(
        evaluation,
        ModerationEvaluation,
    ):
        raise ModerationValidationError(
            "evaluation debe ser ModerationEvaluation."
        )

    canonical = combine_detections(
        policy_scope=evaluation.policy_scope,
        detections=evaluation.detections,
        policy_version=evaluation.policy_version,
    )

    if canonical != evaluation:
        raise ModerationValidationError(
            "ModerationEvaluation no coincide con "
            "el resultado canónico de sus detecciones."
        )

    return canonical


def find_moderation_decision(
    *,
    sender_id,
    client_message_id,
) -> ModerationDecision | None:
    normalized_sender_id = _canonical_uuid(
        sender_id,
        field_name="sender_id",
    )
    normalized_client_message_id = _canonical_uuid(
        client_message_id,
        field_name="client_message_id",
    )

    return (
        ModerationDecision.objects
        .select_related(
            "conversation",
            "sender",
            "message",
        )
        .filter(
            sender_id=normalized_sender_id,
            client_message_id=(
                normalized_client_message_id
            ),
        )
        .first()
    )


def resolve_moderation_replay(
    *,
    existing_decision,
    requested_conversation_id,
    normalized_body: str,
    key_provider: FingerprintKeyProvider | None = None,
) -> ModerationDecisionResult:
    """
    Resuelve un replay histórico M5 sin volver a ejecutar
    las reglas actuales.

    El fingerprint se recalcula usando exactamente la versión
    de clave guardada en la Decision histórica.
    """

    if not isinstance(
        existing_decision,
        ModerationDecision,
    ):
        raise ModerationValidationError(
            "existing_decision debe ser "
            "ModerationDecision."
        )

    requested_conversation_id = _canonical_uuid(
        requested_conversation_id,
        field_name="requested_conversation_id",
    )

    if (
        existing_decision.conversation_id
        != requested_conversation_id
    ):
        raise ModerationIdempotencyConflictError(
            "client_message_id ya fue utilizado "
            "para otro target."
        )

    stored_digest = bytes(
        existing_decision.body_fingerprint
    )

    if len(stored_digest) != FINGERPRINT_KEY_BYTES:
        raise ModerationStateError(
            "ModerationDecision posee un fingerprint "
            "persistente inválido."
        )

    if (
        not isinstance(
            existing_decision.fingerprint_key_version,
            str,
        )
        or not (
            existing_decision
            .fingerprint_key_version
            .strip()
        )
    ):
        raise ModerationStateError(
            "ModerationDecision no posee una versión "
            "de fingerprint válida."
        )

    provider = _provider_or_default(key_provider)

    requested_fingerprint = build_body_fingerprint(
        sender_id=existing_decision.sender_id,
        conversation_id=(
            existing_decision.conversation_id
        ),
        client_message_id=(
            existing_decision.client_message_id
        ),
        normalized_body=normalized_body,
        key_provider=provider,
        key_version=(
            existing_decision
            .fingerprint_key_version
        ),
    )

    if not hmac.compare_digest(
        stored_digest,
        requested_fingerprint.digest,
    ):
        raise ModerationIdempotencyConflictError(
            "client_message_id ya fue utilizado "
            "con otro contenido."
        )

    return ModerationDecisionResult(
        decision=existing_decision,
        created=False,
    )


def _validate_message_argument(
    *,
    conversation,
    sender,
    client_message_id,
    evaluation,
    message,
):
    if (
        evaluation.delivery_decision
        == DeliveryDecision.BLOCK
    ):
        if message is not None:
            raise ModerationValidationError(
                "Una decisión BLOCK no puede asociarse "
                "a un Message."
            )
        return

    if (
        not isinstance(message, Message)
        or message.pk is None
    ):
        raise ModerationValidationError(
            "ALLOW y ALLOW_WITH_FLAG requieren "
            "un Message persistido."
        )

    if message.conversation_id != conversation.pk:
        raise ModerationValidationError(
            "Message pertenece a otra Conversation."
        )

    if message.sender_id != sender.pk:
        raise ModerationValidationError(
            "Message pertenece a otro sender."
        )

    if (
        message.client_message_id
        != client_message_id
    ):
        raise ModerationValidationError(
            "Message posee otro client_message_id."
        )


def _validate_durable_message_state(
    *,
    conversation,
    sender,
    client_message_id,
    evaluation,
    message,
):
    existing_message = (
        Message.objects
        .select_for_update()
        .filter(
            sender_id=sender.pk,
            client_message_id=client_message_id,
        )
        .first()
    )

    if (
        evaluation.delivery_decision
        == DeliveryDecision.BLOCK
    ):
        if existing_message is not None:
            raise ModerationStateError(
                "Existe un Message durable para una "
                "operación que intenta persistirse "
                "como BLOCK."
            )
        return

    if existing_message is None:
        raise ModerationStateError(
            "No existe el Message durable requerido "
            "por la decisión de Moderation."
        )

    if (
        message is None
        or existing_message.pk != message.pk
    ):
        raise ModerationStateError(
            "El Message durable no coincide con el "
            "Message provisto a Moderation."
        )

    if (
        existing_message.conversation_id
        != conversation.pk
        or existing_message.sender_id
        != sender.pk
        or existing_message.client_message_id
        != client_message_id
    ):
        raise ModerationStateError(
            "El Message durable no coincide con la "
            "identidad de la operación."
        )


def persist_moderation_decision(
    *,
    conversation,
    sender,
    client_message_id,
    normalized_body: str,
    evaluation,
    message=None,
    key_provider: FingerprintKeyProvider | None = None,
) -> ModerationDecisionResult:
    """
    Persiste Decision + Signals de forma atómica.

    M5.7 invocará este servicio dentro de
    authorization_transaction(), por lo que un Message admitido
    y su Decision compartirán la misma transacción exterior.

    Si encuentra una Decision histórica para la misma identidad,
    resuelve el replay por fingerprint sin reevaluar la política.
    """

    _validate_context(
        conversation=conversation,
        sender=sender,
    )

    normalized_client_message_id = _canonical_uuid(
        client_message_id,
        field_name="client_message_id",
    )

    provider = _provider_or_default(key_provider)

    existing = find_moderation_decision(
        sender_id=sender.pk,
        client_message_id=(
            normalized_client_message_id
        ),
    )

    if existing is not None:
        return resolve_moderation_replay(
            existing_decision=existing,
            requested_conversation_id=conversation.pk,
            normalized_body=normalized_body,
            key_provider=provider,
        )

    canonical_evaluation = _canonical_evaluation(
        evaluation
    )

    _validate_message_argument(
        conversation=conversation,
        sender=sender,
        client_message_id=(
            normalized_client_message_id
        ),
        evaluation=canonical_evaluation,
        message=message,
    )

    with transaction.atomic():
        # Segunda comprobación dentro de la frontera de escritura.
        # En M5.7 la serialización principal seguirá siendo el
        # authorization_transaction() global de Messaging/Families.
        existing = (
            ModerationDecision.objects
            .select_for_update()
            .filter(
                sender_id=sender.pk,
                client_message_id=(
                    normalized_client_message_id
                ),
            )
            .first()
        )

        if existing is not None:
            return resolve_moderation_replay(
                existing_decision=existing,
                requested_conversation_id=conversation.pk,
                normalized_body=normalized_body,
                key_provider=provider,
            )

        _validate_durable_message_state(
            conversation=conversation,
            sender=sender,
            client_message_id=(
                normalized_client_message_id
            ),
            evaluation=canonical_evaluation,
            message=message,
        )

        fingerprint = build_body_fingerprint(
            sender_id=sender.pk,
            conversation_id=conversation.pk,
            client_message_id=(
                normalized_client_message_id
            ),
            normalized_body=normalized_body,
            key_provider=provider,
        )

        decision = ModerationDecision.objects.create(
            conversation=conversation,
            sender=sender,
            client_message_id=(
                normalized_client_message_id
            ),
            policy_scope=(
                canonical_evaluation.policy_scope
            ),
            delivery_decision=(
                canonical_evaluation.delivery_decision
            ),
            protection_level=(
                canonical_evaluation.protection_level
            ),
            policy_version=(
                canonical_evaluation.policy_version
            ),
            body_fingerprint=fingerprint.digest,
            fingerprint_key_version=(
                fingerprint.key_version
            ),
            message=message,
        )

        ModerationSignal.objects.bulk_create(
            [
                ModerationSignal(
                    decision=decision,
                    category=detection.category,
                    rule_code=detection.rule_code,
                    delivery_effect=(
                        detection.delivery_effect
                    ),
                    protection_level=(
                        detection.protection_level
                    ),
                )
                for detection
                in canonical_evaluation.detections
            ]
        )

        return ModerationDecisionResult(
            decision=decision,
            created=True,
        )
