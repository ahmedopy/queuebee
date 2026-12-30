import uuid
from django.conf import settings
from django.utils import timezone
from datetime import date
from rest_framework.generics import GenericAPIView, ListAPIView
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q
from django.utils.dateparse import parse_date
from django.db import IntegrityError, transaction
from django.core.cache import cache
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from accounts.permissions import (
    WorkspaceAccess,
    RBACDenied,
    require_queue_day_control,
)
from .rbac_access import (
    PrivateQueueMixin,
    get_queue_scope,
    require_target_branch,
    scoped_ticket_queryset,
    scoped_day_queryset,
)
from businesses.models import Business, Branch, BranchService, Counter, Service, CounterProfile
from .models import Ticket, QueueDay
from .serializers import (
    JoinSerializer,
    TicketSerializer,
    WorkspaceTicketSerializer,
)
from .services import (ensure_browser, join_queue, call_next, transition_ticket,
                        today_dhaka, ticket_ahead, fail, add_event, lock_queue_configuration)
from rest_framework import serializers as drf_serializers
from .throttles import (
    PublicServicesThrottle,
    PublicTrackingThrottle,
    PublicDisplayThrottle,
    PublicJoinThrottle,
    PublicCancelThrottle,
)


from django.db.models import Exists, OuterRef
from .services import eligible_counter_mappings


class PublicServices(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PublicServicesThrottle]

    def get(self, request, business_slug, branch_slug):
        branch = get_object_or_404(
            Branch.objects.select_related("business"),
            business__slug=business_slug,
            slug=branch_slug,
            is_active=True,
        )

        from businesses.services import require_active_subscription
        require_active_subscription(branch.business)
        from businesses.configuration_views import snapshot
        brand = snapshot(branch.business_id)[1]
        all_mappings = eligible_counter_mappings(
            branch_id=branch.id,
            business_id=branch.business_id,
        )
        eligible_mappings=all_mappings.exclude(counter__counterprofile__dedicated=True)
        special_mappings=all_mappings.filter(counter__counterprofile__dedicated=True)
        managed = getattr(settings, "QUEUEBEE_ENABLE_MANAGED_JOURNEYS", False) and CounterProfile.objects.filter(
            counter__branch=branch,counter__business=branch.business,counter__is_active=True).exists()

        offerings = (
            BranchService.objects
            .select_related("service")
            .filter(
                branch=branch,
                is_active=True,
                service__is_active=True,
                service__business_id=branch.business_id,
            )
            .filter(
                Exists(
                    eligible_mappings.filter(
                        branch_service_id=OuterRef("pk"),
                    )
                )
            )
            .order_by("id")
        )

        from businesses.setup_domain import admission_allowed
        if not admission_allowed(branch):
            offerings = offerings.none()

        if not managed:
            from businesses.models import OfferingResourceRequirement
            offerings = offerings.exclude(pk__in=OfferingResourceRequirement.objects.values("offering_id"))
        from .journey_domain import admission_policy_conflict
        services = [
            {
                "id": item.id,
                "branch_service_id": item.id,
                "service_id": item.service_id,
                "name": item.service.name,
                "description": item.service.description,
                "token_prefix": item.token_prefix,
            }
            for item in offerings
            if not admission_policy_conflict(item)
        ]

        special_services=[]
        if managed and admission_allowed(branch):
            special_offerings=BranchService.objects.select_related("service").filter(
                branch=branch,is_active=True,service__is_active=True,service__business_id=branch.business_id
            ).filter(Exists(special_mappings.filter(branch_service_id=OuterRef("pk")))).order_by("pk")
            special_services=[{"id":o.pk,"branch_service_id":o.pk,"service_id":o.service_id,
                "name":o.service.name,"description":o.service.description,"token_prefix":o.token_prefix}
                for o in special_offerings if not admission_policy_conflict(o)]
        counters_open = eligible_mappings.filter(
            branch_service_id__in=[
                item["id"] for item in services
            ],
            counter__is_open=True,
        ).exists()

        return Response({
            "business": {
                "id": branch.business.id,
                "name": branch.business.name,
                "slug": branch.business.slug,
                "display_name": brand.get("brand") or branch.business.name,
                "description": brand.get("description", ""),
                "instructions": brand.get("instructions", ""),
            },
            "branch": {
                "id": branch.id,
                "name": branch.name,
                "slug": branch.slug,
            },
            "services": services,
            "special_routing_available": bool(managed and special_mappings.exists()),
            "special_services": special_services,
            "special_counters_open": special_mappings.filter(counter__is_open=True,branch_service_id__in=[o["id"] for o in special_services]).exists(),
            "counters_open": counters_open,
            "managed_journeys": managed,
        })


