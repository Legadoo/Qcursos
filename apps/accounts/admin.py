from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User
from .forms import AccountCreationForm, AccountChangeForm


@admin.register(User)
class AccountAdmin(UserAdmin):

    add_form = AccountCreationForm
    form = AccountChangeForm
    model = User

    ordering = ("email",)

    list_display = (
        "email",
        "first_name",
        "last_name",
        "is_staff",
        "is_active",
    )

    search_fields = (
        "email",
        "first_name",
        "last_name",
    )

    readonly_fields = (
        "public_id",
        "last_login",
        "date_joined",
    )

    fieldsets = (
        (None, {
            "fields": ("email", "password")
        }),
        ("Dados pessoais", {
            "fields": (
                "public_id",
                "first_name",
                "last_name",
            )
        }),
        ("Permissoes", {
            "fields": (
                "is_active",
                "is_staff",
                "is_superuser",
                "groups",
                "user_permissions",
            )
        }),
        ("Historico", {
            "fields": (
                "last_login",
                "date_joined",
            )
        }),
    )

    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": (
                "email",
                "first_name",
                "last_name",
                "password1",
                "password2",
            ),
        }),
    )