from django.db import migrations, models

PERMS = {'reset_student_password':'Redefinir senha de aluno', 'release_student':'Liberar aluno sem confirmação', 'toggle_student_active':'Ativar e bloquear aluno'}

def provision(apps, schema_editor):
    alias = schema_editor.connection.alias
    ct, _ = apps.get_model('contenttypes', 'ContentType').objects.using(alias).get_or_create(app_label='accounts', model='user')
    for code, name in PERMS.items():
        apps.get_model('auth','Permission').objects.using(alias).get_or_create(content_type=ct, codename=code, defaults={'name':name})

class Migration(migrations.Migration):
    dependencies = [('security','0003_auditevent'), ('accounts','0001_initial'), ('auth','0012_alter_user_first_name_max_length')]
    operations = [
        migrations.AddField(model_name='pendingemail',name='manual_released_at',field=models.DateTimeField(null=True,blank=True)),
        migrations.AddField(model_name='pendingemail',name='admin_blocked_at',field=models.DateTimeField(null=True,blank=True)),
        migrations.RunPython(provision),
    ]
