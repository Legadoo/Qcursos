"""The Django technical admin is reserved for active superusers."""
from django.contrib.admin.forms import AdminAuthenticationForm


def technical_permission(request):
    user = request.user
    return bool(user.is_authenticated and user.is_active and user.is_staff and user.is_superuser)


class SuperuserLoginForm(AdminAuthenticationForm):
    def confirm_login_allowed(self, user):
        if not (user.is_active and user.is_staff and user.is_superuser):
            raise self.get_invalid_login_error()
        super().confirm_login_allowed(user)


def restrict_technical_admin(site):
    site.has_permission = technical_permission
    site.login_form = SuperuserLoginForm
