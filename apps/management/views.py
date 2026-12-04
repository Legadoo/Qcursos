from functools import wraps
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Exists, OuterRef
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
    User = get_user_model()
    qs = User.objects.only('email', 'first_name', 'last_name', 'is_active', 'is_staff', 'is_superuser', 'date_joined', 'last_login', 'password').annotate(
        has_groups=Exists(User.groups.through.objects.filter(user_id=OuterRef('pk'))),
        has_direct_permissions=Exists(User.user_permissions.through.objects.filter(user_id=OuterRef('pk'))),
    ).order_by('-date_joined', '-pk')
    if query:
        qs = qs.filter(Q(email__icontains=query) | Q(first_name__icontains=query) | Q(last_name__icontains=query))
    if status == 'active':
        qs = qs.filter(is_active=True)
    elif status == 'inactive':
        qs = qs.filter(is_active=False)
    elif status == 'staff':
        qs = qs.filter(is_staff=True)
    page = Paginator(qs, 25).get_page(request.GET.get('page'))
    from .admin_management import allowed, editable_admin
    from apps.security.models import PendingEmail
    can_create_admin = allowed(request.user, 'create')
    can_promote = allowed(request.user, 'promote')
    can_edit_admin = allowed(request.user, 'edit')
    page.object_list = list(page.object_list)
    from django.utils import timezone
    from apps.security.models import ActiveLogin
    from apps.security.presence import presence_state
    now = timezone.now()
    ids = [item.pk for item in page.object_list]
    seen = dict(ActiveLogin.objects.filter(user_id__in=ids).values_list('user_id','last_seen_at'))
    pending = {p.user_id:p for p in PendingEmail.objects.filter(user_id__in=[item.pk for item in page.object_list])}
    verified = {pk for pk,p in pending.items() if p.verified_at}
    from .student_controls import PERMS, available
    allowed_ops = [op for op,perm in PERMS.items() if request.user.has_perm(perm)]
    for item in page.object_list:
        state = pending.get(item.pk)
        item.email_state = ('Confirmado' if state and state.verified_at else 'Liberado manualmente' if state and state.manual_released_at else 'Não confirmado' if state else 'Sem registro de confirmação')
        item.blocked = bool(state and state.admin_blocked_at)
        item.last_seen = seen.get(item.pk)
        item.presence_state = presence_state(item, item.last_seen, now)
        item.student_ops = [op for op in allowed_ops if available(item,state,op)] if item.pk != request.user.pk and not item.is_staff and not item.is_superuser and not item.has_groups and not item.has_direct_permissions else []
        item.can_promote = (can_promote and item.pk != request.user.pk and item.is_active and not item.is_staff and not item.is_superuser and not item.has_groups and not item.has_direct_permissions and item.pk in verified and not item.blocked and item.has_usable_password())
        item.can_edit_admin = can_edit_admin and item.is_staff and editable_admin(request.user, item)
    return render(request, 'management/users.html', {'page_obj': page, 'query': query, 'status': status, 'can_create_admin': can_create_admin})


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


@staff_only
@require_GET
def user_details(request, pk):
    if not request.user.has_perm('accounts.view_user'):
        raise PermissionDenied
    from django.shortcuts import get_object_or_404
    from django.utils import timezone
    from apps.security.models import ActiveLogin, PendingEmail
    from apps.security.presence import presence_state
    from apps.courses.models import Enrollment
    target = get_object_or_404(get_user_model().objects.only('first_name','last_name','email','is_active','is_staff','is_superuser','date_joined','last_login'), pk=pk)
    state = PendingEmail.objects.filter(user_id=pk).first()
    target.blocked = bool(state and state.admin_blocked_at)
    seen = ActiveLogin.objects.filter(user_id=pk).values_list('last_seen_at', flat=True).first()
    now = timezone.now()
    can_view_enrollments = request.user.has_perm('courses.manage_courses')
    page = None
    active_count = None
    if can_view_enrollments:
        qs = Enrollment.objects.filter(user_id=pk).select_related('user','course','course__contest').defer('user__password','course__cover').order_by('-updated_at','-pk')
        page = Paginator(qs, 25).get_page(request.GET.get('page'))
        active_count = Enrollment.active().filter(user_id=pk).count()
    return render(request, 'management/user_details.html', {
        'target':target, 'last_seen':seen, 'presence':presence_state(target,seen,now),
        'checked_at':now, 'enrollments':page, 'can_view_enrollments':can_view_enrollments,
        'active_count':active_count,
    })
