from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[("businesses","0008_templates_service_resources")]
    operations=[migrations.AddField(model_name="counter",name="archived_at",field=models.DateTimeField(null=True,blank=True))]
