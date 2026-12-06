from django.contrib import admin
from .models import Ticket, TicketEvent


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("display_token", "business", "service", "status", "counter", "created_at")
    readonly_fields = tuple(f.name for f in Ticket._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
    list_filter = ("status", "queue_date")


@admin.register(TicketEvent)
class TicketEventAdmin(admin.ModelAdmin):
    list_display = ("ticket", "from_status", "to_status", "reason", "created_at")
    readonly_fields = tuple(f.name for f in TicketEvent._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
