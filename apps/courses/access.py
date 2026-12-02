"""Central authorization: always scope a topic to the purchased course."""
from django.shortcuts import get_object_or_404
from django.http import Http404
from .models import Enrollment, CourseTopic
from apps.library.models import Topic

def enrollment_for(user, course_id):
    if not user.is_authenticated or not user.is_active: raise Http404
    return get_object_or_404(Enrollment.active().select_related('course','course__contest').defer('course__cover'), user_id=user.pk, course_id=course_id)

def topic_for(user, course_id, topic_id):
    enrollment=enrollment_for(user,course_id)
    link=get_object_or_404(CourseTopic.objects.select_related('topic','topic__subject','topic__parent'),course_id=course_id,topic_id=topic_id,topic__status=Topic.Status.PUBLISHED)
    return enrollment,link.topic
