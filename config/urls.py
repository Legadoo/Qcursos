from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from apps.core import views

admin.site.site_header = "QCurso"
admin.site.site_title = "QCurso Admin"
admin.site.index_title = "Central administrativa"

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