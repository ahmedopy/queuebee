from django.urls import path
from .views import PublicServices, PublicJoin, PublicTicket, PublicCancel, TicketList, QueueSummary, CounterAction, TicketAction, PublicDisplay, QueueDayListCreate, QueueDayClose, ReportsOverview

urlpatterns = [
    path(
        "public/<slug:business_slug>/<slug:branch_slug>/services/",
        PublicServices.as_view(),
    ),

    path(
        "public/<slug:business_slug>/<slug:branch_slug>/join/",
        PublicJoin.as_view(),
    ),
    path("public/tickets/<uuid:ticket_uuid>/", PublicTicket.as_view()),
    path("public/tickets/<uuid:ticket_uuid>/cancel/", PublicCancel.as_view()),
    path("tickets/", TicketList.as_view()),
    path("queue/summary/", QueueSummary.as_view()),
    path("counters/<int:counter_id>/open/", CounterAction.as_view(), {"action": "open"}),
    path("counters/<int:counter_id>/close/", CounterAction.as_view(), {"action": "close"}),
    path("counters/<int:counter_id>/call-next/", CounterAction.as_view(), {"action": "call-next"}),
    path("tickets/<int:ticket_id>/start/", TicketAction.as_view(), {"action": "start"}),
    path("tickets/<int:ticket_id>/complete/", TicketAction.as_view(), {"action": "complete"}),
    path("tickets/<int:ticket_id>/no-show/", TicketAction.as_view(), {"action": "no-show"}),
    path(
        "public/<slug:business_slug>/<slug:branch_slug>/display/",
        PublicDisplay.as_view(),
    ),
    path(
        "queue-days/",
        QueueDayListCreate.as_view(),
    ),

    path(
        "queue-days/<int:day_id>/close/",
        QueueDayClose.as_view(),
    ),

    path(
        "reports/overview/",
        ReportsOverview.as_view(),
    ),

]