@method_decorator(csrf_protect, name="dispatch")
class PublicJoin(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PublicJoinThrottle]

    def post(self, request, business_slug, branch_slug):
        branch = get_object_or_404(
            Branch.objects.select_related("business"),
            business__slug=business_slug,
            slug=branch_slug,
            is_active=True,
        )

        serializer = JoinSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        browser = ensure_browser(request)

        # A configured managed branch must not let new legacy joins bypass
        # authoritative pricing, staff, and managed admission policies.
        if getattr(settings,"QUEUEBEE_ENABLE_MANAGED_JOURNEYS",False) and CounterProfile.objects.filter(
                counter__branch=branch,counter__business=branch.business,counter__is_active=True).exists():
            retry=Ticket.objects.filter(request_id=serializer.validated_data["request_id"],
                business=branch.business,branch=branch,branch_service_id=serializer.validated_data["branch_service_id"],
                browser_session_id=browser).exists()
            if not retry:
                fail("MANAGED_JOURNEY_REQUIRED","Use the configured customer journey to join this branch.")

        try:
            ticket, is_new = join_queue(
                business=branch.business,
                branch=branch,
                branch_service_id=serializer.validated_data[
                    "branch_service_id"
                ],
                browser_id=browser,
                request_id=serializer.validated_data[
                    "request_id"
                ],
            )
        except IntegrityError:
            fail(
                "ACTIVE_TICKET_EXISTS",
                "Active ticket or concurrent request conflict.",
            )

        return Response(
            TicketSerializer(ticket).data,
            status=201 if is_new else 200,
        )



class PublicTicket(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PublicTrackingThrottle]

    def get(self, request, ticket_uuid):
        ticket = get_object_or_404(Ticket.objects.select_related("service", "counter"), tracking_token=ticket_uuid)
        return Response(TicketSerializer(ticket,context={"request": request}).data
)


@method_decorator(csrf_protect, name="dispatch")
class PublicCancel(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PublicCancelThrottle]

    def post(self, request, ticket_uuid):
        ticket = get_object_or_404(Ticket, tracking_token=ticket_uuid)
        browser = request.session.get("queuebee_browser_uuid")
        if not browser:
            raise PermissionDenied("Original browser session required.")
        changed = transition_ticket(ticket.id, Ticket.Status.CANCELLED, browser_id=uuid.UUID(browser))
        return Response(TicketSerializer(changed).data)





from .counter_readiness import with_counter_readiness


class QueueSummary(PrivateQueueMixin, APIView):
    permission_classes = [WorkspaceAccess]

    @with_counter_readiness
    def get(self, request):
        access, branch_id = get_queue_scope(request)
        business_id = access.business_id

        today = today_dhaka()

        qs = scoped_ticket_queryset(access, branch_id).filter(
            business_id=business_id,
            queue_date=today,
        )

        if branch_id is not None:
            qs = qs.filter(branch_id=branch_id)

        # Cache only tenant and authorized branch scoped counts, never permission checks.
        version_key=f"queuebee:summary:{business_id}:version"
        version=cache.get(version_key)
        if version is None:
            cache.add(version_key,uuid.uuid4().hex,86400)
            version=cache.get(version_key)
        scope="all" if access.branch_ids is None else ",".join(map(str,sorted(access.branch_ids)))
        import hashlib
        key=f"queuebee:summary:{business_id}:{version}:{today}:"+hashlib.sha256(f"{branch_id}:{scope}".encode()).hexdigest()
        data=cache.get(key)
        if data is None:
            counts=dict(qs.values("status").annotate(n=Count("pk")).values_list("status","n"))
            data={"business_id":int(business_id),"branch_id":branch_id,"queue_date":str(today),
                  **{status.lower():counts.get(status,0) for status in ("WAITING","CALLED","SERVING","COMPLETED")}}
            cache.set(key,data,10)
        if branch_id is not None:
            from .closing_review import closing_review
            data["closing_review"]=closing_review(Branch.objects.get(pk=branch_id,business_id=business_id),qs)
        if getattr(settings,"QUEUEBEE_ENABLE_MANAGED_JOURNEYS",False) and branch_id is not None:
            from .queue_metrics import managed_queue_counts
            data["managed_queue_counts"]=managed_queue_counts(business_id,branch_id)
        return Response(data)


