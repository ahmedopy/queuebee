from django.urls import path
from .setup_views import OnboardingView,BranchLifecycleView,ServicePolicyView
from .onboarding import OnboardingAdvanceView, DraftBranchCreateView
from .bulk_setup import ImportView, CloneView, BulkMappingView, BulkCounterView
urlpatterns=[
    path("branches/create-draft/",DraftBranchCreateView.as_view()),
    path("configuration/import/",ImportView.as_view()),
    path("branches/<int:branch_id>/clone/",CloneView.as_view()),
    path("configuration/bulk-mappings/",BulkMappingView.as_view()),
    path("configuration/bulk-counters/",BulkCounterView.as_view()),
    path("onboarding/draft/",OnboardingView.as_view()),
    path("onboarding/advance/",OnboardingAdvanceView.as_view()),
    path("branches/<int:branch_id>/lifecycle/",BranchLifecycleView.as_view()),
    path("services/<int:service_id>/policy/",ServicePolicyView.as_view()),
    path("branch-services/<int:offering_id>/policy/",ServicePolicyView.as_view()),
]

from .excel_views import ExcelTemplate,ExcelImport
urlpatterns += [
    path("configuration/import-template/",ExcelTemplate.as_view()),
    path("configuration/import-xlsx/",ExcelImport.as_view()),
]

from .completion_views import BranchTemplates, ApplyBranchTemplate, BulkActivation, OfferingResources
urlpatterns += [
    path("configuration/branch-templates/", BranchTemplates.as_view()),
    path("configuration/branch-templates/apply/", ApplyBranchTemplate.as_view()),
    path("configuration/bulk-activation/", BulkActivation.as_view()),
    path("branches/<int:branch_id>/operations/offerings/<int:pk>/resources/", OfferingResources.as_view()),
]

from .completion_views import BulkServiceDelete
urlpatterns += [path("configuration/bulk-service-delete/", BulkServiceDelete.as_view())]
from .completion_views import CounterArchive
urlpatterns += [path("configuration/counter-archive/",CounterArchive.as_view())]
