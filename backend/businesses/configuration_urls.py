from django.urls import path
from .configuration_views import BusinessConfigurationView, BranchConfigurationView, ConfigurationSyncView, ConfigurationAuditView

urlpatterns = [
    path('business-settings/', BusinessConfigurationView.as_view(), name='business-settings'),
    path('business-settings/sync/', ConfigurationSyncView.as_view(), name='business-settings-sync'),
    path('business-settings/audit/', ConfigurationAuditView.as_view(), name='business-settings-audit'),
    path('branches/<int:branch_id>/configuration/', BranchConfigurationView.as_view(), name='branch-configuration'),
]
