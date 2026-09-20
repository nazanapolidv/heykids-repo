from datetime import date, timedelta
from django.db import transaction

from .authorization import family_authorization_transaction
from .continuity import require_ordinary_guardian_continuity
from django.utils import timezone

from modules.accounts.models import User, UserType
from modules.accounts.services import register_child

from .exceptions import (
    FamilyAccessDeniedError,
    FamilyCreatorNotEligibleError,
    FamilyHasActiveChildrenError,
    FamilyHasPendingInvitationsError,
    FamilyNotActiveError,
    FamilyRequiresAdultMemberError,
    InvalidFamilyNameError,
    PrimaryGuardianCannotLeaveError,
    PrimaryGuardianRequiredError,
    SecondaryGuardianRequiredError,
    GuardianMinimumRequiredError,
    PrimaryTransferTargetNotEligibleError,
    GuardianInvitationAlreadyPendingError,
    GuardianInvitationEligibilityError,
    GuardianInvitationAcceptanceConflictError,
    GuardianInvitationExpiredError,
    GuardianInvitationNotPendingError,
    GuardianInvitationRecipientRequiredError,
)

from .models import (
    Family,
    FamilyMembership,
    FamilyStatus,
    GuardianInvitation,
    GuardianRelationship,
    GuardianRole,
    InvitationStatus,
    MembershipStatus,
    RelationshipStatus,
)

def _normalize_family_name(name: str) -> str:
    normalized_name = name.strip() if isinstance(name, str) else ""

    if not normalized_name or len(normalized_name) > 100:
        raise InvalidFamilyNameError()

    return normalized_name

def create_family(
    *,
    creator: User,
    name: str,
) -> Family:
    """
    Crea una Family y registra al adulto creador como miembro activo.

    Ambas operaciones pertenecen a una única transacción para evitar
    Families sin un miembro adulto inicial.
    """

    normalized_name = _normalize_family_name(name)

    if (
        creator.user_type != UserType.ADULT
        or not creator.is_active
    ):
        raise FamilyCreatorNotEligibleError()

    with family_authorization_transaction():
        family = Family(
            name=normalized_name,
            status=FamilyStatus.ACTIVE,
            created_by=creator,
        )
        family.full_clean()
        family.save()

        membership = FamilyMembership(
            family=family,
            user=creator,
            status=MembershipStatus.ACTIVE,
        )
        membership.full_clean()
        membership.save()

    return family

def update_family(
    *,
    family: Family,
    actor: User,
    name: str,
) -> Family:
    """
    Modifica el nombre de una Family activa.

    Solo un adulto activo con membership activa puede modificarla.
    La Family se bloquea durante la operación para serializar cambios
    estructurales concurrentes.
    """

    normalized_name = _normalize_family_name(name)

    if (
        actor.user_type != UserType.ADULT
        or not actor.is_active
    ):
        raise FamilyAccessDeniedError()

    with family_authorization_transaction():
        locked_family = (
            Family.objects
            .select_for_update()
            .get(pk=family.pk)
        )

        if locked_family.status != FamilyStatus.ACTIVE:
            raise FamilyNotActiveError()

        has_active_membership = FamilyMembership.objects.filter(
            family=locked_family,
            user=actor,
            status=MembershipStatus.ACTIVE,
        ).exists()

        if not has_active_membership:
            raise FamilyAccessDeniedError()

        locked_family.name = normalized_name
        locked_family.full_clean()
        locked_family.save(
            update_fields=[
                "name",
                "updated_at",
            ]
        )

    return locked_family

