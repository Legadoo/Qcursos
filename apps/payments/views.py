from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Sum, Q
from django.http import HttpResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from django.utils import timezone
from apps.courses.models import Course, Enrollment
from apps.library.models import Topic
from apps.management.views import staff_only
from .models import Order
from . import gateway, service

@never_cache
@login_required
@require_http_methods(['GET','POST'])
def checkout(request,pk):
    course=get_object_or_404(Course.objects.defer('cover'),pk=pk,status=Course.Status.PUBLISHED)
    if not request.user.is_active or not course.curriculum.filter(topic__status=Topic.Status.PUBLISHED).exists(): raise Http404
    error=''
    try: config=gateway.Config.load()
    except gateway.GatewayError as exc: config=None; error=str(exc)
    if request.method=='POST' and config:
        try:
            with transaction.atomic():
                course=get_object_or_404(Course.objects.select_for_update().defer('cover'),pk=pk,status=Course.Status.PUBLISHED)
                if not course.curriculum.filter(topic__status=Topic.Status.PUBLISHED).exists(): raise Http404
                if Enrollment.objects.filter(user=request.user,course=course,revoked_at__isnull=True,expires_at__gt=timezone.now()).exists():
                    messages.info(request,'Já existe matrícula válida ou agendada.'); return redirect('courses:detail',pk=pk)
                if Order.objects.filter(user=request.user,course=course,status=Order.Status.REVIEW,live=config.live).exists(): raise gateway.GatewayError('Existe um pedido em revisão. Consulte a administração.')
                order=Order.objects.filter(user=request.user,course=course,status=Order.Status.OPEN,live=config.live).first()
                if not order:
                    if course.price<=0: raise gateway.GatewayError('Preparatório gratuito: solicite matrícula à administração.')
                    order=Order.objects.create(user=request.user,course=course,title=course.title,amount=course.price,access_days=course.access_days,live=config.live,collector_id=config.collector)
                if order.live!=config.live or order.collector_id!=config.collector: raise gateway.GatewayError('Pedido de outro ambiente; consulte a administração.')
                if order.checkout_url: return redirect(order.checkout_url)
                order.preference_id,order.checkout_url=gateway.preference(config,order)
                order.save(update_fields=['preference_id','checkout_url','updated_at'])
                return redirect(order.checkout_url)
        except gateway.GatewayError as exc: error=str(exc)
    existing=Order.objects.filter(user=request.user,course=course,status=Order.Status.OPEN,live=config.live).first() if config else None
    return render(request,'payments/checkout.html',dict(course=course,existing=existing,enabled=bool(config),error=error,live=config.live if config else False))

@never_cache
@login_required
@require_GET
def history(request):
    qs=Order.objects.filter(user=request.user).select_related('course').defer('course__cover')
    return render(request,'payments/history.html',{'page_obj':Paginator(qs,25).get_page(request.GET.get('page'))})

@never_cache
@login_required
@require_GET
def receipt(request,reference):
    order=get_object_or_404(Order,reference=reference,user=request.user)
    # Query string from checkout is deliberately ignored.
    return render(request,'payments/receipt.html',{'order':order})

@csrf_exempt
@require_POST
def webhook(request):
    try: config=gateway.Config.load()
    except gateway.GatewayError: return HttpResponse(status=503)
    pid=request.GET.get('data.id','')
    if request.GET.get('type')!='payment' or not gateway.valid_signature(config.secret,pid,request.headers.get('x-request-id',''),request.headers.get('x-signature','')):
        return HttpResponse(status=401)
    try:
        data=gateway.payment(config,pid)
        service.reconcile(config,pid,data)
    except gateway.GatewayError: return HttpResponse(status=503)
    return HttpResponse(status=200)

@staff_only
@require_GET
def finance(request):
    if not request.user.has_perm('payments.manage_payments'): raise PermissionDenied
    qs=Order.objects.select_related('user').defer('user__password').prefetch_related('transactions')
    stats=Order.objects.filter(live=True,status=Order.Status.PAID).aggregate(total=Sum('amount'))
    status=request.GET.get('status','')
    if status in Order.Status.values: qs=qs.filter(status=status)
    return render(request,'payments/finance.html',dict(page_obj=Paginator(qs,25).get_page(request.GET.get('page')),stats=stats,status=status,choices=Order.Status.choices))

@staff_only
@require_POST
def refresh(request,reference):
    if not request.user.has_perm('payments.manage_payments'): raise PermissionDenied
    order=get_object_or_404(Order,reference=reference)
    pid=request.POST.get('payment_id','').strip()
    try:
        config=gateway.Config.load()
        data=gateway.payment(config,pid)
        if str(data.get('external_reference'))!=str(order.reference): raise gateway.GatewayError('Pagamento não pertence ao pedido.')
        service.reconcile(config,pid,data)
        messages.success(request,'Pagamento consultado na API e reconciliado.')
    except gateway.GatewayError as exc: messages.error(request,str(exc))
    return redirect('payments:finance')
