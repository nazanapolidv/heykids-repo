import hashlib
import secrets
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from modules.accounts.models import User, UserType
from modules.contacts.exceptions import (
    ContactPairEligibilityError,
    DiscoveryTokenEligibilityError,
    DiscoveryTokenGenerationError,
)
from modules.contacts.models import (
    ContactDiscoveryToken,
    ContactPair,
    DiscoveryTokenStatus,
)


DISCOVERY_TOKEN_TTL = timedelta(minutes=10)
DISCOVERY_TOKEN_BYTES = 32
DISCOVERY_TOKEN_GENERATION_ATTEMPTS = 3


def _hash_discovery_token(raw_token: str) -> str:
    """
    Devuelve el SHA-256 hexadecimal de un token de discovery.

    El token en texto plano nunca debe persistirse.
    """

    return hashlib.sha256(
        raw_token.encode("utf-8")
    ).hexdigest()


def get_or_create_contact_pair(
    *,
    child_one: User,
    child_two: User,
) -> ContactPair:
    """
    Obtiene o crea el ContactPair canónico de dos CHILD activos.

    Para evitar carreras A→B / B→A:
    - canonicaliza por UUID;
    - bloquea ambos User siempre en el mismo orden;
    - recién después consulta o crea el ContactPair.

    El lock de User solo serializa la creación del par. Los services
    posteriores deberán bloquear ContactPair dentro de su propia
    transacción antes de realizar mutaciones sobre el workflow.
    """

    if child_one.pk == child_two.pk:
        raise ContactPairEligibilityError()

    ordered_ids = sorted(
        (child_one.pk, child_two.pk)
    )

    with transaction.atomic():
        locked_children = list(
            User.objects.select_for_update()
            .filter(
                pk__in=ordered_ids,
            )
            .order_by("pk")
        )

        if len(locked_children) != 2:
            raise ContactPairEligibilityError()

        if any(
            child.user_type != UserType.CHILD
            or not child.is_active
            for child in locked_children
        ):
            raise ContactPairEligibilityError()

        pair = (
            ContactPair.objects.filter(
                child_a_id=ordered_ids[0],
                child_b_id=ordered_ids[1],
            )
            .first()
        )

        if pair is not None:
            return pair

        pair = ContactPair(
            child_a=locked_children[0],
            child_b=locked_children[1],
        )
        pair.full_clean()
        pair.save()

    return pair


def generate_discovery_token(
    *,
    child: User,
) -> tuple[ContactDiscoveryToken, str]:
    """
    Genera un token efímero de discovery para un CHILD activo.

    Garantías:
    - serializa generaciones concurrentes por CHILD;
    - revoca cualquier token ISSUED anterior;
    - persiste únicamente SHA-256;
    - TTL de 10 minutos;
    - devuelve el raw token únicamente como resultado de esta llamada.
    """

    with transaction.atomic():
        try:
            locked_child = (
                User.objects
                .select_for_update()
                .get(pk=child.pk)
            )
        except User.DoesNotExist:
            raise DiscoveryTokenEligibilityError() from None

        if (
            locked_child.user_type != UserType.CHILD
            or not locked_child.is_active
        ):
            raise DiscoveryTokenEligibilityError()

        now = timezone.now()

        ContactDiscoveryToken.objects.filter(
            child=locked_child,
            status=DiscoveryTokenStatus.ISSUED,
        ).update(
            status=DiscoveryTokenStatus.REVOKED,
            revoked_at=now,
        )

        for _ in range(
            DISCOVERY_TOKEN_GENERATION_ATTEMPTS
        ):
            raw_token = secrets.token_urlsafe(
                DISCOVERY_TOKEN_BYTES
            )
            token_hash = _hash_discovery_token(
                raw_token
            )

            token = ContactDiscoveryToken(
                child=locked_child,
                token_hash=token_hash,
                status=DiscoveryTokenStatus.ISSUED,
                expires_at=now + DISCOVERY_TOKEN_TTL,
            )

            try:
                # Savepoint interno: una colisión extremadamente
                # improbable no rompe la transacción exterior.
                with transaction.atomic():
                    token.full_clean()
                    token.save()
            except (IntegrityError, ValidationError):
                continue

            return token, raw_token

        raise DiscoveryTokenGenerationError()