def archive_family(
    *,
    family: Family,
    actor: User,
) -> Family:
    """
    Archiva una Family que ya no posee menores activos ni
    invitaciones de tutores pendientes.

    La Family se bloquea para serializar operaciones estructurales
    concurrentes sobre la misma unidad familiar.
    """

    if (
        actor.user_type != UserType.ADULT
        or not actor.is_active
    ):
        raise FamilyAccessDeniedError()

    outcome = "invalid"
    archived_family = None

    with family_authorization_transaction():
        locked_family = (
            Family.objects
            .select_for_update()
            .get(pk=family.pk)
        )

        if locked_family.status != FamilyStatus.ACTIVE:
            outcome = "inactive"

        else:
            has_active_membership = FamilyMembership.objects.filter(
                family=locked_family,
                user=actor,
                status=MembershipStatus.ACTIVE,
            ).exists()

            if not has_active_membership:
                outcome = "forbidden"

            else:
                has_active_children = FamilyMembership.objects.filter(
                    family=locked_family,
                    status=MembershipStatus.ACTIVE,
                    user__user_type=UserType.CHILD,
                ).exists()

                if has_active_children:
                    outcome = "active_children"

                else:
                    now = timezone.now()

                    GuardianInvitation.objects.filter(
                        family=locked_family,
                        status=InvitationStatus.PENDING,
                        expires_at__lte=now,
                    ).update(
                        status=InvitationStatus.EXPIRED,
                        resolved_at=now,
                        updated_at=now,
                    )

                    has_pending_invitations = (
                        GuardianInvitation.objects.filter(
                            family=locked_family,
                            status=InvitationStatus.PENDING,
                        ).exists()
                    )

                    if has_pending_invitations:
                        outcome = "pending_invitations"

                    else:
                        locked_family.status = FamilyStatus.ARCHIVED
                        locked_family.archived_by = actor
                        locked_family.archived_at = now

                        locked_family.full_clean()
                        locked_family.save(
                            update_fields=[
                                "status",
                                "archived_by",
                                "archived_at",
                                "updated_at",
                            ]
                        )

                        archived_family = locked_family
                        outcome = "success"

    if outcome == "success":
        return archived_family

    if outcome == "inactive":
        raise FamilyNotActiveError()

    if outcome == "forbidden":
        raise FamilyAccessDeniedError()

    if outcome == "active_children":
        raise FamilyHasActiveChildrenError()

    if outcome == "pending_invitations":
        raise FamilyHasPendingInvitationsError()

    raise FamilyAccessDeniedError()

def leave_family(
    *,
    family: Family,
    actor: User,
) -> None:
    """
    Permite que un adulto abandone una Family activa.

    El adulto no puede abandonar la Family mientras conserve
    relaciones PRIMARY activas ni si su salida dejaría a la
    Family sin ningún adulto activo.

    Las relaciones SECONDARY activas del adulto se revocan
    dentro de la misma transacción.
    """

    if (
        actor.user_type != UserType.ADULT
        or not actor.is_active
    ):
        raise FamilyAccessDeniedError()

    with family_authorization_transaction():
        locked_family = (
            Family.objects
            .select_for_update()
            .get(pk=family.pk)
        )

        if locked_family.status != FamilyStatus.ACTIVE:
            raise FamilyNotActiveError()

        try:
            membership = (
                FamilyMembership.objects
                .select_for_update()
                .get(
                    family=locked_family,
                    user=actor,
                    status=MembershipStatus.ACTIVE,
                )
            )
        except FamilyMembership.DoesNotExist:
            raise FamilyAccessDeniedError() from None

        has_active_primary_relationship = (
            GuardianRelationship.objects.filter(
                family=locked_family,
                guardian=actor,
                role=GuardianRole.PRIMARY,
                status=RelationshipStatus.ACTIVE,
            ).exists()
        )

        if has_active_primary_relationship:
            raise PrimaryGuardianCannotLeaveError()

        active_adult_count = FamilyMembership.objects.filter(
            family=locked_family,
            status=MembershipStatus.ACTIVE,
            user__user_type=UserType.ADULT,
        ).count()

        if active_adult_count <= 1:
            raise FamilyRequiresAdultMemberError()

        # Primero validar TODOS los menores tutelados por el adulto.
        # No ejecutar revocaciones parciales ante un solo menor no elegible.
        affected_child_ids = list(
            GuardianRelationship.objects.filter(
                family=locked_family,
                guardian=actor,
                role=GuardianRole.SECONDARY,
                status=RelationshipStatus.ACTIVE,
            ).values_list("child_id", flat=True).distinct()
        )
        for affected_child_id in affected_child_ids:
            require_ordinary_guardian_continuity(
                family_id=locked_family.pk,
                child_id=affected_child_id,
                departing_guardian_id=actor.pk,
            )

        now = timezone.now()

        (
            GuardianRelationship.objects
            .select_for_update()
            .filter(
                family=locked_family,
                guardian=actor,
                role=GuardianRole.SECONDARY,
                status=RelationshipStatus.ACTIVE,
            )
            .update(
                status=RelationshipStatus.REVOKED,
                revoked_by=actor,
                revoked_at=now,
                updated_at=now,
            )
        )

        membership.status = MembershipStatus.REMOVED
        membership.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

