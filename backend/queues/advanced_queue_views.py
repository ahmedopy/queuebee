"""Additional manager operations; reuse the existing queue permission and locking rules."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied,ValidationError,APIException
from accounts.permissions import require_branch
from businesses.models import Branch
from businesses.configuration_serializers import StrictSerializer
from .models import CustomerJourney, BranchTransferProposal
from .services import lock_queue_configuration,fail
from .rbac_access import PrivateQueueMixin,get_queue_scope,require_target_branch,scoped_ticket_queryset
from .journey_views import PublicJourneyBase,DecisionInput,get_journey,parse,browser_id,ExceptionAction,ExceptionInput
from .journey_domain import payload
from .branch_transfers import make_proposal,decide_proposal,transfer_snapshot

def manager_required(access):
    if not (access.is_owner or access.role_code=="MANAGER"):
        raise PermissionDenied("Manager or owner required.")

class TransferInput(StrictSerializer):
    destination_branch_id=serializers.IntegerField(min_value=1)
    reason=serializers.CharField(max_length=160)

class BranchTransferCreate(PrivateQueueMixin,APIView):
    @transaction.atomic
    def post(self,request,journey_id):
        access,branch=get_queue_scope(request,action="edit");manager_required(access)
        lock_queue_configuration(access.business_id)
        j=get_object_or_404(CustomerJourney.objects.select_for_update(),pk=journey_id,business_id=access.business_id)
        require_target_branch(access,branch,j.branch_id)
        d=parse(TransferInput,request)
        target=get_object_or_404(Branch,business_id=access.business_id,pk=d["destination_branch_id"])
        require_branch(access,target.pk)
        p=make_proposal(j,target,request.user,d["reason"])
        return Response({"id":p.pk,"state":p.state,"destination_branch_id":target.pk},status=201)

class BranchTransferDecision(PublicJourneyBase):
    @transaction.atomic
    def post(self,request,token,proposal_id):
        j=get_journey(token,request,True)
        p=get_object_or_404(BranchTransferProposal.objects.select_for_update(of=("self","destination")).select_related("source_ticket","destination"),pk=proposal_id,journey=j)
        d=parse(DecisionInput,request)
        decide_proposal(j,p,d["accept"])
        return Response(payload(j,browser_id(request)))

class BranchTransferOptions(PublicJourneyBase):
    def get(self,request,token):
        j=get_journey(token,request)
        rows=[]
        for branch in Branch.objects.filter(business_id=j.business_id,is_active=True).exclude(pk=j.branch_id).order_by("pk")[:100]:
            try:
                snap=transfer_snapshot(j,branch)
            except APIException:
                continue
            rows.append({"id":branch.pk,"name":branch.name,"remaining_services":len(snap["entries"]),
                         "price_unchanged":True,"estimated_wait_minutes":None,"travel_minutes":None})
        return Response({"branches":rows,"travel_estimates_available":False})

class BulkItem(StrictSerializer):
    ticket_id=serializers.IntegerField(min_value=1)
    action=serializers.ChoiceField(choices=["hold","resume","recall","return","cancel","terminate","transfer"])
    data=ExceptionInput(required=False,default=dict)
    expected_status=serializers.ChoiceField(choices=["WAITING","HOLD","CALLED","SERVING"],required=False)

class BulkInput(StrictSerializer):
    items=BulkItem(many=True,min_length=1,max_length=50)
    apply=serializers.BooleanField(default=False)
    def validate_items(self,rows):
        if len({r["ticket_id"] for r in rows})!=len(rows):
            raise ValidationError("Each ticket can appear only once.")
        return rows

class BulkExceptions(PrivateQueueMixin,APIView):
    @transaction.atomic
    def post(self,request):
        access,branch=get_queue_scope(request,action="edit")
        manager_required(access)
        lock_queue_configuration(access.business_id)
        d=parse(BulkInput,request)
        # One atomic transaction, one lock, same validators as individual actions.
        # Preview runs the same DB operations inside a rollback-only savepoint.
        executor=ExceptionAction()
        results=[]
        with transaction.atomic():
            for item in d["items"]:
                ticket=get_object_or_404(scoped_ticket_queryset(access,branch).select_for_update(of=("self",)),pk=item["ticket_id"])
                require_target_branch(access,branch,ticket.branch_id)
                before=ticket.status
                if item.get("expected_status",before)!=before:
                    fail("STALE_TICKET","Ticket state changed after selection.")
                executor.execute(request,access,ticket,item["action"],item["data"])
                results.append({"ticket_id":ticket.pk,"before":before,"after":ticket.status,"counter_id":ticket.counter_id})
            if not d["apply"]:
                transaction.set_rollback(True)
        return Response({"applied":d["apply"],"results":results})


class QueueActionOptions(PrivateQueueMixin,APIView):
    def get(self,request,ticket_id):
        from accounts.permissions import can_access_branch
        from .models import JourneyStage
        from .journey_domain import candidates
        access,branch=get_queue_scope(request,action="edit")
        manager_required(access)
        t=get_object_or_404(scoped_ticket_queryset(access,branch),pk=ticket_id)
        require_target_branch(access,branch,t.branch_id)
        stage=JourneyStage.objects.filter(ticket=t).select_related("journey","offering").first()
        if not stage or t.status not in ("WAITING","HOLD"):
            return Response({"staff":[],"branches":[]})
        fixed=stage.assigned_staff_id or stage.preferred_staff_id
        members={m.pk:{"id":m.pk,"name":m.user.first_name.strip() or f"Staff {m.pk}"} for _,m in candidates(stage.offering,special_assistance=stage.journey.special_assistance) if m.pk!=fixed}
        options=[]
        for target in Branch.objects.filter(business_id=access.business_id,is_active=True).exclude(pk=t.branch_id).order_by("pk")[:100]:
            if not can_access_branch(access,target.pk):
                continue
            try:
                transfer_snapshot(stage.journey,target)
            except APIException:
                continue
            options.append({"id":target.pk,"name":target.name})
        return Response({"staff":list(members.values()),"branches":options})


class EmergencyImpact(PrivateQueueMixin,APIView):
    def get(self,request,branch_id):
        from rest_framework.pagination import PageNumberPagination
        from django.db.models import Count
        from accounts.permissions import can_access_branch,require_permission
        from businesses.setup_domain import state_for
        from .models import Ticket
        access,selected=get_queue_scope(request,action="edit")
        manager_required(access);require_permission(access,"branches","view")
        require_target_branch(access,selected,branch_id)
        source=get_object_or_404(Branch,business_id=access.business_id,pk=branch_id)
        open_journeys=CustomerJourney.objects.filter(business_id=access.business_id,branch=source,state__in=["ACTIVE","BLOCKED"]).order_by("pk")
        paginator=PageNumberPagination();paginator.page_size=20
        page=paginator.paginate_queryset(open_journeys,request,view=self)
        targets=[b for b in Branch.objects.filter(business_id=access.business_id,is_active=True).exclude(pk=branch_id).order_by("pk")[:100] if can_access_branch(access,b.pk)]
        rows=[]
        for j in page:
            options=[]
            for b in targets:
                try:
                    transfer_snapshot(j,b)
                except APIException:
                    continue
                options.append({"id":b.pk,"name":b.name})
            stage=j.stages.filter(ticket__status__in=Ticket.ACTIVE_STATUSES).select_related("ticket").first()
            rows.append({"id":j.pk,"state":j.state,"ticket":stage.ticket.display_token if stage else None,
                "ticket_status":stage.ticket.status if stage else None,"remaining_services":[s.offering.service.name for s in j.stages.select_related("offering__service","ticket") if not s.skipped and (not s.ticket_id or s.ticket.status!="COMPLETED")],
                "pending_transfer":j.branch_transfers.filter(state="PENDING").exists(),"destinations":options})
        response=paginator.get_paginated_response(rows)
        response.data["branch_state"]=state_for(source)
        response.data["legacy_active_by_status"]=dict(Ticket.objects.filter(business_id=access.business_id,branch=source,
            status__in=Ticket.ACTIVE_STATUSES,journey_stage__isnull=True).values("status").annotate(n=Count("pk")).values_list("status","n"))
        return response
