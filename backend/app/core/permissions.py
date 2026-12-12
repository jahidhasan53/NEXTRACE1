from enum import StrEnum


class RoleName(StrEnum):
    """Canonical RBAC role names supported by NEXTRACE."""

    ADMIN = "ADMIN"
    USER = "USER"


class PermissionScope(StrEnum):
    """Fine-grained authorization scopes mapped to RBAC roles."""

    USERS_READ_SELF = "users:read:self"
    USERS_WRITE_SELF = "users:write:self"
    USERS_MANAGE_ALL = "users:manage:all"

    SESSIONS_MANAGE_OWN = "sessions:manage:own"
    SESSIONS_READ_ALL = "sessions:read:all"

    PERMISSIONS_TEST_OWN = "permissions:test:own"

    AUDIT_READ_OWN = "audit:read:own"
    AUDIT_READ_ALL = "audit:read:all"

    SECURITY_EVENTS_MANAGE = "security_events:manage"
    REPORTS_READ_OWN = "reports:read:own"
    REPORTS_READ_ALL = "reports:read:all"
    SYSTEM_READ = "system:read"


ROLE_PERMISSIONS: dict[RoleName, frozenset[PermissionScope]] = {
    RoleName.USER: frozenset(
        {
            PermissionScope.USERS_READ_SELF,
            PermissionScope.USERS_WRITE_SELF,
            PermissionScope.SESSIONS_MANAGE_OWN,
            PermissionScope.PERMISSIONS_TEST_OWN,
            PermissionScope.AUDIT_READ_OWN,
            PermissionScope.REPORTS_READ_OWN,
        }
    ),
    RoleName.ADMIN: frozenset(PermissionScope),
}

