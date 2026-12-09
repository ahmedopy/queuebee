"""Explicit service-specific resource requirements, scoped to one branch."""
from .models import OfferingResourceRequirement, OperationalResource, CounterResource

def required_ids(counter, offering_id):
    return set(CounterResource.objects.filter(profile__counter=counter).values_list("resource_id", flat=True)) | set(
        OfferingResourceRequirement.objects.filter(offering_id=offering_id).values_list("resource_id", flat=True))

def requirements_for_shift(counter, offering_ids):
    ids = set(CounterResource.objects.filter(profile__counter=counter).values_list("resource_id", flat=True))
    ids.update(OfferingResourceRequirement.objects.filter(offering_id__in=offering_ids).values_list("resource_id", flat=True))
    return list(OperationalResource.objects.filter(pk__in=ids).order_by("pk"))

def resources_match(counter, offering_id, resources):
    return (all(r.is_active and r.branch_id == counter.branch_id for r in resources)
            and required_ids(counter, offering_id) <= {r.pk for r in resources})
