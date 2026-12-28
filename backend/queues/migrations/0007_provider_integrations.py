from django.db import migrations, models
from django.conf import settings
import django.db.models.deletion
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies=[("queues","0006_appointment_change_consent"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.AddField(model_name="journeypayment",name="checkout_started",field=models.BooleanField(default=False)),
        migrations.CreateModel(name="PaymentGatewayReceipt",fields=[
            ("id",models.BigAutoField(primary_key=True,serialize=False,auto_created=True,verbose_name="ID")),
            ("event_id",models.CharField(max_length=128,unique=True)),
            ("transaction_id",models.CharField(max_length=128,unique=True)),
            ("amount",models.DecimalField(max_digits=12,decimal_places=2)),
            ("currency",models.CharField(max_length=3)),
            ("outcome",models.CharField(max_length=24)),
            ("refund_state",models.CharField(blank=True,max_length=12)),
            ("refund_event_id",models.CharField(max_length=128,null=True,unique=True)),
            ("refund_requested_by",models.ForeignKey(null=True,on_delete=django.db.models.deletion.PROTECT,to=settings.AUTH_USER_MODEL)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
            ("payment",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="gateway_receipts",to="queues.journeypayment")),
        ]),
        migrations.CreateModel(name="NotificationDelivery",fields=[
            ("id",models.BigAutoField(primary_key=True,serialize=False,auto_created=True,verbose_name="ID")),
            ("event_key",models.CharField(max_length=120,unique=True)),
            ("payload",models.JSONField(default=dict)),
            ("state",models.CharField(default="PENDING",max_length=12)),
            ("attempts",models.PositiveIntegerField(default=0)),
            ("next_attempt",models.DateTimeField(default=django.utils.timezone.now)),
            ("receipt",models.CharField(blank=True,max_length=128)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
            ("customer",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to="queues.verifiedcustomer")),
        ]),
        migrations.CreateModel(name="NotificationPreference",fields=[
            ("id",models.BigAutoField(primary_key=True,serialize=False,auto_created=True,verbose_name="ID")),
            ("enabled",models.BooleanField(default=False)),
            ("customer",models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,to="queues.verifiedcustomer")),
        ]),
    ]