class TicketList(PrivateQueueMixin, ListAPIView):
    permission_classes = [WorkspaceAccess]
    serializer_class = WorkspaceTicketSerializer


    def get_queryset(self):
        access, branch_id = get_queue_scope(self.request)
        business_id = access.business_id

        qs = (
            scoped_ticket_queryset(access, branch_id)
            .filter(business_id=business_id)
            .select_related("service", "counter", "journey_stage")
            .order_by("-created_at", "-id")
        )

        params = self.request.query_params

        # Branch isolation
        if branch_id is not None:
            qs = qs.filter(branch_id=branch_id)

        # Support both the original date filter and
        # the v9 frontend's local_date parameter.
        raw_date = params.get("date")
        local_date = params.get("local_date")

        if raw_date and local_date and raw_date != local_date:
            raise ValidationError({
                "date": "Conflicting date filters."
            })

        selected_date = raw_date or local_date

        if selected_date:
            validated_date = drf_serializers.DateField().run_validation(
                selected_date
            )
            qs = qs.filter(queue_date=validated_date)

        # Service filter with input validation
        if params.get("service"):
            validated_service = drf_serializers.IntegerField(
                min_value=1,
                max_value=9223372036854775807
            ).run_validation(params["service"])

            qs = qs.filter(service_id=validated_service)

        # Status filter
        if params.get("status"):
            qs = qs.filter(status=params["status"].upper())

        # Ticket token search
        if params.get("search"):
            q = params["search"].strip().upper()

            if "-" in q:
                prefix, number = q.rsplit("-", 1)

                if number.isdigit():
                    qs = qs.filter(
                        prefix_snapshot=prefix,
                        number=int(number)
                    )
                else:
                    qs = qs.none()

            elif q.isdigit():
                qs = qs.filter(number=int(q))

            else:
                qs = qs.filter(prefix_snapshot__icontains=q)

        return qs


class CounterAction(PrivateQueueMixin, APIView):
    permission_classes = [WorkspaceAccess]

    def post(self, request, counter_id, action):
        if action not in ("call-next", "open", "close"):
            raise NotFound("Unknown counter action.")

        with transaction.atomic():

            page = (
                "queue"
                if action == "call-next"
                else "counters"
            )

            access, branch_id = get_queue_scope(
                request,
                page=page,
                action="edit",
            )

            lock_queue_configuration(access.business_id)
            counter = get_object_or_404(
                Counter.objects.select_for_update().select_related(
                    "branch"
                ),
                pk=counter_id,
                business_id=access.business_id,
                branch__business_id=access.business_id,
            )

            require_target_branch(
                access,
                branch_id,
                counter.branch_id,
            )

            if action == "call-next":
                ticket = call_next(counter, request.user)
                return Response(WorkspaceTicketSerializer(ticket).data)

            if action == "open":
                if not counter.is_active or not counter.branch.is_active:
                    fail(
                        "COUNTER_INACTIVE",
                        "Cannot open an inactive counter or branch.",
                    )
                counter.is_open = True

            elif action == "close":
                if Ticket.objects.filter(
                    counter=counter,
                    status__in=Ticket.COUNTER_OCCUPIED_STATUSES,
                ).exists():
                    fail(
                        "COUNTER_BUSY",
                        "Cannot close a busy counter.",
                    )
                counter.is_open = False

            else:
                raise NotFound("Unknown counter action.")

            counter.save(update_fields=["is_open"])

        return Response({
            "id": counter.id,
            "is_open": counter.is_open,
            "is_active": counter.is_active,
        })



