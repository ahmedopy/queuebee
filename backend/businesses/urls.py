"""QueueBee v3+ business and multi-branch API URLs.

Mount under `path("api/v1/", include("businesses.urls"))` in backend/urls.py.
"""

from django.urls import path

from .views import (
    BusinessListCreate,
    BranchListCreate,
    BranchDetail,
    ServiceListCreate,
    ServiceDetail,
    BranchServiceListCreate,
    BranchServiceDetail,
    CounterListCreate,
    CounterDetail,
    CounterServiceListCreate,
    CounterServiceDetail,
    PlanList,
    SubscriptionDetail,
    ChangePlan,
)

urlpatterns = [
    # Business and current plan
    path("businesses/", BusinessListCreate.as_view(), name="business-list-create"),
    path("plans/", PlanList.as_view(), name="plan-list"),
    path("subscription/", SubscriptionDetail.as_view(), name="subscription-detail"),
    path("subscription/change-plan/", ChangePlan.as_view(), name="subscription-change-plan"),

    # Branch management
    path("branches/", BranchListCreate.as_view(), name="branch-list-create"),
    path("branches/<int:object_id>/", BranchDetail.as_view(), name="branch-detail"),

    # Business-wide service catalog
    path("services/", ServiceListCreate.as_view(), name="service-list-create"),
    path("services/<int:object_id>/", ServiceDetail.as_view(), name="service-detail"),

    # Service availability and token sequence for each branch
    path("branch-services/", BranchServiceListCreate.as_view(), name="branch-service-list-create"),
    path("branch-services/<int:object_id>/", BranchServiceDetail.as_view(), name="branch-service-detail"),

    # Branch counters
    path("counters/", CounterListCreate.as_view(), name="counter-list-create"),
    path("counters/<int:object_id>/", CounterDetail.as_view(), name="counter-detail"),

    # Eligible branch services per counter
    path("counter-services/", CounterServiceListCreate.as_view(), name="counter-service-list-create"),
    path("counter-services/<int:object_id>/", CounterServiceDetail.as_view(), name="counter-service-detail"),
]
