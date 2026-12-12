"""Role-based access helpers. Roles live on WorkspaceMember.role."""
from django.conf import settings
from rest_framework.exceptions import PermissionDenied

from .exceptions import SimulatedFailure
from .models import WorkspaceMember

Role = WorkspaceMember.Role
ADMIN_ONLY = (Role.ADMIN,)
CAN_EDIT = (Role.ADMIN, Role.EDITOR)
ANY_MEMBER = (Role.ADMIN, Role.EDITOR, Role.VIEWER)


def member_workspace_ids(user):
    """IDs only -> values_list (no model instances needed)."""
    return WorkspaceMember.objects.filter(user=user).values_list("workspace_id", flat=True)


def get_role(user, workspace_id):
    return (
        WorkspaceMember.objects.filter(user=user, workspace_id=workspace_id)
        .values_list("role", flat=True)
        .first()
    )


def require_role(user, workspace, allowed):
    role = get_role(user, workspace.pk)
    if role is None:
        raise PermissionDenied("You are not a member of this workspace.")
    if role not in allowed:
        raise PermissionDenied(
            f"Your role '{role}' is not allowed to do this. Required: "
            f"{', '.join(str(r.value) for r in allowed)}."
        )
    return role


def maybe_simulate_failure(request):
    """Demo hook for the rollback video: send header `X-Simulate-Failure: true`
    (only honoured when DEBUG=True) to blow up *after* the writes but *before*
    the atomic block commits."""
    if settings.DEBUG and request.headers.get("X-Simulate-Failure", "").lower() == "true":
        raise SimulatedFailure()