class TicketAction(PrivateQueueMixin, APIView):
    permission_classes = [WorkspaceAccess]

    @transaction.atomic
    def post(self, request, ticket_id, action):
        access, branch_id = get_queue_scope(
            request,
            action="edit",
        )

        lock_queue_configuration(access.business_id)
        ticket = get_object_or_404(
            Ticket.objects.select_for_update(),
            pk=ticket_id,
            business_id=access.business_id,
        )

        require_target_branch(
            access,
            branch_id,
            ticket.branch_id,
        )

        if not scoped_ticket_queryset(
            access, branch_id
        ).filter(pk=ticket.pk).exists():

            raise RBACDenied(
                "Invalid ticket resource scope.",
                code="TENANT_FORBIDDEN",
            )

        actions = {
            "start": Ticket.Status.SERVING,
            "complete": Ticket.Status.COMPLETED,
            "no-show": Ticket.Status.NO_SHOW,
        }

        if action not in actions:
            raise NotFound("Unknown ticket action.")

        # Ticket must have a valid counter
        # from the same active branch.
        if (
            not ticket.counter_id
            or not ticket.counter.is_active
            or not ticket.counter.is_open
            or ticket.counter.branch_id != ticket.branch_id
            or not ticket.branch.is_active
        ):
            fail(
                "COUNTER_UNAVAILABLE",
                "Ticket requires an active, open counter "
                "in the same branch.",
            )

        updated = transition_ticket(
            ticket.id,
            actions[action],
            actor=request.user,
        )

        return Response(
            WorkspaceTicketSerializer(updated).data
        )


class PublicDisplay(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PublicDisplayThrottle]

    def get(self, request, business_slug, branch_slug):
        branch = get_object_or_404(
            Branch.objects.select_related("business"),
            business__slug=business_slug,
            slug=branch_slug,
            is_active=True,
        )

        today = today_dhaka()

        # Currently called or serving tickets
        # from this branch and this day only.
        current = (
            Ticket.objects
            .select_related("counter")
            .filter(
                branch=branch,
                status__in=Ticket.COUNTER_OCCUPIED_STATUSES,
            ).filter(Q(queue_date=today) | Q(status=Ticket.Status.SERVING))
            .order_by("called_at", "id")
        )

        now_serving = []

        for ticket in current:
            counter = ticket.counter

            counter_name = (
                counter.label or f"Counter {counter.number}"
            ) if counter else "—"

            now_serving.append({
                "token": ticket.display_token,
                "state": ticket.status,
                "counter": counter_name,
                "call_event_id": ticket.events.filter(reason__in=["CALLED","RECALLED","SPECIFIC_CALL"]).order_by("-id").values_list("pk",flat=True).first(),
            })

        # Waiting tickets from this branch only.
        waiting = (
            Ticket.objects
            .select_related("service")
            .filter(
                branch=branch,
                queue_date=today,
                status=Ticket.Status.WAITING,
            )
            .order_by("created_at", "id")
        )

        grouped = {}

        for ticket in waiting:
            service_id = ticket.service_id

            if service_id not in grouped:
                grouped[service_id] = {
                    "service": ticket.service.name,
                    "tokens": [],
                }

            # Display only first five waiting
            # tokens for each service.
            tokens = grouped[service_id]["tokens"]

            if len(tokens) < 5:
                tokens.append(ticket.display_token)

        from .models import TicketEvent
        call_events=list(TicketEvent.objects.filter(ticket__business_id=branch.business_id,ticket__branch_id=branch.pk,
            reason__in=["CALLED","RECALLED","SPECIFIC_CALL"]).order_by("-pk").values_list("pk",flat=True)[:100])
        return Response({
            "business": {
                "name": branch.business.name,
                "slug": branch.business.slug,
            },
            "branch": {
                "name": branch.name,
                "slug": branch.slug,
            },
            "call_events": [{"id":str(pk)} for pk in reversed(call_events)],
            "now_serving": now_serving,
            "up_next": list(grouped.values()),
            "updated_at": timezone.now().isoformat(),
        })


def queue_day_payload(day):
    return {
        "id": day.id,
        "branch_service": day.branch_service_id,
        "local_date": str(day.local_date),
        "status": day.status,
        "last_number": day.last_number,
        "closed_at": (
            day.closed_at.isoformat()
            if day.closed_at else None
        ),
        "closed_by": day.closed_by_id,
    }


