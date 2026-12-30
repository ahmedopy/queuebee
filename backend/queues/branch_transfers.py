"""Consent-based branch transfer. All mutations serialize on Business.

The original ticket remains live until the replacement is successfully admitted.
Completed service stages are never rewritten. Promotional journeys are blocked
until cross-branch promotion/refund rules are approved.
"""
from django.db import transaction
from django.utils import timezone
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError, PermissionDenied, APIException
from businesses.models import Branch, BranchService, BranchLifecycle
from businesses.catalog_views import branch_profile_data
from .models import CustomerJourney, BranchTransferProposal, Ticket, StaffChangeProposal
from .services import fail, add_event
from .journey_domain import candidates, check_admission, money, activate, next_stage

def transfer_snapshot(j, target):
    if target.business_id!=j.business_id or target.pk==j.branch_id:
        raise ValidationError("Choose another branch in the same business.")
    if j.state not in ("ACTIVE","BLOCKED"):
        fail("INVALID_TRANSITION","Only open journeys may be transferred.")
    from .models import Appointment
    if Appointment.objects.filter(journey=j).exists():
        fail("APPOINTMENT_TRANSFER_UNAVAILABLE","Resolve reserved appointments through their reservation workflow.")
    if j.admission_channel=="remote":
        fail("REMOTE_TRANSFER_UNAVAILABLE","Remote arrival and transfer policy is not configured.")
    if j.price_snapshot.get("package_id") or j.price_snapshot.get("bonus","0.00")!="0.00":
        fail("PROMOTIONAL_TRANSFER_UNAVAILABLE","Promotional journey transfer policy is not configured.")
    if CustomerJourney.objects.filter(branch=target,browser_session_id=j.browser_session_id,state__in=["ACTIVE","BLOCKED"]).exclude(pk=j.pk).exists() or Ticket.objects.filter(branch=target,browser_session_id=j.browser_session_id,status__in=Ticket.ACTIVE_STATUSES).exists():
        fail("ACTIVE_JOURNEY_EXISTS","A ticket already exists at the destination.")
    active=None
    entries=[]
    for stage in j.stages.select_related("ticket","offering__service").order_by("position"):
        if stage.skipped or (stage.ticket_id and stage.ticket.status=="COMPLETED"):
            continue
        if stage.ticket_id:
            if stage.ticket.status not in ("WAITING","HOLD") or active is not None:
                fail("INVALID_TRANSITION","A called or serving customer cannot transfer.")
            active=stage.ticket
        offering=BranchService.objects.filter(branch=target,service_id=stage.offering.service_id,service__business_id=j.business_id,is_active=True,service__is_active=True).select_related("branch__business","service").first()
        if offering is None:
            fail("SERVICE_UNAVAILABLE","Destination does not offer all remaining services.")
        check_admission(offering)
        if not candidates(offering,special_assistance=j.special_assistance):
            fail("STAFF_UNAVAILABLE","No eligible working staff at the destination.")
        profile=branch_profile_data(offering)["effective"]
        if profile["price"] is None or str(profile["price"])!=money(stage.price) or profile["duration_minutes"]!=stage.duration_minutes:
            fail("TRANSFER_PRICE_CHANGED","Destination price or duration differs. Keep the original visit.")
        entries.append({"stage_id":stage.pk,"position":stage.position,"from_offering_id":stage.offering_id,
            "to_offering_id":offering.pk,"from_staff_id":stage.assigned_staff_id or stage.preferred_staff_id,
            "ticket_id":stage.ticket_id,"ticket_status":stage.ticket.status if stage.ticket_id else None,
            "service_name":stage.offering.service.name,"price":money(stage.price),"duration_minutes":stage.duration_minutes})
    if not entries or (j.state=="ACTIVE" and not active) or (j.state=="BLOCKED" and active):
        fail("INVALID_TRANSITION","Journey state changed.")
    return {"source_branch_id":j.branch_id,"destination_branch_id":target.pk,"state":j.state,"entries":entries,"source_ticket_id":active.pk if active else None}

def make_proposal(j, target, actor, reason):
    if j.branch_transfers.filter(state="PENDING").exists():
        fail("PROPOSAL_EXISTS","A transfer already awaits the customer's decision.")
    snap=transfer_snapshot(j,target)
    return BranchTransferProposal.objects.create(journey=j,source=j.branch,destination=target,created_by=actor,
        reason=reason,snapshot=snap,source_ticket_id=snap["source_ticket_id"])

def decide_proposal(j, proposal, accept):
    if proposal.state!="PENDING":
        fail("STALE_PROPOSAL","Transfer already decided.")
    if accept:
        from accounts.models import Membership
        from accounts.permissions import resolve_member_access,can_access_branch,has_permission,RBACDenied
        member=Membership.objects.filter(business_id=j.business_id,user_id=proposal.created_by_id,is_active=True,user__is_active=True).first()
        try:
            access=resolve_member_access(member) if member else None
        except RBACDenied:
            access=None
        if not access or not (access.is_owner or access.role_code=="MANAGER") or not has_permission(access,"queue","edit") or not all(can_access_branch(access,pk) for pk in (proposal.source_id,proposal.destination_id)):
            fail("STALE_PROPOSAL","The manager's transfer authorization changed.")
        if transfer_snapshot(j,proposal.destination)!=proposal.snapshot:
            fail("STALE_PROPOSAL","Journey or destination changed. Keep the original visit.")
        source_ticket=proposal.source_ticket
        for entry in proposal.snapshot["entries"]:
            stage=j.stages.select_for_update().get(pk=entry["stage_id"])
            # Preserve the original ticket via the transfer record before detaching it.
            stage.ticket=None
            stage.offering_id=entry["to_offering_id"]
            stage.assigned_staff=None
            stage.preferred_staff=None
            stage.save(update_fields=["ticket","offering","assigned_staff","preferred_staff"])
            stage.staff_proposals.filter(state="PENDING").update(state="STALE",decided_at=timezone.now())
        if source_ticket:
            previous=source_ticket.status
            source_ticket.status="CANCELLED"
            source_ticket.closed_at=timezone.now()
            source_ticket.save(update_fields=["status","closed_at"])
            add_event(source_ticket,previous,"CANCELLED",actor=proposal.created_by,reason="BRANCH_TRANSFERRED")
        j.branch=proposal.destination
        j.save(update_fields=["branch","updated_at"])
        stage=next_stage(j)
        if not stage:
            fail("INVALID_TRANSITION","No remaining services.")
        # The whole transaction rolls back, including original cancellation, if this fails.
        proposal.replacement_ticket=activate(stage)
    proposal.state="ACCEPTED" if accept else "DECLINED"
    proposal.decided_at=timezone.now()
    proposal.save(update_fields=["state","decided_at","replacement_ticket"])

def public_transfers(j):
    return [{"id":p.pk,"destination_branch_id":p.destination_id,"destination_name":p.destination.name,
        "remaining_services":[{"position":e["position"],"name":e["service_name"],"price":e["price"],"duration_minutes":e["duration_minutes"]} for e in p.snapshot["entries"]],
        "staff_reassignment":any(e["from_staff_id"] for e in p.snapshot["entries"]),
        "price_unchanged":True} for p in j.branch_transfers.filter(state="PENDING").select_related("destination")]