def create_child_in_family(
    *,
    family: Family,
    actor: User,
    alias: str,
    birth_date: date,
    pin: str,
) -> User:
    """
    Crea una identidad infantil completa dentro de una Family.

    Accounts conserva la responsabilidad sobre User, ChildProfile y
    ChildCredential. Families agrega la pertenencia y la relación
    PRIMARY dentro de la misma transacción exterior.
    """

    if (
        actor.user_type != UserType.ADULT
        or not actor.is_active
    ):
        raise FamilyAccessDeniedError()

    with family_authorization_transaction():
        locked_family = (
            Family.objects
            .select_for_update()
            .get(pk=family.pk)
        )

        if locked_family.status != FamilyStatus.ACTIVE:
            raise FamilyNotActiveError()

        has_active_membership = FamilyMembership.objects.filter(
            family=locked_family,
            user=actor,
            status=MembershipStatus.ACTIVE,
        ).exists()

        if not has_active_membership:
            raise FamilyAccessDeniedError()

        child = register_child(
            alias=alias,
            birth_date=birth_date,
            pin=pin,
        )

        child_membership = FamilyMembership(
            family=locked_family,
            user=child,
            status=MembershipStatus.ACTIVE,
        )
        child_membership.full_clean()
        child_membership.save()

        relationship = GuardianRelationship(
            family=locked_family,
            guardian=actor,
            child=child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
            created_by=actor,
        )
        relationship.full_clean()
        relationship.save()

    return child

def revoke_secondary_guardian(
    *,
    family: Family,
    child: User,
    relationship: GuardianRelationship,
    actor: User,
) -> GuardianRelationship:
    """
    Revoca una tutela SECONDARY activa.

    Solo el PRIMARY activo del mismo menor puede realizar la
    operación. Si el tutor revocado deja de poseer tutelas activas
    dentro de la Family, su membership también se marca REMOVED.
    """

    if (
        actor.user_type != UserType.ADULT
        or not actor.is_active
    ):
        raise FamilyAccessDeniedError()

    with family_authorization_transaction():
        locked_family = (
            Family.objects
            .select_for_update()
            .get(pk=family.pk)
        )

        if locked_family.status != FamilyStatus.ACTIVE:
            raise FamilyNotActiveError()

        actor_is_active_member = FamilyMembership.objects.filter(
            family=locked_family,
            user=actor,
            status=MembershipStatus.ACTIVE,
        ).exists()

        if not actor_is_active_member:
            raise FamilyAccessDeniedError()

        child_is_active_member = FamilyMembership.objects.filter(
            family=locked_family,
            user=child,
            status=MembershipStatus.ACTIVE,
            user__user_type=UserType.CHILD,
        ).exists()

        if not child_is_active_member:
            raise SecondaryGuardianRequiredError()

        actor_is_primary = GuardianRelationship.objects.filter(
            family=locked_family,
            guardian=actor,
            child=child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
        ).exists()

        if not actor_is_primary:
            raise PrimaryGuardianRequiredError()

        locked_relationship = (
            GuardianRelationship.objects
            .select_for_update()
            .get(pk=relationship.pk)
        )

        if (
            locked_relationship.family_id != locked_family.pk
            or locked_relationship.child_id != child.pk
            or locked_relationship.role != GuardianRole.SECONDARY
            or locked_relationship.status != RelationshipStatus.ACTIVE
        ):
            raise SecondaryGuardianRequiredError()

        target_membership = (
            FamilyMembership.objects
            .select_for_update()
            .filter(
                family=locked_family,
                user=locked_relationship.guardian,
                status=MembershipStatus.ACTIVE,
            )
            .first()
        )

        if target_membership is None:
            raise SecondaryGuardianRequiredError()

        # El procedimiento ordinario solo es válido si, tras retirar
        # la tutela objetivo, quedan dos adultos elegibles y un PRIMARY.
        require_ordinary_guardian_continuity(
            family_id=locked_family.pk,
            child_id=child.pk,
            departing_guardian_id=locked_relationship.guardian_id,
        )

        now = timezone.now()

        locked_relationship.status = RelationshipStatus.REVOKED
        locked_relationship.revoked_by = actor
        locked_relationship.revoked_at = now

        locked_relationship.full_clean()
        locked_relationship.save(
            update_fields=[
                "status",
                "revoked_by",
                "revoked_at",
                "updated_at",
            ]
        )

        has_other_active_guardianships = (
            GuardianRelationship.objects.filter(
                family=locked_family,
                guardian=locked_relationship.guardian,
                status=RelationshipStatus.ACTIVE,
            ).exists()
        )

        if not has_other_active_guardianships:
            target_membership.status = MembershipStatus.REMOVED
            target_membership.save(
                update_fields=[
                    "status",
                    "updated_at",
                ]
            )

    return locked_relationship

