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

from .journey_views import (StaffOptions, JourneyQuote, JourneyJoin, JourneyDetail,
    JourneyRecover, StaffDecision, ReviewCreate, ExceptionAction, PublicPackageList)

urlpatterns += [
    path("public/<slug:business_slug>/<slug:branch_slug>/staff-options/",StaffOptions.as_view()),
    path("public/<slug:business_slug>/<slug:branch_slug>/packages/",PublicPackageList.as_view()),
    path("public/<slug:business_slug>/<slug:branch_slug>/journey-quote/",JourneyQuote.as_view()),
    path("public/<slug:business_slug>/<slug:branch_slug>/journeys/",JourneyJoin.as_view()),
    path("public/journeys/<uuid:token>/",JourneyDetail.as_view()),
    path("public/journeys/<uuid:token>/retry/",JourneyRecover.as_view(),{"action":"retry"}),
    path("public/journeys/<uuid:token>/cancel/",JourneyRecover.as_view(),{"action":"cancel"}),
    path("public/journeys/<uuid:token>/staff-decisions/<int:proposal_id>/",StaffDecision.as_view()),
    path("public/journeys/<uuid:token>/reviews/",ReviewCreate.as_view()),
    path("tickets/<int:ticket_id>/exceptions/<str:action>/",ExceptionAction.as_view()),
]


from .identity_views import IdentityStatus, StartVerification, ConfirmVerification, ForgetIdentity, BonusSettings
urlpatterns += [
    path("public/<slug:business_slug>/<slug:branch_slug>/identity/",IdentityStatus.as_view()),
    path("public/<slug:business_slug>/<slug:branch_slug>/identity/start/",StartVerification.as_view()),
    path("public/<slug:business_slug>/<slug:branch_slug>/identity/confirm/",ConfirmVerification.as_view()),
    path("public/<slug:business_slug>/<slug:branch_slug>/identity/forget/",ForgetIdentity.as_view()),
    path("first-visit-bonus/",BonusSettings.as_view()),
]


from .advanced_queue_views import BranchTransferCreate, BranchTransferDecision, BranchTransferOptions, BulkExceptions
urlpatterns += [
    path("journeys/<int:journey_id>/branch-transfers/",BranchTransferCreate.as_view()),
    path("public/journeys/<uuid:token>/branch-transfers/<int:proposal_id>/",BranchTransferDecision.as_view()),
    path("public/journeys/<uuid:token>/alternative-branches/",BranchTransferOptions.as_view()),
    path("tickets/bulk-exceptions/",BulkExceptions.as_view()),
]

from .advanced_queue_views import QueueActionOptions
urlpatterns += [path("tickets/<int:ticket_id>/exception-options/",QueueActionOptions.as_view())]

from .remote_views import RemoteCapability, RemoteArrival
urlpatterns += [
    path("public/<slug:business_slug>/<slug:branch_slug>/remote-capability/",RemoteCapability.as_view()),
    path("public/journeys/<uuid:token>/arrival/",RemoteArrival.as_view()),
]

from .recommendations import BranchRecommendations
urlpatterns += [path("public/<slug:business_slug>/<slug:branch_slug>/branch-recommendations/",BranchRecommendations.as_view())]

from .identity_views import ReviewSummary
urlpatterns += [path("verified-reviews/summary/",ReviewSummary.as_view())]

from .advanced_queue_views import EmergencyImpact
urlpatterns += [path("branches/<int:branch_id>/emergency-impact/",EmergencyImpact.as_view())]


from .appointment_views import (AppointmentConfiguration, AppointmentPublicQuote, AppointmentBook, AppointmentDetail,
    AppointmentRescheduleQuote, AppointmentChange, AppointmentList, AppointmentAdminCancel, PaymentList, PaymentRecord, JourneyNotifications)
urlpatterns += [
    path("branches/<int:branch_id>/appointment-policy/",AppointmentConfiguration.as_view()),
    path("branches/<int:branch_id>/appointments/",AppointmentList.as_view()),
    path("branches/<int:branch_id>/appointments/<int:pk>/cancel/",AppointmentAdminCancel.as_view()),
    path("public/<slug:business_slug>/<slug:branch_slug>/appointment-quote/",AppointmentPublicQuote.as_view()),
    path("public/<slug:business_slug>/<slug:branch_slug>/appointments/",AppointmentBook.as_view()),
    path("public/appointments/<uuid:token>/",AppointmentDetail.as_view()),
    path("public/appointments/<uuid:token>/reschedule-quote/",AppointmentRescheduleQuote.as_view()),
    path("public/appointments/<uuid:token>/reschedule/",AppointmentChange.as_view(),{"action":"reschedule"}),
    path("public/appointments/<uuid:token>/cancel/",AppointmentChange.as_view(),{"action":"cancel"}),
    path("public/appointments/<uuid:token>/check-in/",AppointmentChange.as_view(),{"action":"check-in"}),
    path("journey-payments/",PaymentList.as_view()),
    path("journeys/<int:pk>/payment/",PaymentRecord.as_view()),
    path("public/journeys/<uuid:token>/notifications/",JourneyNotifications.as_view()),
]

from .advanced_reports import AdvancedReport,ReportRecords,ReportExport
urlpatterns += [
    path("reports/advanced/",AdvancedReport.as_view()),
    path("reports/records/",ReportRecords.as_view()),
    path("reports/export/",ReportExport.as_view()),
]

from .appointment_views import AppointmentCapability
urlpatterns += [path("public/<slug:business_slug>/<slug:branch_slug>/appointment-capability/",AppointmentCapability.as_view())]


from .appointment_views import AppointmentSlots, AppointmentAdminPropose, AppointmentProposalDecision
urlpatterns += [
    path("public/<slug:business_slug>/<slug:branch_slug>/appointment-slots/",AppointmentSlots.as_view()),
    path("branches/<int:branch_id>/appointments/<int:pk>/propose-change/",AppointmentAdminPropose.as_view()),
    path("public/appointments/<uuid:token>/change-proposals/<int:proposal_id>/",AppointmentProposalDecision.as_view()),
]

from .views import TicketHistory
urlpatterns += [path("tickets/<int:ticket_id>/history/", TicketHistory.as_view())]

from .payment_gateway import Checkout, webhook
urlpatterns += [
    path("public/journeys/<uuid:token>/checkout/", Checkout.as_view()),
    path("payments/provider-webhook/", webhook),
]

from .remote_views import LocationSession
from .notification_views import Preference
urlpatterns += [
    # Specific journey route must precede the generic branch-slug route.
    path("public/journeys/<uuid:token>/location-session/",LocationSession.as_view()),
    path("public/<slug:business_slug>/<slug:branch_slug>/location-session/",LocationSession.as_view()),
    path("public/journeys/<uuid:token>/notification-preference/",Preference.as_view()),
    path("public/appointments/<uuid:token>/notification-preference/",Preference.as_view(),{"appointment":True}),
]
from .payment_gateway import Refund
urlpatterns += [path("payments/receipts/<int:pk>/refund/",Refund.as_view())]
