from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from apps.core import views

admin.site.site_header = "QCurso"
admin.site.site_title = "QCurso Admin"
admin.site.index_title = "Central administrativa"

# QCURSO 13F1: technical admin restriction
from apps.management.technical_admin import restrict_technical_admin
restrict_technical_admin(admin.site)

urlpatterns = [
    path("", include("apps.courses.urls")),
    path("", include("apps.students.urls")),
    path("", include("apps.payments.urls")),
    path("conta/seguranca/", include("apps.security.account_urls")),
    path("gestao/biblioteca/", include("apps.library.urls")),
    path("gestao/", include("apps.management.urls")),

    path(
        "",
        views.home,
        name="home"
    ),

    path(
        "conta/",
        views.account,
        name="account"
    ),

    path(
        "entrar/",
        auth_views.LoginView.as_view(
            template_name="accounts/login.html",
            redirect_authenticated_user=True,
        ),
        name="login"
    ),

    path(
        "sair/",
        auth_views.LogoutView.as_view(),
        name="logout"
    ),

    path(
        "admin/",
        admin.site.urls
    ),

]
# QCurso 13E - private admin badge photo
from django.urls import path as _badge_path
from apps.management import admin_badge as _admin_badge
urlpatterns += [
    _badge_path('conta/cracha/foto/', _admin_badge.badge_photo, name='qcurso_admin_badge_photo'),
    _badge_path('conta/cracha/atualizar/', _admin_badge.badge_upload, name='qcurso_admin_badge_upload'),
]

# QCurso 13F5 - authenticated presence
from apps.security.presence import heartbeat as _qcurso_heartbeat
urlpatterns += [path('conta/presenca/', _qcurso_heartbeat, name='qcurso_presence')]
