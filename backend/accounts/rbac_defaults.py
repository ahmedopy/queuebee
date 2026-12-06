
from django.core.exceptions import ValidationError


PAGE_KEYS = (
    "overview",
    "queue",
    "branches",
    "services",
    "counters",
    "team",
    "reports",
    "plan",
    "setup",
)

ACTION_KEYS = ("view", "edit", "delete")

SYSTEM_ROLE_CODES = ("MANAGER", "STAFF")


DEFAULT_ROLE_ACTIONS = {
    "OWNER": {
        page: ACTION_KEYS
        for page in PAGE_KEYS
    },
    "MANAGER": {
        "overview": ("view",),
        "queue": ("view", "edit"),
        "branches": ("view",),
        "services": ("view", "edit"),
        "counters": ("view", "edit"),
        "reports": ("view",),
    },
    "STAFF": {
        "overview": ("view",),
        "queue": ("view", "edit"),
        "counters": ("view", "edit"),
    },
}


def empty_permissions():
    return {
        page: {
            action: False
            for action in ACTION_KEYS
        }
        for page in PAGE_KEYS
    }


def default_permissions(role_code):
    definition = DEFAULT_ROLE_ACTIONS.get(
        role_code, {}
    )

    return {
        page: {
            action: action in definition.get(page, ())
            for action in ACTION_KEYS
        }
        for page in PAGE_KEYS
    }


def validate_permission_matrix(value):
    if not isinstance(value, dict):
        raise ValidationError(
            "Permissions must be a JSON object."
        )

    if set(value) != set(PAGE_KEYS):
        raise ValidationError(
            "Permissions must contain all nine valid pages."
        )

    for page in PAGE_KEYS:
        actions = value[page]

        if not isinstance(actions, dict):
            raise ValidationError(
                f"Invalid permissions for {page}."
            )

        if set(actions) != set(ACTION_KEYS):
            raise ValidationError(
                f"{page} requires view, edit and delete."
            )

        for action in ACTION_KEYS:
            if type(actions[action]) is not bool:
                raise ValidationError(
                    f"{page}.{action} must be a boolean."
                )

        if (
            actions["edit"] or actions["delete"]
        ) and not actions["view"]:
            raise ValidationError(
                f"{page}: View permission is required "
                "before granting Edit or Delete."
            )