class QueueDayListCreate(PrivateQueueMixin, GenericAPIView):
    permission_classes = [WorkspaceAccess]

    def get(self, request):
        access, branch_id = get_queue_scope(request)
        business_id = access.business_id

        raw_date = request.query_params.get("local_date")

        try:
            selected_date = (
                date.fromisoformat(raw_date)
                if raw_date else today_dhaka()
            )
        except ValueError:
            raise ValidationError({
                "local_date": "Use YYYY-MM-DD."
            })

        qs = scoped_day_queryset(access, branch_id).filter(
            branch_service__branch__business_id=business_id,
            local_date=selected_date,
        ).order_by("branch_service_id", "id")

        if branch_id is not None:
            qs = qs.filter(
                branch_service__branch_id=branch_id
            )

        return Response([
            queue_day_payload(day)
            for day in qs
        ])

    @transaction.atomic
    def post(self, request):
        access, branch_id = get_queue_scope(
            request,
            action="edit",
        )

        require_queue_day_control(access)

        business_id = access.business_id
        lock_queue_configuration(business_id)

        try:
            offering_id = int(
                request.data.get("branch_service_id")
            )
            if offering_id <= 0:
                raise ValueError
        except (ValueError, TypeError):
            raise ValidationError({
                "branch_service_id": "Valid positive ID required."
            })

        offering = get_object_or_404(
            BranchService.objects.select_for_update(),
            pk=offering_id,
            branch__business_id=business_id,
            service__business_id=business_id,
            branch__is_active=True,
            service__is_active=True,
            is_active=True,
        )

        require_target_branch(
            access,
            branch_id,
            offering.branch_id,
        )

        today = today_dhaka()

        last = (
            offering.last_issued_number
            if offering.last_issued_date == today
            else 0
        )

        day, created = QueueDay.objects.get_or_create(
            branch_service=offering,
            local_date=today,
            defaults={"last_number": last},
        )

        if day.status == QueueDay.Status.CLOSED:
            fail(
                "QUEUE_DAY_CLOSED",
                "A closed queue day cannot be reopened.",
            )

        return Response(
            queue_day_payload(day),
            status=201 if created else 200,
        )


class QueueDayClose(PrivateQueueMixin, GenericAPIView):
    permission_classes = [WorkspaceAccess]

    @transaction.atomic
    def post(self, request, day_id):
        access, branch_id = get_queue_scope(
            request,
            action="edit",
        )

        require_queue_day_control(access)

        business_id = access.business_id
        lock_queue_configuration(business_id)

        day = get_object_or_404(
            QueueDay.objects.select_related(
                "branch_service"
            ),
            pk=day_id,
            branch_service__branch__business_id=business_id,
            branch_service__service__business_id=business_id,
        )

        require_target_branch(
            access,
            branch_id,
            day.branch_service.branch_id,
        )

        # Lock offering first, matching join_queue().
        BranchService.objects.select_for_update().get(
            pk=day.branch_service_id
        )

        day = QueueDay.objects.select_for_update().get(
            pk=day.pk
        )

        # Idempotent: do not duplicate expiration events.
        if day.status == QueueDay.Status.CLOSED:
            return Response({
                **queue_day_payload(day),
                "expired_count": 0,
            })

        if day.local_date != today_dhaka():
            fail(
                "INVALID_QUEUE_DAY",
                "Only today's queue day can be closed.",
            )

        tickets = (
            Ticket.objects.select_for_update()
            .filter(
                business_id=business_id,
                branch_id=day.branch_service.branch_id,
                service_id=day.branch_service.service_id,
                branch_service_id=day.branch_service_id,
                queue_date=day.local_date,
                status__in=[
                    Ticket.Status.WAITING,
                    Ticket.Status.CALLED,
                    Ticket.Status.HOLD,
                ],
            )
            .order_by("id")
        )

        now = timezone.now()
        expired_count = 0

        for ticket in tickets:
            old_status = ticket.status

            ticket.status = Ticket.Status.EXPIRED
            ticket.closed_at = now
            ticket.save(
                update_fields=["status", "closed_at"]
            )

            add_event(
                ticket,
                old_status,
                Ticket.Status.EXPIRED,
                actor=request.user,
                reason="QUEUE_DAY_CLOSED",
            )

            expired_count += 1

        day.status = QueueDay.Status.CLOSED
        day.closed_at = now
        day.closed_by = request.user

        day.save(
            update_fields=[
                "status",
                "closed_at",
                "closed_by",
            ]
        )

        return Response({
            **queue_day_payload(day),
            "expired_count": expired_count,
        })

