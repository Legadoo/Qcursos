from django.shortcuts import render
from django.contrib.auth.decorators import login_required


def home(request):
    from apps.courses.views import catalog_query
    return render(request, "core/home.html", {"featured_courses": catalog_query().order_by('-created_at', '-pk')[:8]})


@login_required
def account(request):
    return render(
        request,
        "core/account.html"
    )