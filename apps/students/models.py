from django.db import models
from apps.courses.models import Enrollment
from apps.library.models import Topic, Question

class TopicProgress(models.Model):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name='topic_progress')
    topic = models.ForeignKey(Topic, on_delete=models.CASCADE)
    completed = models.BooleanField(default=False)
    visited_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['enrollment','topic'],name='students_unique_progress')]
        indexes = [models.Index(fields=['enrollment','-visited_at'],name='students_recent_topic_idx')]

class Practice(models.Model):
    enrollment = models.ForeignKey(Enrollment,on_delete=models.CASCADE,related_name='practices')
    topic = models.ForeignKey(Topic,on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True,blank=True)
    class Meta:
        ordering = ['-created_at','-pk']
        constraints = [models.UniqueConstraint(fields=['enrollment','topic'],condition=models.Q(finished_at__isnull=True),name='students_one_open_practice')]

class Answer(models.Model):
    practice = models.ForeignKey(Practice,on_delete=models.CASCADE,related_name='answers')
    question = models.ForeignKey(Question,on_delete=models.SET_NULL,null=True,blank=True)
    question_key = models.PositiveBigIntegerField()
    statement = models.TextField()
    alternatives = models.JSONField()
    selected_index = models.PositiveSmallIntegerField()
    correct_index = models.PositiveSmallIntegerField()
    explanation = models.TextField()
    is_correct = models.BooleanField()
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['-created_at','-pk']
        constraints = [models.UniqueConstraint(fields=['practice','question_key'],name='students_answer_once')]
