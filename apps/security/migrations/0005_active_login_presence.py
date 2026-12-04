from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('security','0004_student_controls')]
    operations = [migrations.AddField(model_name='activelogin', name='last_seen_at', field=models.DateTimeField(null=True, blank=True))]
