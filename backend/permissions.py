from enum import Enum

from fastapi import Depends, HTTPException

from auth_api import CurrentUser, get_current_user


# All application permissions
class Permission(str, Enum):

    READ_INCIDENT = "incident:read"
    CREATE_INCIDENT = "incident:create"
    INGEST_LOGS = "logs:ingest"
    START_INVESTIGATION = "investigation:start"
    APPROVE_REMEDIATION = "remediation:approve"
    MANAGE_USERS = "users:manage"
    EVALUATE = "evaluation:run"


# Role-to-permission mapping
ROLE_PERMISSIONS = {

    "viewer": frozenset({
        Permission.READ_INCIDENT
    }),

    "engineer": frozenset({
        Permission.READ_INCIDENT,
        Permission.CREATE_INCIDENT,
        Permission.INGEST_LOGS,
        Permission.START_INVESTIGATION
    }),

    "admin": frozenset({
        Permission.READ_INCIDENT,
        Permission.CREATE_INCIDENT,
        Permission.INGEST_LOGS,
        Permission.START_INVESTIGATION,
        Permission.APPROVE_REMEDIATION,
        Permission.MANAGE_USERS,
        Permission.EVALUATE
    })
}


# Permission checker
def require_permission(permission: Permission):

    def check_permission(
        user: CurrentUser = Depends(get_current_user)
    ):

        permissions = ROLE_PERMISSIONS.get(
            user.role,
            frozenset()
        )

        if permission not in permissions:

            raise HTTPException(
                status_code=403,
                detail="Insufficient permissions"
            )

        return user

    return check_permission