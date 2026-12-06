from django.core.management.base import BaseCommand
from businesses.models import SaaSPlan

PLANS = {
    "STARTER": ("Starter", 1, 2, 3),
    "BUSINESS": ("Business", 3, 10, 15),
    "ENTERPRISE": ("Enterprise", 10, 50, 100),
}


class Command(BaseCommand):
    help = "Seed the 3 finalized QueueBee SaaS plans (idempotent)."

    def handle(self, *args, **options):
        for code, (name, branches, counters, members) in PLANS.items():
            _, created = SaaSPlan.objects.update_or_create(code=code, defaults={
                "name": name, "max_branches": branches, "max_counters": counters,
                "max_members": members, "is_active": True})
            self.stdout.write(f"{code}: {'created' if created else 'updated'}")
