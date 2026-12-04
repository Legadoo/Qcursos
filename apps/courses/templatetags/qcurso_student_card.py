from django import template
from apps.courses.models import Enrollment

register = template.Library()

@register.inclusion_tag('core/student_reflective_card.html', takes_context=True)
def qcurso_student_card(context):
    request = context.get('request')
    user = getattr(request, 'user', None)
    if user is None:
        user = context.get('user')
    if not user or not user.is_authenticated or not user.is_active:
        return {'show_card': False}
    enrollments = list(Enrollment.active().filter(user_id=user.pk)
        .order_by('expires_at', 'pk').values('pk', 'course__title', 'expires_at'))
    return {'show_card': True, 'student_name': user.get_full_name().strip() or user.get_username(),
            'student_email': user.email, 'active_enrollments': enrollments,
            'active_count': len(enrollments)}
