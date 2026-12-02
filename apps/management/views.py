from functools import wraps
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse, Http404
from django.shortcuts import render, redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods
from .forms import BrandingForm
from .models import Branding


def staff_only(view):
    @never_cache
    @login_required
    @wraps(view)
    def protected(request, *args, **kwargs):
        if not request.user.is_active or not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return protected


@staff_only
@require_GET
def dashboard(request):
    stats = None
    if request.user.has_perm('accounts.view_user'):
        stats = get_user_model().objects.aggregate(
            total=Count('pk'), active=Count('pk', filter=Q(is_active=True)),
            staff=Count('pk', filter=Q(is_staff=True)), inactive=Count('pk', filter=Q(is_active=False)),
        )
    return render(request, 'management/dashboard.html', {'stats': stats})


@staff_only
@require_GET
def users(request):
    if not request.user.has_perm('accounts.view_user'):
        raise PermissionDenied
    query = request.GET.get('q', '').strip()[:120]
    status = request.GET.get('status', '')
    qs = get_user_model().objects.only('email', 'first_name', 'last_name', 'is_active', 'is_staff', 'date_joined').order_by('-date_joined', '-pk')
    if query:
        qs = qs.filter(Q(email__icontains=query) | Q(first_name__icontains=query) | Q(last_name__icontains=query))
    if status == 'active':
        qs = qs.filter(is_active=True)
    elif status == 'inactive':
        qs = qs.filter(is_active=False)
    elif status == 'staff':
        qs = qs.filter(is_staff=True)
    page = Paginator(qs, 25).get_page(request.GET.get('page'))
    return render(request, 'management/users.html', {'page_obj': page, 'query': query, 'status': status})


@staff_only
@require_http_methods(['GET', 'POST'])
def appearance(request):
    if not request.user.is_superuser:
        raise PermissionDenied
    if request.method == 'POST':
        with transaction.atomic():
            instance, _ = Branding.objects.select_for_update().get_or_create(pk=1)
            form = BrandingForm(request.POST, request.FILES, instance=instance)
            if form.is_valid():
                brand = form.save(commit=False)
                if form.cleaned_data['clear_logo']:
                    brand.logo = None
                elif form.cleaned_data['logo_upload']:
                    brand.logo = form.cleaned_data['logo_upload']
                brand.save()
                messages.success(request, 'Identidade visual atualizada.')
                return redirect('management:appearance')
            # Não persistir um registro padrão em caso de formulário inválido.
            transaction.set_rollback(True)
    else:
        instance = Branding.objects.filter(pk=1).first() or Branding()
        form = BrandingForm(instance=instance)
    return render(request, 'management/appearance.html', {'form': form})


@never_cache
@require_GET
def logo(request):
    # O logotipo é um recurso público; não contém materiais de alunos.
    data = Branding.objects.filter(pk=1).values_list('logo', flat=True).first()
    if not data:
        raise Http404
    return HttpResponse(bytes(data), content_type='image/png', headers={'X-Content-Type-Options': 'nosniff'})