def transfer_primary_guardian(
    *,
    family: Family,
    child: User,
    target_relationship: GuardianRelationship,
    actor: User,
) -> GuardianRelationship:
    """
    Transfiere la tutela PRIMARY de un menor a uno de sus
    tutores SECONDARY activos.

    La operación modifica ambas relaciones dentro de una misma
    transacción y mantiene una única tutela PRIMARY activa.
    """

    if (
        actor.user_type != UserType.ADULT
        or not actor.is_active
    ):
        raise FamilyAccessDeniedError()

    with family_authorization_transaction():
        locked_family = (
            Family.objects
            .select_for_update()
            .get(pk=family.pk)
        )

        if locked_family.status != FamilyStatus.ACTIVE:
            raise FamilyNotActiveError()

        actor_is_active_member = FamilyMembership.objects.filter(
            family=locked_family,
            user=actor,
            status=MembershipStatus.ACTIVE,
        ).exists()

        if not actor_is_active_member:
            raise FamilyAccessDeniedError()

        child_is_active_member = FamilyMembership.objects.filter(
            family=locked_family,
            user=child,
            status=MembershipStatus.ACTIVE,
            user__user_type=UserType.CHILD,
        ).exists()

        if not child_is_active_member:
            raise PrimaryTransferTargetNotEligibleError()

        try:
            current_primary = (
                GuardianRelationship.objects
                .select_for_update()
                .get(
                    family=locked_family,
                    guardian=actor,
                    child=child,
                    role=GuardianRole.PRIMARY,
                    status=RelationshipStatus.ACTIVE,
                )
            )
        except GuardianRelationship.DoesNotExist:
            raise PrimaryGuardianRequiredError() from None

        try:
            target = (
                GuardianRelationship.objects
                .select_for_update()
                .select_related("guardian")
                .get(pk=target_relationship.pk)
            )
        except GuardianRelationship.DoesNotExist:
            raise PrimaryTransferTargetNotEligibleError() from None

        if (
            target.family_id != locked_family.pk
            or target.child_id != child.pk
            or target.role != GuardianRole.SECONDARY
            or target.status != RelationshipStatus.ACTIVE
        ):
            raise PrimaryTransferTargetNotEligibleError()

        if (
            target.guardian.user_type != UserType.ADULT
            or not target.guardian.is_active
        ):
            raise PrimaryTransferTargetNotEligibleError()

        target_has_active_membership = FamilyMembership.objects.filter(
            family=locked_family,
            user=target.guardian,
            status=MembershipStatus.ACTIVE,
        ).exists()

        if not target_has_active_membership:
            raise PrimaryTransferTargetNotEligibleError()

        current_primary.role = GuardianRole.SECONDARY
        current_primary.full_clean()
        current_primary.save(
            update_fields=[
                "role",
                "updated_at",
            ]
        )

        target.role = GuardianRole.PRIMARY
        target.full_clean()
        target.save(
            update_fields=[
                "role",
                "updated_at",
            ]
        )

    return target