class ReportsOverview(PrivateQueueMixin, GenericAPIView):
    permission_classes = [WorkspaceAccess]

    def get(self, request):
        access, branch_id = get_queue_scope(
            request,
            page="reports",
            action="view",
        )

        business_id = access.business_id

        raw_date = request.query_params.get("date") or str(today_dhaka())
        try:
            report_date = parse_date(raw_date)
        except ValueError:
            report_date = None
        if report_date is None:
            raise ValidationError({"date": "Use a valid YYYY-MM-DD date."})

        tickets = scoped_ticket_queryset(access, branch_id).filter(
            business_id=business_id,
            queue_date=report_date,
        )
        if branch_id is not None:
            tickets = tickets.filter(branch_id=branch_id)

        counts = tickets.aggregate(
            total=Count("id"),
            waiting=Count("id", filter=Q(status=Ticket.Status.WAITING)),
            called=Count("id", filter=Q(status=Ticket.Status.CALLED)),
            serving=Count("id", filter=Q(status=Ticket.Status.SERVING)),
            completed=Count("id", filter=Q(status=Ticket.Status.COMPLETED)),
            no_show=Count("id", filter=Q(status=Ticket.Status.NO_SHOW)),
            cancelled=Count("id", filter=Q(status=Ticket.Status.CANCELLED)),
            expired=Count("id", filter=Q(status=Ticket.Status.EXPIRED)),
        )

        average_wait = tickets.filter(
            called_at__isnull=False,
            called_at__gte=F("created_at"),
        ).aggregate(value=Avg(ExpressionWrapper(
            F("called_at") - F("created_at"),
            output_field=DurationField(),
        )))["value"]

        average_service = tickets.filter(
            status=Ticket.Status.COMPLETED,
            started_at__isnull=False,
            completed_at__isnull=False,
            completed_at__gte=F("started_at"),
        ).aggregate(value=Avg(ExpressionWrapper(
            F("completed_at") - F("started_at"),
            output_field=DurationField(),
        )))["value"]

        service_counts = [
            {
                "service_id": row["service_id"],
                "service": row["service__name"],
                "count": row["count"],
            }
            for row in tickets.values("service_id", "service__name")
            .annotate(count=Count("id"))
            .order_by("service__name", "service_id")
        ]

        return Response({
            "business_id": int(business_id),
            "branch_id": branch_id,
            "date": str(report_date),
            **counts,
            "average_wait_seconds": (
                round(average_wait.total_seconds(), 1)
                if average_wait is not None else None
            ),
            "average_service_seconds": (
                round(average_service.total_seconds(), 1)
                if average_service is not None else None
            ),
            "service_counts": service_counts,
        })


class TicketHistory(PrivateQueueMixin, APIView):
    """Read-only append-only event history, authorized using the same ticket scope."""
    def get(self, request, ticket_id):
        access, branch = get_queue_scope(request)
        ticket = get_object_or_404(scoped_ticket_queryset(access, branch), pk=ticket_id)
        events = list(ticket.events.order_by("-created_at", "-pk")[:100])
        from .journey_domain import position_estimate
        from businesses.catalog_views import branch_profile_data
        stage=getattr(ticket,"journey_stage",None)
        duration=stage.duration_minutes if stage else branch_profile_data(ticket.branch_service)["effective"]["duration_minutes"]
        elapsed=(ticket.closed_at-ticket.created_at).total_seconds()/60 if ticket.closed_at else None
        return Response({"ticket_id": ticket.pk, "metrics":{"estimated_wait_minutes":position_estimate(ticket)["estimated_wait_minutes"] if ticket.status=="WAITING" else None,
            "estimated_service_minutes":duration,"elapsed_minutes":round(elapsed,1) if elapsed is not None else None}, "events": [
            {"id": e.pk, "from_status": e.from_status, "to_status": e.to_status,
             "reason": e.reason, "detail": e.detail, "created_at": e.created_at.isoformat()}
            for e in reversed(events)], "truncated": ticket.events.count() > 100})
