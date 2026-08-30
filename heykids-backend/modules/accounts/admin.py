from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.core.exceptions import PermissionDenied

from .admin_forms import (
    AdminAdultCreationForm,
    AdminUserChangeForm,
)
from .models import (
    ChildCredential,
    ChildProfile,
    User,
    UserType,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    add_form = AdminAdultCreationForm
    form = AdminUserChangeForm

    list_display = (
        "alias",
        "email",
        "user_type",
        "is_active",
        "is_staff",
    )

    list_filter = (
        "user_type",
        "is_active",
        "is_staff",
        "is_superuser",
    )

    search_fields = (
        "alias",
        "email",
    )

    ordering = ("alias",)

    filter_horizontal = (
        "groups",
        "user_permissions",
    )

    fieldsets = (
        (
            None,
            {
                "fields": (
                    "email",
                    "alias",
                    "password",
                )
            },
        ),
        (
            "Tipo y estado",
            {
                "fields": (
                    "user_type",
                    "is_active",
                )
            },
        ),
        (
            "Permisos",
            {
                "fields": (
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        (
            "Fechas",
            {
                "fields": (
                    "last_login",
                    "date_joined",
                    "updated_at",
                )
            },
        ),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "alias",
                    "password1",
                    "password2",
                ),
            },
        ),
    )

    readonly_fields = (
        "user_type",
        "last_login",
        "date_joined",
        "updated_at",
    )

    def user_change_password(
        self,
        request,
        id,
        form_url="",
    ):
        user = self.get_object(
            request,
            id,
        )

        if (
            user is not None
            and user.user_type == UserType.CHILD
        ):
            raise PermissionDenied

        return super().user_change_password(
            request,
            id,
            form_url,
        )

    def has_delete_permission(self, request, obj=None):
        # El ciclo de vida de cuentas debe manejarse mediante
        # activación/desactivación, no hard deletes desde el admin.
        return False


@admin.register(ChildProfile)
class ChildProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "birth_date",
        "created_at",
    )

    search_fields = (
        "user__alias",
    )

    readonly_fields = (
        "user",
        "created_at",
        "updated_at",
    )

    fields = (
        "user",
        "birth_date",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        # Los perfiles nacen mediante register_child().
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ChildCredential)
class ChildCredentialAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "failed_attempts",
        "locked",
        "locked_until",
        "pin_changed_at",
    )

    search_fields = (
        "user__alias",
    )

    fields = (
        "user",
        "failed_attempts",
        "locked_until",
        "pin_changed_at",
        "created_at",
        "updated_at",
    )

    readonly_fields = fields

    @admin.display(
        boolean=True,
        description="Bloqueado",
    )
    def locked(self, obj):
        return obj.is_locked

    def has_add_permission(self, request):
        # Las credenciales nacen mediante register_child().
        return False

    def has_delete_permission(self, request, obj=None):
        return False
