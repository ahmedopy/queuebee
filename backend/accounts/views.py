
from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response

from .models import Membership

from .permissions import (
    resolve_access,
    require_owner,
    require_permission,
)

from .rbac_views import RBACAPIView

from .serializers import (
    TeamCreateSerializer,
    MembershipSerializer,
    MembershipUpdateSerializer,
)

from .services import (
    create_team_member,
    update_team_member,
    deactivate_team_member,
)


class MembershipListCreate(RBACAPIView):

    def get(self, request):

        access = resolve_access(request)

        require_permission(
            access,
            "team",
            "view",
        )

        members = (
            Membership.objects
            .filter(
                business_id=access.business_id,
            )
            .select_related(
                "user",
                "business",
                "role_config",
            )
            .order_by("id")
        )

        if access.branch_ids is not None:
            allowed=set(access.branch_ids)
            members=members.filter(Q(all_branches=True) | Q(allowed_branches__id__in=allowed) | Q(pk=access.membership.pk)).distinct()
            rows=MembershipSerializer(members,many=True).data
            for row in rows:
                if not row["all_branches"]:
                    row["branch_ids"]=[pk for pk in (row["branch_ids"] or []) if pk in allowed]
                    row["branches"]=[branch for branch in row["branches"] if branch["id"] in allowed]
                    if row["branch"] not in allowed:
                        row["branch"]=None
            return Response(rows)
        return Response(MembershipSerializer(members,many=True).data)

    def post(self, request):

        access = require_owner(
            resolve_access(request)
        )

        serializer = TeamCreateSerializer(
            data=request.data,
        )

        serializer.is_valid(
            raise_exception=True
        )

        member = create_team_member(
            owner=request.user,
            business_id=access.business_id,
            **serializer.validated_data,
        )

        return Response(
            MembershipSerializer(member).data,
            status=status.HTTP_201_CREATED,
        )


class MembershipDetail(RBACAPIView):

    def patch(self, request, member_id):

        access = require_owner(
            resolve_access(request)
        )

        serializer = MembershipUpdateSerializer(
            data=request.data,
            partial=True,
        )

        serializer.is_valid(
            raise_exception=True
        )

        member = update_team_member(
            owner=request.user,
            business_id=access.business_id,
            member_id=member_id,
            **serializer.validated_data,
        )

        return Response(
            MembershipSerializer(member).data
        )

    def delete(self, request, member_id):

        access = require_owner(
            resolve_access(request)
        )

        deactivate_team_member(
            owner=request.user,
            business_id=access.business_id,
            member_id=member_id,
        )

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )
