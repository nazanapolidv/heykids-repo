import hashlib
import secrets
from uuid import UUID
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from modules.accounts.models import User, UserType
from modules.common.locking import authorization_transaction
from modules.contacts.exceptions import (
    ContactPairEligibilityError,
    ContactRequestConflictError,
    ContactRequestEligibilityError,
    DiscoveryTokenEligibilityError,
    DiscoveryTokenGenerationError,
    DiscoveryTokenInvalidError,
    ContactApprovalNotFoundError,
    ContactDecisionConflictError,
    ContactDecisionEligibilityError,
    ContactDecisionInvalidError,
    ContactCancellationConflictError,
    ContactCancellationEligibilityError,
    ContactRequestNotFoundError,
    ContactRelationshipNotFoundError,
    ContactRevocationEligibilityError,
    ContactRevocationConflictError,
    ContactBlockConflictError,
    ContactBlockEligibilityError,
    ContactBlockNotFoundError,
    ContactBlockReasonInvalidError,
    ContactBlockResolutionNotFoundError,
    ContactBlockResolutionEligibilityError,
    ContactBlockResolutionConflictError,
    ContactDiscoveryNotFoundError
)
from modules.contacts.models import (
    ContactApproval,
    ContactApprovalDecision,
    ContactBlock,
    ContactBlockReason,
    ContactBlockStatus,
    ContactDiscoveryToken,
    ContactPair,
    ContactRelationship,
    ContactRelationshipStatus,
    ContactRequest,
    ContactRequestStatus,
    DiscoveryMethod,
    DiscoveryTokenStatus,
)
from modules.contacts.selectors import (
    get_discoverable_child_by_alias,
)
from modules.families.models import (
    FamilyMembership,
    FamilyStatus,
    GuardianRelationship,
    GuardianRole,
    MembershipStatus,
    RelationshipStatus as GuardianRelationshipStatus,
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

def resolve_discovery_token(
    *,
    raw_token: str,
) -> User:
    """
    Resuelve un token de discovery válido hacia su CHILD propietario.

    Esta operación es únicamente de lectura:
    NO consume el token.

    USED, REVOKED, expirado, inexistente o perteneciente a un CHILD
    inactivo producen el mismo error de dominio.
    """

    if (
        not isinstance(raw_token, str)
        or not raw_token.strip()
    ):
        raise DiscoveryTokenInvalidError()

    token_hash = _hash_discovery_token(
        raw_token.strip()
    )

    token = (
        ContactDiscoveryToken.objects
        .select_related("child")
        .filter(
            token_hash=token_hash,
            status=DiscoveryTokenStatus.ISSUED,
            expires_at__gt=timezone.now(),
            child__user_type=UserType.CHILD,
            child__is_active=True,
        )
        .first()
    )

    if token is None:
        raise DiscoveryTokenInvalidError()

    return token.child

def _child_has_valid_supervision(
    *,
    child: User,
) -> bool:
    """
    Verifica que un CHILD activo tenga al menos una estructura de
    supervisión PRIMARY actualmente válida.

    La Membership del CHILD y la del guardian deben pertenecer a la
    misma Family representada por GuardianRelationship.
    """

    if (
        child.user_type != UserType.CHILD
        or not child.is_active
    ):
        return False

    guardian_membership = FamilyMembership.objects.filter(
        family_id=OuterRef("family_id"),
        user_id=OuterRef("guardian_id"),
        status=MembershipStatus.ACTIVE,
    )

    child_membership = FamilyMembership.objects.filter(
        family_id=OuterRef("family_id"),
        user_id=child.pk,
        status=MembershipStatus.ACTIVE,
    )

    return (
        GuardianRelationship.objects.filter(
            child_id=child.pk,
            role=GuardianRole.PRIMARY,
            status=GuardianRelationshipStatus.ACTIVE,
            family__status=FamilyStatus.ACTIVE,
            guardian__user_type=UserType.ADULT,
            guardian__is_active=True,
        )
        .annotate(
            guardian_membership_active=Exists(
                guardian_membership
            ),
            child_membership_active=Exists(
                child_membership
            ),
        )
        .filter(
            guardian_membership_active=True,
            child_membership_active=True,
        )
        .exists()
    )

def _guardian_can_decide_for_child(
    *,
    guardian: User,
    child: User,
) -> bool:
    """
    Verifica que guardian sea el PRIMARY actualmente autorizado
    para decidir solicitudes de contacto del CHILD.
    """

    if (
        guardian.user_type != UserType.ADULT
        or not guardian.is_active
        or child.user_type != UserType.CHILD
        or not child.is_active
    ):
        return False

    guardian_membership = FamilyMembership.objects.filter(
        family_id=OuterRef("family_id"),
        user_id=guardian.pk,
        status=MembershipStatus.ACTIVE,
    )

    child_membership = FamilyMembership.objects.filter(
        family_id=OuterRef("family_id"),
        user_id=child.pk,
        status=MembershipStatus.ACTIVE,
    )

    return (
        GuardianRelationship.objects.filter(
            guardian_id=guardian.pk,
            child_id=child.pk,
            role=GuardianRole.PRIMARY,
            status=GuardianRelationshipStatus.ACTIVE,
            family__status=FamilyStatus.ACTIVE,
        )
        .annotate(
            guardian_membership_active=Exists(
                guardian_membership
            ),
            child_membership_active=Exists(
                child_membership
            ),
        )
        .filter(
            guardian_membership_active=True,
            child_membership_active=True,
        )
        .exists()
    )

def _guardian_has_child_scope(
    *,
    guardian: User,
    child: User,
) -> bool:
    """
    Verifica que el adulto conserve una relación de supervisión
    vigente con el CHILD, sin exigir que sea PRIMARY.

    Permite consultar el alcance histórico de un CHILD inactivo;
    no concede por sí mismo permisos para realizar acciones.
    """

    if (
        guardian.user_type != UserType.ADULT
        or not guardian.is_active
        or child.user_type != UserType.CHILD
    ):
        return False

    guardian_membership = FamilyMembership.objects.filter(
        family_id=OuterRef("family_id"),
        user_id=guardian.pk,
        status=MembershipStatus.ACTIVE,
    )

    child_membership = FamilyMembership.objects.filter(
        family_id=OuterRef("family_id"),
        user_id=child.pk,
        status=MembershipStatus.ACTIVE,
    )

    return (
        GuardianRelationship.objects.filter(
            guardian_id=guardian.pk,
            child_id=child.pk,
            status=GuardianRelationshipStatus.ACTIVE,
            family__status=FamilyStatus.ACTIVE,
        )
        .annotate(
            guardian_membership_active=Exists(
                guardian_membership
            ),
            child_membership_active=Exists(
                child_membership
            ),
        )
        .filter(
            guardian_membership_active=True,
            child_membership_active=True,
        )
        .exists()
    )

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

def _create_contact_request(
    *,
    requester: User,
    target: User,
    discovery_method: str,
    discovery_token: ContactDiscoveryToken | None = None,
) -> ContactRequest:
    """
    Crea una ContactRequest PENDING y las dos approvals requeridas.

    La operación se serializa por ContactPair. Una nueva solicitud
    no puede coexistir con:
    - otra request PENDING;
    - una relationship ACTIVE;
    - cualquier block ACTIVE del par.

    Para QR, el DiscoveryToken se bloquea y revalida dentro de la
    misma transacción y solo se consume si toda la creación termina
    correctamente.
    """

    with transaction.atomic():
        # Primer orden de locking:
        # User canónicos -> ContactPair -> DiscoveryToken (si aplica).
        pair = get_or_create_contact_pair(
            child_one=requester,
            child_two=target,
        )

        locked_pair = (
            ContactPair.objects
            .select_for_update()
            .select_related(
                "child_a",
                "child_b",
            )
            .get(pk=pair.pk)
        )

        current_requester = (
            locked_pair.child_a
            if locked_pair.child_a_id == requester.pk
            else locked_pair.child_b
        )
        current_target = (
            locked_pair.child_a
            if locked_pair.child_a_id == target.pk
            else locked_pair.child_b
        )

        if (
            current_requester.pk == current_target.pk
            or not _child_has_valid_supervision(
                child=current_requester,
            )
            or not _child_has_valid_supervision(
                child=current_target,
            )
        ):
            raise ContactRequestEligibilityError()

        if ContactRequest.objects.filter(
            pair=locked_pair,
            status=ContactRequestStatus.PENDING,
        ).exists():
            raise ContactRequestConflictError()

        if ContactRelationship.objects.filter(
            pair=locked_pair,
            status=ContactRelationshipStatus.ACTIVE,
        ).exists():
            raise ContactRequestConflictError()

        if ContactBlock.objects.filter(
            pair=locked_pair,
            status=ContactBlockStatus.ACTIVE,
        ).exists():
            raise ContactRequestConflictError()

        locked_discovery_token = None

        if discovery_method == DiscoveryMethod.QR:
            if discovery_token is None:
                raise DiscoveryTokenInvalidError()

            try:
                locked_discovery_token = (
                    ContactDiscoveryToken.objects
                    .select_for_update()
                    .select_related("child")
                    .get(pk=discovery_token.pk)
                )
            except ContactDiscoveryToken.DoesNotExist:
                raise DiscoveryTokenInvalidError() from None

            if (
                locked_discovery_token.status
                != DiscoveryTokenStatus.ISSUED
                or locked_discovery_token.expires_at
                <= timezone.now()
                or locked_discovery_token.child_id
                != current_target.pk
            ):
                raise DiscoveryTokenInvalidError()

        elif discovery_token is not None:
            raise ContactRequestEligibilityError()

        contact_request = ContactRequest(
            pair=locked_pair,
            requester=current_requester,
            target=current_target,
            discovery_method=discovery_method,
            discovery_token=locked_discovery_token,
        )
        contact_request.full_clean()
        contact_request.save()

        requester_approval = ContactApproval(
            contact_request=contact_request,
            child=current_requester,
        )
        requester_approval.full_clean()
        requester_approval.save()

        target_approval = ContactApproval(
            contact_request=contact_request,
            child=current_target,
        )
        target_approval.full_clean()
        target_approval.save()

        if locked_discovery_token is not None:
            locked_discovery_token.status = (
                DiscoveryTokenStatus.USED
            )
            locked_discovery_token.used_by = (
                current_requester
            )
            locked_discovery_token.used_at = timezone.now()

            locked_discovery_token.full_clean()
            locked_discovery_token.save(
                update_fields=[
                    "status",
                    "used_by",
                    "used_at",
                ]
            )

    return contact_request

def create_contact_request_by_alias(
    *,
    requester: User,
    alias: str,
) -> ContactRequest:
    """
    Crea una solicitud de contacto mediante discovery exacto por alias.
    """

    if (
        requester.user_type != UserType.CHILD
        or not requester.is_active
    ):
        raise ContactRequestEligibilityError()

    target = get_discoverable_child_by_alias(
        alias=alias,
    )

    if (
        target is None
        or target.pk == requester.pk
    ):
        raise ContactRequestEligibilityError()

    return _create_contact_request(
        requester=requester,
        target=target,
        discovery_method=DiscoveryMethod.ALIAS,
    )

def create_contact_request_by_token(
    *,
    requester: User,
    raw_token: str,
) -> ContactRequest:
    """
    Crea una solicitud de contacto mediante un DiscoveryToken QR.

    La búsqueda inicial permite determinar el CHILD target, pero el
    token se vuelve a bloquear y validar dentro de la transacción de
    creación antes de consumirlo.
    """

    if (
        requester.user_type != UserType.CHILD
        or not requester.is_active
    ):
        raise ContactRequestEligibilityError()

    if (
        not isinstance(raw_token, str)
        or not raw_token.strip()
    ):
        raise DiscoveryTokenInvalidError()

    token_hash = _hash_discovery_token(
        raw_token.strip()
    )

    discovery_token = (
        ContactDiscoveryToken.objects
        .select_related("child")
        .filter(
            token_hash=token_hash,
            status=DiscoveryTokenStatus.ISSUED,
            expires_at__gt=timezone.now(),
            child__user_type=UserType.CHILD,
            child__is_active=True,
        )
        .first()
    )

    if discovery_token is None:
        raise DiscoveryTokenInvalidError()

    target = discovery_token.child

    if target.pk == requester.pk:
        raise ContactRequestEligibilityError()

    return _create_contact_request(
        requester=requester,
        target=target,
        discovery_method=DiscoveryMethod.QR,
        discovery_token=discovery_token,
    )

def decide_contact_request(
    *,
    guardian: User,
    approval_id,
    decision: str,
) -> ContactRequest:
    """
    Aprueba o rechaza una ContactApproval.

    Solo el PRIMARY actualmente válido del CHILD asociado a la
    approval puede decidir.

    Locking:
        authorization_transaction
        -> ContactPair
        -> ContactRequest
        -> ContactApproval(s)

    Si ambas approvals quedan APPROVED se crea atómicamente la
    ContactRelationship ACTIVE.

    Cualquier REJECTED termina la request sin crear relationship.
    """

    if decision not in (
        ContactApprovalDecision.APPROVED,
        ContactApprovalDecision.REJECTED,
    ):
        raise ContactDecisionInvalidError()

    approval_reference = (
        ContactApproval.objects
        .filter(pk=approval_id)
        .values(
            "contact_request_id",
            "contact_request__pair_id",
        )
        .first()
    )

    if approval_reference is None:
        raise ContactApprovalNotFoundError()

    request_id = approval_reference[
        "contact_request_id"
    ]
    pair_id = approval_reference[
        "contact_request__pair_id"
    ]

    with authorization_transaction():
        try:
            locked_pair = (
                ContactPair.objects
                .select_for_update()
                .select_related(
                    "child_a",
                    "child_b",
                )
                .get(pk=pair_id)
            )
        except ContactPair.DoesNotExist:
            raise ContactApprovalNotFoundError() from None

        try:
            contact_request = (
                ContactRequest.objects
                .select_for_update()
                .get(
                    pk=request_id,
                    pair=locked_pair,
                )
            )
        except ContactRequest.DoesNotExist:
            raise ContactApprovalNotFoundError() from None

        locked_approvals = list(
            ContactApproval.objects
            .select_for_update()
            .select_related("child")
            .filter(
                contact_request=contact_request,
            )
            .order_by("pk")
        )

        approval = next(
            (
                item
                for item in locked_approvals
                if item.pk == approval_id
            ),
            None,
        )

        if approval is None:
            raise ContactApprovalNotFoundError()

        if (
            contact_request.status
            != ContactRequestStatus.PENDING
        ):
            raise ContactDecisionConflictError()

        if (
            approval.decision
            != ContactApprovalDecision.PENDING
        ):
            raise ContactDecisionConflictError()

        # La estructura completa de ambos CHILD debe seguir siendo
        # válida al momento de producir una transición.
        if (
            not _child_has_valid_supervision(
                child=locked_pair.child_a,
            )
            or not _child_has_valid_supervision(
                child=locked_pair.child_b,
            )
        ):
            raise ContactDecisionEligibilityError()

        if not _guardian_can_decide_for_child(
            guardian=guardian,
            child=approval.child,
        ):
            raise ContactDecisionEligibilityError()

        now = timezone.now()

        approval.decision = decision
        approval.decided_by = guardian
        approval.decided_at = now

        approval.full_clean()
        approval.save(
            update_fields=[
                "decision",
                "decided_by",
                "decided_at",
                "updated_at",
            ]
        )

        if decision == ContactApprovalDecision.REJECTED:
            contact_request.status = (
                ContactRequestStatus.REJECTED
            )
            contact_request.resolved_by = guardian
            contact_request.resolved_at = now

            contact_request.full_clean()
            contact_request.save(
                update_fields=[
                    "status",
                    "resolved_by",
                    "resolved_at",
                    "updated_at",
                ]
            )

            return contact_request

        all_approved = all(
            item.decision
            == ContactApprovalDecision.APPROVED
            for item in locked_approvals
        )

        if not all_approved:
            return contact_request

        # Fail closed ante cualquier estado inconsistente.
        if ContactRelationship.objects.filter(
            pair=locked_pair,
            status=ContactRelationshipStatus.ACTIVE,
        ).exists():
            raise ContactDecisionConflictError()

        contact_request.status = (
            ContactRequestStatus.APPROVED
        )
        contact_request.resolved_by = guardian
        contact_request.resolved_at = now

        contact_request.full_clean()
        contact_request.save(
            update_fields=[
                "status",
                "resolved_by",
                "resolved_at",
                "updated_at",
            ]
        )

        relationship = ContactRelationship(
            pair=locked_pair,
            source_request=contact_request,
        )
        relationship.full_clean()
        relationship.save()

        return contact_request

def cancel_contact_request(
    *,
    requester: User,
    request_id,
) -> ContactRequest:
    """
    Cancela una solicitud PENDING iniciada por el propio CHILD.

    No exige supervisión vigente: cancelar es una operación de salida
    segura y no habilita nuevas comunicaciones.

    Locking:
        ContactPair -> ContactRequest

    Las approvals permanecen como historial. Un token QR utilizado
    no se restaura ni vuelve a estar disponible.
    """

    # No confiar en el estado de una instancia User posiblemente vieja.
    if (
        not isinstance(requester, User)
        or requester.pk is None
        or not User.objects.filter(
            pk=requester.pk,
            user_type=UserType.CHILD,
            is_active=True,
        ).exists()
    ):
        raise ContactCancellationEligibilityError()

    try:
        request_uuid = UUID(str(request_id))
    except (TypeError, ValueError, AttributeError):
        raise ContactRequestNotFoundError() from None

    # Lectura sin lock para obtener el ancla de serialización.
    # El filtro por requester evita revelar solicitudes ajenas.
    reference = (
        ContactRequest.objects
        .filter(
            pk=request_uuid,
            requester_id=requester.pk,
        )
        .values("pair_id")
        .first()
    )

    if reference is None:
        raise ContactRequestNotFoundError()

    with transaction.atomic():
        try:
            ContactPair.objects.select_for_update().get(
                pk=reference["pair_id"],
            )
        except ContactPair.DoesNotExist:
            raise ContactRequestNotFoundError() from None

        # Releer bajo lock: el estado pudo cambiar desde la referencia.
        try:
            contact_request = (
                ContactRequest.objects
                .select_for_update()
                .get(
                    pk=request_uuid,
                    pair_id=reference["pair_id"],
                    requester_id=requester.pk,
                )
            )
        except ContactRequest.DoesNotExist:
            raise ContactRequestNotFoundError() from None

        if (
            contact_request.status
            != ContactRequestStatus.PENDING
        ):
            raise ContactCancellationConflictError()

        now = timezone.now()

        contact_request.status = ContactRequestStatus.CANCELLED
        contact_request.resolved_by_id = requester.pk
        contact_request.resolved_at = now

        contact_request.full_clean()
        contact_request.save(
            update_fields=[
                "status",
                "resolved_by",
                "resolved_at",
                "updated_at",
            ]
        )

        return contact_request

def revoke_contact_relationship(
    *,
    guardian: User,
    relationship_id,
) -> ContactRelationship:
    """
    Revoca una relación ACTIVE por decisión del PRIMARY de
    cualquiera de los dos CHILD.

    No exige supervisión válida del otro lado y no modifica
    ContactBlock ni el historial de solicitudes.

    Locking:
        authorization_transaction
        -> ContactPair
        -> ContactRelationship
    """

    if (
        not isinstance(guardian, User)
        or guardian.pk is None
    ):
        raise ContactRevocationEligibilityError()

    try:
        relationship_uuid = UUID(str(relationship_id))
    except (TypeError, ValueError, AttributeError):
        raise ContactRelationshipNotFoundError() from None

    # Lectura inicial sin lock para localizar el ancla del par.
    reference = (
        ContactRelationship.objects
        .filter(pk=relationship_uuid)
        .values("pair_id")
        .first()
    )

    if reference is None:
        raise ContactRelationshipNotFoundError()

    with authorization_transaction():
        # No confiamos en una instancia posiblemente desactualizada.
        current_guardian = (
            User.objects.filter(
                pk=guardian.pk,
                user_type=UserType.ADULT,
                is_active=True,
            )
            .first()
        )

        if current_guardian is None:
            raise ContactRevocationEligibilityError()

        try:
            locked_pair = (
                ContactPair.objects
                .select_for_update()
                .get(pk=reference["pair_id"])
            )
        except ContactPair.DoesNotExist:
            raise ContactRelationshipNotFoundError() from None

        try:
            relationship = (
                ContactRelationship.objects
                .select_for_update()
                .select_related("source_request")
                .get(
                    pk=relationship_uuid,
                    pair=locked_pair,
                )
            )
        except ContactRelationship.DoesNotExist:
            raise ContactRelationshipNotFoundError() from None

        # Releemos ambos CHILD desde la base. El actor debe ser
        # PRIMARY válido de al menos uno de ellos.
        children = list(
            User.objects.filter(
                pk__in=[
                    locked_pair.child_a_id,
                    locked_pair.child_b_id,
                ],
            )
        )

        authorized = any(
            _guardian_can_decide_for_child(
                guardian=current_guardian,
                child=child,
            )
            for child in children
        )

        if not authorized:
            # No revelamos si la relación existe fuera de su alcance.
            raise ContactRelationshipNotFoundError()

        if (
            relationship.status
            != ContactRelationshipStatus.ACTIVE
        ):
            raise ContactRevocationConflictError()

        now = timezone.now()

        relationship.status = ContactRelationshipStatus.REVOKED
        relationship.revoked_by = current_guardian
        relationship.revoked_at = now

        relationship.full_clean()
        relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        return relationship

def block_contact(
    *,
    blocker: User,
    relationship_id,
    reason: str = ContactBlockReason.NOT_SPECIFIED,
) -> ContactBlock:
    """
    Permite que un CHILD activo bloquee un contacto propio.

    No exige supervisión vigente ni aprobación parental.
    El bloqueo no modifica la ContactRelationship ni otros
    bloqueos existentes.

    Locking:
        authorization_transaction
        -> ContactPair
        -> ContactRelationship

    La unicidad de bloqueos ACTIVE por dirección está respaldada
    también por una restricción de base de datos.
    """

    if (
        not isinstance(blocker, User)
        or blocker.pk is None
        or not User.objects.filter(
            pk=blocker.pk,
            user_type=UserType.CHILD,
            is_active=True,
        ).exists()
    ):
        raise ContactBlockEligibilityError()

    try:
        relationship_uuid = UUID(str(relationship_id))
    except (TypeError, ValueError, AttributeError):
        raise ContactBlockNotFoundError() from None

    # La referencia inicial solo permite localizar el par.
    # El actor debe ser uno de sus participantes.
    reference = (
        ContactRelationship.objects
        .filter(pk=relationship_uuid)
        .filter(
            Q(pair__child_a_id=blocker.pk)
            | Q(pair__child_b_id=blocker.pk)
        )
        .values("pair_id")
        .first()
    )

    if reference is None:
        raise ContactBlockNotFoundError()

    with authorization_transaction():
        locked_pair = (
            ContactPair.objects
            .select_for_update()
            .get(pk=reference["pair_id"])
        )

        try:
            relationship = (
                ContactRelationship.objects
                .select_for_update()
                .select_related("source_request")
                .get(
                    pk=relationship_uuid,
                    pair=locked_pair,
                )
            )
        except ContactRelationship.DoesNotExist:
            raise ContactBlockNotFoundError() from None

        # Revalidamos el estado actual del actor y su pertenencia
        # al par; no confiamos en una instancia User desactualizada.
        current_blocker = (
            User.objects.filter(
                pk=blocker.pk,
                user_type=UserType.CHILD,
                is_active=True,
            )
            .first()
        )

        if current_blocker is None:
            raise ContactBlockEligibilityError()

        if current_blocker.pk == locked_pair.child_a_id:
            blocked_id = locked_pair.child_b_id
        elif current_blocker.pk == locked_pair.child_b_id:
            blocked_id = locked_pair.child_a_id
        else:
            raise ContactBlockNotFoundError()

        if reason not in ContactBlockReason.values:
            raise ContactBlockReasonInvalidError()

        if (
            relationship.status
            != ContactRelationshipStatus.ACTIVE
        ):
            raise ContactBlockConflictError()

        if ContactBlock.objects.filter(
            blocker_id=current_blocker.pk,
            blocked_id=blocked_id,
            status=ContactBlockStatus.ACTIVE,
        ).exists():
            raise ContactBlockConflictError()

        block = ContactBlock(
            pair=locked_pair,
            origin_relationship=relationship,
            blocker=current_blocker,
            blocked_id=blocked_id,
            reason=reason,
        )

        block.full_clean()
        block.save()

        return block

def resolve_contact_block(
    *,
    guardian: User,
    block_id,
) -> ContactBlock:
    """
    Resuelve un bloqueo ACTIVE mediante el PRIMARY vigente
    del CHILD que lo inició.

    No modifica la relación de contacto, su solicitud de origen
    ni otros bloqueos. Permite resolver bloqueos históricos
    aunque la relación de contacto esté REVOKED.

    Locking:
        authorization_transaction
        -> ContactPair
        -> ContactBlock
    """

    if (
        not isinstance(guardian, User)
        or guardian.pk is None
    ):
        raise ContactBlockResolutionEligibilityError()

    try:
        block_uuid = UUID(str(block_id))
    except (TypeError, ValueError, AttributeError):
        raise ContactBlockResolutionNotFoundError() from None

    # Lectura inicial únicamente para localizar el par.
    reference = (
        ContactBlock.objects
        .filter(pk=block_uuid)
        .values("pair_id")
        .first()
    )

    if reference is None:
        raise ContactBlockResolutionNotFoundError()

    with authorization_transaction():
        try:
            locked_pair = (
                ContactPair.objects
                .select_for_update()
                .get(pk=reference["pair_id"])
            )
        except ContactPair.DoesNotExist:
            raise ContactBlockResolutionNotFoundError() from None

        try:
            block = (
                ContactBlock.objects
                .select_for_update()
                .select_related(
                    "blocker",
                    "origin_relationship",
                )
                .get(
                    pk=block_uuid,
                    pair=locked_pair,
                )
            )
        except ContactBlock.DoesNotExist:
            raise ContactBlockResolutionNotFoundError() from None

        # Releemos el adulto para no confiar en el estado de
        # una instancia recibida desde fuera del service.
        current_guardian = (
            User.objects.filter(
                pk=guardian.pk,
                user_type=UserType.ADULT,
                is_active=True,
            )
            .first()
        )

        if current_guardian is None:
            raise ContactBlockResolutionEligibilityError()

        blocker = block.blocker

        # El alcance se determina exclusivamente por el lado
        # que inició el bloqueo, nunca por el destinatario.
        if not _guardian_has_child_scope(
            guardian=current_guardian,
            child=blocker,
        ):
            raise ContactBlockResolutionNotFoundError()

        if not _guardian_can_decide_for_child(
            guardian=current_guardian,
            child=blocker,
        ):
            raise ContactBlockResolutionEligibilityError()

        # La autorización se comprueba antes de revelar
        # el estado terminal del bloqueo.
        if block.status != ContactBlockStatus.ACTIVE:
            raise ContactBlockResolutionConflictError()

        now = timezone.now()

        block.status = ContactBlockStatus.RESOLVED
        block.resolved_by = current_guardian
        block.resolved_at = now

        block.full_clean()
        block.save(
            update_fields=[
                "status",
                "resolved_by",
                "resolved_at",
                "updated_at",
            ]
        )

        return block

def get_current_communication_relationship(
    *,
    child_a: User,
    child_b: User,
) -> ContactRelationship | None:
    """
    Devuelve la ContactRelationship ACTIVE que autoriza
    actualmente la comunicación entre dos CHILD.

    Requiere:
    - Dos CHILD distintos y activos.
    - Supervisión PRIMARY válida de ambos lados.
    - Exactamente una ContactRelationship ACTIVE.
    - Ausencia de ContactBlock ACTIVE en cualquier dirección.

    Es simétrica y de solo lectura. No crea ContactPair ni
    modifica solicitudes, relaciones o bloqueos.

    Esta función no adquiere por sí sola
    authorization_transaction(). Los casos de uso que necesiten
    garantía transaccional frente a cambios concurrentes de
    autorización deben invocarla dentro de esa compuerta.
    """

    if (
        not isinstance(child_a, User)
        or not isinstance(child_b, User)
        or child_a.pk is None
        or child_b.pk is None
        or child_a.pk == child_b.pk
    ):
        return None

    # Releemos ambas identidades: no confiamos en el estado
    # is_active ni en el tipo de instancias potencialmente viejas.
    children = {
        child.pk: child
        for child in User.objects.filter(
            pk__in=[child_a.pk, child_b.pk],
            user_type=UserType.CHILD,
            is_active=True,
        )
    }

    if len(children) != 2:
        return None

    if not all(
        _child_has_valid_supervision(child=child)
        for child in children.values()
    ):
        return None

    # Consultar autorización nunca crea ContactPair.
    pair_id = (
        ContactPair.objects
        .filter(
            Q(
                child_a_id=child_a.pk,
                child_b_id=child_b.pk,
            )
            | Q(
                child_a_id=child_b.pk,
                child_b_id=child_a.pk,
            )
        )
        .values_list("pk", flat=True)
        .first()
    )

    if pair_id is None:
        return None

    # La base impide más de una relación ACTIVE por pair.
    # Aun así, la capa de dominio falla cerrado ante cualquier
    # estado ambiguo o inconsistente.
    active_relationships = list(
        ContactRelationship.objects
        .filter(
            pair_id=pair_id,
            status=ContactRelationshipStatus.ACTIVE,
        )
        .order_by("pk")[:2]
    )

    if len(active_relationships) != 1:
        return None

    if ContactBlock.objects.filter(
        pair_id=pair_id,
        status=ContactBlockStatus.ACTIVE,
    ).exists():
        return None

    return active_relationships[0]


def can_communicate(
    *,
    child_a: User,
    child_b: User,
) -> bool:
    """
    Determina si dos CHILD pueden comunicarse actualmente.

    Es el predicado booleano público construido sobre
    get_current_communication_relationship().

    No proporciona por sí solo una garantía transaccional frente
    a cambios concurrentes de autorización.
    """

    return (
        get_current_communication_relationship(
            child_a=child_a,
            child_b=child_b,
        )
        is not None
    )

def _get_discovery_requester(*, requester: User) -> User:
    """
    Obtiene el CHILD solicitante desde la DB y verifica
    que conserve supervisión válida.
    """

    if (
        not isinstance(requester, User)
        or requester.pk is None
    ):
        raise ContactRequestEligibilityError()

    current = User.objects.filter(
        pk=requester.pk,
        user_type=UserType.CHILD,
        is_active=True,
    ).first()

    if (
        current is None
        or not _child_has_valid_supervision(child=current)
    ):
        raise ContactRequestEligibilityError()

    return current


def _get_available_discovery_target(
    *,
    requester: User,
    target: User,
) -> User:
    """
    Comprueba disponibilidad sin crear ContactPair.

    Un target inexistente, inactivo, sin supervisión, igual
    al solicitante o bloqueado produce el mismo error.
    """

    if (
        not isinstance(target, User)
        or target.pk is None
        or target.pk == requester.pk
    ):
        raise ContactDiscoveryNotFoundError()

    current_target = User.objects.filter(
        pk=target.pk,
        user_type=UserType.CHILD,
        is_active=True,
    ).first()

    if (
        current_target is None
        or not _child_has_valid_supervision(
            child=current_target
        )
    ):
        raise ContactDiscoveryNotFoundError()

    # No creamos el par: discovery es una consulta.
    # Un bloqueo histórico ACTIVE continúa ocultando al
    # contacto aunque su Relationship haya sido revocada.
    blocked = ContactBlock.objects.filter(
        status=ContactBlockStatus.ACTIVE,
    ).filter(
        Q(
            pair__child_a_id=requester.pk,
            pair__child_b_id=current_target.pk,
        )
        | Q(
            pair__child_a_id=current_target.pk,
            pair__child_b_id=requester.pk,
        )
    ).exists()

    if blocked:
        raise ContactDiscoveryNotFoundError()

    return current_target


def discover_contact_by_alias(
    *,
    requester: User,
    alias: str,
) -> User:
    """
    Discovery exacto y autorizado por alias.

    No crea solicitudes ni relaciones. El caller HTTP solo
    debe exponer la representación mínima del target.
    """

    current_requester = _get_discovery_requester(
        requester=requester,
    )

    if not isinstance(alias, str) or not alias.strip():
        raise ContactDiscoveryNotFoundError()

    target = get_discoverable_child_by_alias(alias=alias)

    return _get_available_discovery_target(
        requester=current_requester,
        target=target,
    )


def discover_contact_by_token(
    *,
    requester: User,
    raw_token: str,
) -> User:
    """
    Discovery autorizado mediante QR.

    No consume el token. El token solo pasa a USED cuando
    create_contact_request_by_token() completa exitosamente.
    """

    current_requester = _get_discovery_requester(
        requester=requester,
    )

    # Reutilizamos la validación de hash, estado y vencimiento.
    target = resolve_discovery_token(raw_token=raw_token)

    try:
        return _get_available_discovery_target(
            requester=current_requester,
            target=target,
        )
    except ContactDiscoveryNotFoundError:
        # Self-discovery, bloqueo y falta de supervisión del
        # target no deben distinguirse de un QR no disponible.
        raise DiscoveryTokenInvalidError() from None
