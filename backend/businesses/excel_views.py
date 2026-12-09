import base64,binascii
from django.db import transaction
from django.http import HttpResponse
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from .configuration_views import ConfigurationView
from .configuration_serializers import StrictSerializer
from .setup_views import lock,parse
from .bulk_setup import COLUMNS,read_csv,execute_import
from .excel import workbook_bytes,workbook_to_csv
from accounts.permissions import resolve_access,require_owner

class ExcelInput(StrictSerializer):
    workbook=serializers.CharField(max_length=2_400_000,trim_whitespace=False)
    apply=serializers.BooleanField(default=False)

class ExcelTemplate(ConfigurationView):
    def get(self,request):
        access=resolve_access(request)
        require_owner(access)
        from .models import Business
        from .entitlements import require_feature
        require_feature(Business.objects.get(pk=access.business_id),"bulk_import")
        data=workbook_bytes({name:[columns] for name,columns in COLUMNS.items()})
        r=HttpResponse(data,content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        r["Content-Disposition"]='attachment; filename="queuebee-import-template.xlsx"'
        return r

class ExcelImport(ConfigurationView):
    @transaction.atomic
    def post(self,request):
        b,_=lock(request,"branches",owner=True)
        from .entitlements import require_feature
        require_feature(b,"bulk_import")
        d=parse(ExcelInput,request)
        try: raw=base64.b64decode(d["workbook"],validate=True)
        except (ValueError,binascii.Error): raise ValidationError("Invalid workbook encoding.")
        return execute_import(request,b,read_csv(workbook_to_csv(raw)),d["apply"])