def create_guardian_invitation(
    *,
    family: Family,
    child: User,
    actor: User,
    invitee_email: str,
) -> GuardianInvitation:
    """
    Crea una invitación para incorporar un tutor SECONDARY a un menor.

    Solo el PRIMARY activo del menor puede invitar. El destinatario
    debe ser una cuenta ADULT activa existente y no puede ser ya
    tutor activo del mismo menor.
    """

    if (
        actor.user_type != UserType.ADULT
        or not actor.is_active
    ):
        raise FamilyAccessDeniedError()

    normalized_email = (
        invitee_email.strip().lower()
        if isinstance(invitee_email, str)
        else ""
    )

    with family_authorization_transaction():
        locked_family = (
            Family.objects
            .select_for_update()
            .get(pk=family.pk)
        )

        if locked_family.status != FamilyStatus.ACTIVE:
            raise FamilyNotActiveError()

        actor_is_active_member = FamilyMembership.objects.filter(
            family=locked_family,
            user=actor,
            status=MembershipStatus.ACTIVE,
        ).exists()

        if not actor_is_active_member:
            raise FamilyAccessDeniedError()

        child_is_active_member = FamilyMembership.objects.filter(
            family=locked_family,
            user=child,
            status=MembershipStatus.ACTIVE,
            user__user_type=UserType.CHILD,
        ).exists()

        if not child_is_active_member:
            raise GuardianInvitationEligibilityError()

        actor_is_primary = GuardianRelationship.objects.filter(
            family=locked_family,
            guardian=actor,
            child=child,
            role=GuardianRole.PRIMARY,
            status=RelationshipStatus.ACTIVE,
        ).exists()

        if not actor_is_primary:
            raise PrimaryGuardianRequiredError()

        invitee = (
            User.objects
            .filter(email__iexact=normalized_email)
            .first()
        )

        if (
            invitee is None
            or invitee.user_type != UserType.ADULT
            or not invitee.is_active
            or invitee.pk == actor.pk
        ):
            raise GuardianInvitationEligibilityError()

        already_active_guardian = GuardianRelationship.objects.filter(
            family=locked_family,
            guardian=invitee,
            child=child,
            status=RelationshipStatus.ACTIVE,
        ).exists()

        if already_active_guardian:
            raise GuardianInvitationEligibilityError()

        now = timezone.now()

        GuardianInvitation.objects.filter(
            family=locked_family,
            child=child,
            invitee=invitee,
            status=InvitationStatus.PENDING,
            expires_at__lte=now,
        ).update(
            status=InvitationStatus.EXPIRED,
            resolved_at=now,
            updated_at=now,
        )

        pending_exists = GuardianInvitation.objects.filter(
            family=locked_family,
            child=child,
            invitee=invitee,
            status=InvitationStatus.PENDING,
        ).exists()

        if pending_exists:
            raise GuardianInvitationAlreadyPendingError()

        invitation = GuardianInvitation(
            family=locked_family,
            child=child,
            invited_by=actor,
            invitee=invitee,
            status=InvitationStatus.PENDING,
            expires_at=now + timedelta(days=7),
        )

        invitation.full_clean()
        invitation.save()

    return invitation

