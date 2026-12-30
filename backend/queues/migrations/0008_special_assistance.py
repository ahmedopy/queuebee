from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("queues", "0007_provider_integrations")]
    operations = [
        migrations.AddField(model_name="customerjourney", name="special_assistance", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="appointment", name="special_assistance", field=models.BooleanField(default=False)),
    ]
