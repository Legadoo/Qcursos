from django.urls import path
from . import views, question_views
app_name = 'library'
urlpatterns = [
    path('', views.index, name='index'),
    path('disciplinas/', views.subjects, name='subjects'),
    path('disciplinas/nova/', views.subject_edit, name='subject_create'),
    path('disciplinas/<int:pk>/editar/', views.subject_edit, name='subject_edit'),
    path('assuntos/novo/', views.topic_create, name='topic_create'),
    path('assuntos/<int:pk>/', views.topic_detail, name='topic'),
    path('assuntos/<int:pk>/editar/', views.topic_edit, name='topic_edit'),
    path('assuntos/<int:pk>/situacao/', views.change_status, name='status'),
    path('assuntos/<int:pk>/pdf/<int:resource_id>/arquivo/', views.pdf_download, name='pdf_download'),
    path('assuntos/<int:pk>/pdf/<int:resource_id>/pagina/<int:number>/', views.pdf_page, name='pdf_page'),
    path('assuntos/<int:pk>/questoes/', question_views.question_list, name='questions'),
    path('assuntos/<int:pk>/questoes/nova/', question_views.question_edit, name='question_create'),
    path('assuntos/<int:pk>/questoes/importar/', question_views.question_import, name='question_import'),
    path('assuntos/<int:pk>/questoes/<int:question_id>/editar/', question_views.question_edit, name='question_edit'),
    path('assuntos/<int:pk>/questoes/<int:question_id>/remover/', question_views.question_delete, name='question_delete'),
    path('assuntos/<int:pk>/questoes/<int:question_id>/resolver/', question_views.question_preview, name='question_preview'),
    path('assuntos/<int:pk>/<str:kind>/novo/', views.resource_edit, name='resource_create'),
    path('assuntos/<int:pk>/<str:kind>/<int:resource_id>/editar/', views.resource_edit, name='resource_edit'),
    path('assuntos/<int:pk>/<str:kind>/<int:resource_id>/remover/', views.resource_delete, name='resource_delete'),
]

# QCURSO 13G1
from apps.management import draft_deletion as _draft_deletion
urlpatterns += [
    path('assuntos/<int:pk>/excluir/', _draft_deletion.topic_delete, name='topic_delete'),
    path('disciplinas/<int:pk>/excluir/', _draft_deletion.subject_delete, name='subject_delete'),
]