def accept_guardian_invitation(
    *,
    invitation: GuardianInvitation,
    actor: User,
) -> GuardianRelationship:
    """
    Acepta una invitación de tutor y crea una relación SECONDARY.

    Si el destinatario no era miembro de la Family, se crea su
    membership. Si había sido removido anteriormente, se reactiva.

    La expiración lazy se persiste aunque posteriormente se informe
    que la invitación ya expiró.
    """

    if (
        actor.user_type != UserType.ADULT
        or not actor.is_active
    ):
        raise GuardianInvitationRecipientRequiredError()

    outcome = None
    created_relationship = None

    with family_authorization_transaction():
        locked_family = (
            Family.objects
            .select_for_update()
            .get(pk=invitation.family_id)
        )

        locked_invitation = (
            GuardianInvitation.objects
            .select_for_update()
            .select_related(
                "child",
                "invitee",
                "invited_by",
            )
            .get(pk=invitation.pk)
        )

        if locked_invitation.invitee_id != actor.pk:
            outcome = "wrong_recipient"

        elif locked_invitation.status != InvitationStatus.PENDING:
            outcome = "not_pending"

        else:
            now = timezone.now()

            if locked_invitation.expires_at <= now:
                locked_invitation.status = InvitationStatus.EXPIRED
                locked_invitation.resolved_at = now
                locked_invitation.save(
                    update_fields=[
                        "status",
                        "resolved_at",
                        "updated_at",
                    ]
                )

                outcome = "expired"

            elif locked_family.status != FamilyStatus.ACTIVE:
                outcome = "conflict"

            else:
                child_is_active_member = FamilyMembership.objects.filter(
                    family=locked_family,
                    user=locked_invitation.child,
                    status=MembershipStatus.ACTIVE,
                    user__user_type=UserType.CHILD,
                ).exists()

                has_active_primary = GuardianRelationship.objects.filter(
                    family=locked_family,
                    child=locked_invitation.child,
                    role=GuardianRole.PRIMARY,
                    status=RelationshipStatus.ACTIVE,
                ).exists()

                already_active_guardian = (
                    GuardianRelationship.objects.filter(
                        family=locked_family,
                        guardian=actor,
                        child=locked_invitation.child,
                        status=RelationshipStatus.ACTIVE,
                    ).exists()
                )

                if (
                    not child_is_active_member
                    or not has_active_primary
                    or already_active_guardian
                ):
                    outcome = "conflict"

                else:
                    membership = (
                        FamilyMembership.objects
                        .select_for_update()
                        .filter(
                            family=locked_family,
                            user=actor,
                        )
                        .first()
                    )

                    if membership is None:
                        membership = FamilyMembership(
                            family=locked_family,
                            user=actor,
                            status=MembershipStatus.ACTIVE,
                        )
                        membership.full_clean()
                        membership.save()

                    elif membership.status == MembershipStatus.REMOVED:
                        membership.status = MembershipStatus.ACTIVE
                        membership.full_clean()
                        membership.save(
                            update_fields=[
                                "status",
                                "updated_at",
                            ]
                        )

                    created_relationship = GuardianRelationship(
                        family=locked_family,
                        guardian=actor,
                        child=locked_invitation.child,
                        role=GuardianRole.SECONDARY,
                        status=RelationshipStatus.ACTIVE,
                        created_by=locked_invitation.invited_by,
                    )
                    created_relationship.full_clean()
                    created_relationship.save()

                    # La aceptación de una nueva tutela puede resolver una gracia
                    # histórica, sin reiniciar ni ampliar sus siete días.
                    from .models import GuardianReplacementGrace, GuardianGraceStatus
                    from .extraordinary_services import refresh_guardian_grace_after_replacement
                    from modules.audit.services import record_audit_event
                    previous_grace = GuardianReplacementGrace.objects.filter(
                        child_id=locked_invitation.child_id,
                        family_id=locked_family.pk,
                        status=GuardianGraceStatus.ACTIVE,
                    ).first()
                    refreshed_grace = refresh_guardian_grace_after_replacement(
                        family_id=locked_family.pk,
                        child_id=locked_invitation.child_id,
                    )
                    if previous_grace and refreshed_grace.status != GuardianGraceStatus.ACTIVE:
                        record_audit_event(
                            operation_id=locked_invitation.pk,
                            actor_id=actor.pk,
                            event_type="family.guardian_replacement_grace_closed",
                            resource_type="guardian_replacement_grace",
                            resource_id=refreshed_grace.pk,
                            child_id=locked_invitation.child_id,
                            metadata={
                                "family_id": str(locked_family.pk),
                                "status": refreshed_grace.status,
                                "new_relationship_id": str(created_relationship.pk),
                            },
                        )

                    locked_invitation.status = InvitationStatus.ACCEPTED
                    locked_invitation.resolved_at = now
                    locked_invitation.full_clean()
                    locked_invitation.save(
                        update_fields=[
                            "status",
                            "resolved_at",
                            "updated_at",
                        ]
                    )

                    outcome = "accepted"

    if outcome == "accepted":
        return created_relationship

    if outcome == "wrong_recipient":
        raise GuardianInvitationRecipientRequiredError()

    if outcome == "not_pending":
        raise GuardianInvitationNotPendingError()

    if outcome == "expired":
        raise GuardianInvitationExpiredError()

    raise GuardianInvitationAcceptanceConflictError()

