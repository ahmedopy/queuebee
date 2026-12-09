from django.contrib import admin
from .models import Business, Service, Counter, SaaSPlan, Subscription, PlanFeaturePolicy


@admin.register(Business)
class BusinessAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "business_code", "owner")
    readonly_fields = ("business_code",)


admin.site.register(Service)
admin.site.register(Counter)
admin.site.register(SaaSPlan)
admin.site.register(Subscription)

admin.site.register(PlanFeaturePolicy)
