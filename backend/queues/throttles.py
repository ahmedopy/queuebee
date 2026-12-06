
from rest_framework.throttling import AnonRateThrottle


class PublicServicesThrottle(AnonRateThrottle):
    scope = "public_services"


class PublicTrackingThrottle(AnonRateThrottle):
    scope = "public_tracking"


class PublicDisplayThrottle(AnonRateThrottle):
    scope = "public_display"


class PublicJoinThrottle(AnonRateThrottle):
    scope = "public_join"


class PublicCancelThrottle(AnonRateThrottle):
    scope = "public_cancel"
