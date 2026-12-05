from django.urls import path
from . import views
from apps.students import views as student_views
app_name='courses'
urlpatterns=[
 path('gestao/concursos/',views.index,name='index'),
 path('gestao/concursos/orgaos/',views.contests,name='contests'),
 path('gestao/concursos/orgaos/novo/',views.contest_edit,name='contest_create'),
 path('gestao/concursos/orgaos/<int:pk>/editar/',views.contest_edit,name='contest_edit'),
 path('gestao/concursos/novo/',views.course_edit,name='create'),
 path('gestao/concursos/<int:pk>/',views.edit_detail,name='edit_detail'),
 path('gestao/concursos/<int:pk>/editar/',views.course_edit,name='edit'),
 path('gestao/concursos/<int:pk>/edital/',views.curriculum,name='curriculum'),
 path('gestao/concursos/<int:pk>/situacao/',views.status,name='status'),
 path('gestao/concursos/<int:pk>/matriculas/',views.enrollments,name='enrollments'),
 path('gestao/concursos/<int:pk>/matriculas/<int:enrollment_id>/revogar/',views.revoke,name='revoke'),
 path('concursos/',views.catalog,name='catalog'),
 path('concursos/<int:pk>/',views.detail,name='detail'),
 path('concursos/<int:pk>/capa/',views.cover,name='cover'),
 path('meus-cursos/',student_views.mine,name='mine'),
 path('meus-cursos/<int:pk>/',student_views.study,name='study'),
 path('meus-cursos/<int:pk>/assuntos/<int:topic_id>/',student_views.topic,name='topic'),
 path('meus-cursos/<int:pk>/assuntos/<int:topic_id>/video/<int:resource_id>/',views.video,name='video'),
 path('meus-cursos/<int:pk>/assuntos/<int:topic_id>/pdf/<int:resource_id>/',views.reader,name='reader'),
 path('meus-cursos/<int:pk>/assuntos/<int:topic_id>/pdf/<int:resource_id>/pagina/<int:number>/',views.pdf_page,name='pdf_page'),
]

# QCURSO 13G1
from apps.management import draft_deletion as _draft_deletion
urlpatterns += [
    path('gestao/concursos/<int:pk>/excluir/', _draft_deletion.course_delete, name='course_delete'),
    path('gestao/concursos/orgaos/<int:pk>/excluir/', _draft_deletion.contest_delete, name='contest_delete'),
]
