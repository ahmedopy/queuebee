from django.urls import path
from . import operational_views as v

base = "branches/<int:branch_id>/operations/"
urlpatterns = [
    path(base, v.Overview.as_view()),
    path(base+"staff/<int:pk>/skills/", v.Skills.as_view()),
    path(base+"resources/", v.ResourceList.as_view()),
    path(base+"resources/<int:pk>/", v.ResourceDetail.as_view()),
    path(base+"counters/<int:pk>/profile/", v.CounterConfiguration.as_view()),
    path(base+"counters/<int:pk>/readiness/", v.Readiness.as_view()),
    path(base+"shifts/", v.Shifts.as_view()),
    path(base+"shifts/<int:pk>/transition/", v.ShiftTransition.as_view()),
    path(base+"shifts/<int:pk>/reschedule/", v.ShiftReschedule.as_view()),
    path(base+"audit/", v.Audit.as_view()),
]
