from django.urls import path
from . import views
app_name='students'
urlpatterns=[
 path('cadastro/',views.signup,name='signup'),
 path('questoes/',views.question_hub,name='question_hub'),
 path('meus-cursos/<int:pk>/historico/',views.history,name='history'),
 path('meus-cursos/<int:pk>/assuntos/<int:topic_id>/concluir/',views.complete,name='complete'),
 path('meus-cursos/<int:pk>/assuntos/<int:topic_id>/assistir/<int:resource_id>/',views.watch,name='watch'),
 path('meus-cursos/<int:pk>/assuntos/<int:topic_id>/praticar/',views.start,name='start'),
 path('meus-cursos/<int:pk>/assuntos/<int:topic_id>/praticar/<int:practice_id>/',views.practice,name='practice'),
 path('meus-cursos/<int:pk>/assuntos/<int:topic_id>/praticar/<int:practice_id>/responder/',views.answer,name='answer'),
 path('meus-cursos/<int:pk>/assuntos/<int:topic_id>/praticar/<int:practice_id>/finalizar/',views.finish,name='finish'),
 path('meus-cursos/<int:pk>/assuntos/<int:topic_id>/praticar/<int:practice_id>/resposta/<int:answer_id>/',views.result,name='result'),
]