def reject_guardian_invitation(
    *,
    invitation: GuardianInvitation,
    actor: User,
) -> GuardianInvitation:
    """
    Permite al destinatario rechazar una invitación PENDING.

    Si la invitación ya venció, se persiste como EXPIRED antes
    de informar el resultado.
    """

    if (
        actor.user_type != UserType.ADULT
        or not actor.is_active
    ):
        raise GuardianInvitationRecipientRequiredError()

    outcome = None
    resolved_invitation = None

    with family_authorization_transaction():
        locked_family = (
            Family.objects
            .select_for_update()
            .get(pk=invitation.family_id)
        )

        locked_invitation = (
            GuardianInvitation.objects
            .select_for_update()
            .get(pk=invitation.pk)
        )

        if locked_invitation.invitee_id != actor.pk:
            outcome = "wrong_recipient"

        elif locked_invitation.status != InvitationStatus.PENDING:
            outcome = "not_pending"

        else:
            now = timezone.now()

            if locked_invitation.expires_at <= now:
                locked_invitation.status = InvitationStatus.EXPIRED
                locked_invitation.resolved_at = now
                locked_invitation.save(
                    update_fields=[
                        "status",
                        "resolved_at",
                        "updated_at",
                    ]
                )

                outcome = "expired"

            elif locked_family.status != FamilyStatus.ACTIVE:
                outcome = "conflict"

            else:
                locked_invitation.status = InvitationStatus.REJECTED
                locked_invitation.resolved_at = now

                locked_invitation.full_clean()
                locked_invitation.save(
                    update_fields=[
                        "status",
                        "resolved_at",
                        "updated_at",
                    ]
                )

                resolved_invitation = locked_invitation
                outcome = "rejected"

    if outcome == "rejected":
        return resolved_invitation

    if outcome == "wrong_recipient":
        raise GuardianInvitationRecipientRequiredError()

    if outcome == "not_pending":
        raise GuardianInvitationNotPendingError()

    if outcome == "expired":
        raise GuardianInvitationExpiredError()

    raise GuardianInvitationAcceptanceConflictError()

def cancel_guardian_invitation(
    *,
    invitation: GuardianInvitation,
    actor: User,
) -> GuardianInvitation:
    """
    Permite al PRIMARY actual del menor cancelar una invitación
    PENDING.

    La autoridad se calcula sobre el estado actual de la tutela,
    no a partir del invited_by histórico.
    """

    if (
        actor.user_type != UserType.ADULT
        or not actor.is_active
    ):
        raise FamilyAccessDeniedError()

    outcome = None
    resolved_invitation = None

    with family_authorization_transaction():
        locked_family = (
            Family.objects
            .select_for_update()
            .get(pk=invitation.family_id)
        )

        locked_invitation = (
            GuardianInvitation.objects
            .select_for_update()
            .select_related("child")
            .get(pk=invitation.pk)
        )

        if locked_family.status != FamilyStatus.ACTIVE:
            outcome = "conflict"

        else:
            actor_is_active_member = FamilyMembership.objects.filter(
                family=locked_family,
                user=actor,
                status=MembershipStatus.ACTIVE,
            ).exists()

            if not actor_is_active_member:
                outcome = "forbidden"

            else:
                actor_is_current_primary = (
                    GuardianRelationship.objects.filter(
                        family=locked_family,
                        guardian=actor,
                        child=locked_invitation.child,
                        role=GuardianRole.PRIMARY,
                        status=RelationshipStatus.ACTIVE,
                    ).exists()
                )

                if not actor_is_current_primary:
                    outcome = "not_primary"

                elif locked_invitation.status != InvitationStatus.PENDING:
                    outcome = "not_pending"

                else:
                    now = timezone.now()

                    if locked_invitation.expires_at <= now:
                        locked_invitation.status = InvitationStatus.EXPIRED
                        locked_invitation.resolved_at = now
                        locked_invitation.save(
                            update_fields=[
                                "status",
                                "resolved_at",
                                "updated_at",
                            ]
                        )

                        outcome = "expired"

                    else:
                        locked_invitation.status = InvitationStatus.CANCELLED
                        locked_invitation.resolved_at = now

                        locked_invitation.full_clean()
                        locked_invitation.save(
                            update_fields=[
                                "status",
                                "resolved_at",
                                "updated_at",
                            ]
                        )

                        resolved_invitation = locked_invitation
                        outcome = "cancelled"

    if outcome == "cancelled":
        return resolved_invitation

    if outcome == "forbidden":
        raise FamilyAccessDeniedError()

    if outcome == "not_primary":
        raise PrimaryGuardianRequiredError()

    if outcome == "not_pending":
        raise GuardianInvitationNotPendingError()

    if outcome == "expired":
        raise GuardianInvitationExpiredError()

    raise GuardianInvitationAcceptanceConflictError()