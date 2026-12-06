from accounts.permissions import authorized_membership
from accounts.models import Membership


def owner_only(request, business_id):
    return authorized_membership(request, business_id, roles=[Membership.Role.OWNER])


def owner_or_manager(request, business_id):
    return authorized_membership(request, business_id,
                                 roles=[Membership.Role.OWNER, Membership.Role.MANAGER])
