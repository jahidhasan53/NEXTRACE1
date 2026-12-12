import uuid
from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.permissions import RoleName
from app.core.security import TokenValidationError, decode_token
from app.db.session import get_db
from app.models.user import User
from app.repositories.user_repository import UserRepository

_bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    """Resolve active Settings attached to FastAPI app state."""
    return getattr(request.app.state, "settings", None) or get_settings()


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> User:
    """Authenticate Bearer JWT access token and return active User from database."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_token(
            credentials.credentials, expected_type="access", cfg=cfg
        )
        user_id = uuid.UUID(str(payload["sub"]))
        token_version = int(payload.get("ver", -1))
    except (TokenValidationError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_repo = UserRepository()
    user = user_repo.get_by_id(db, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active or user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive or disabled.",
        )

    if user.token_version != token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been invalidated. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> User | None:
    """Resolve authenticated user if a valid Bearer token is provided; else None."""
    if credentials is None:
        return None
    try:
        return get_current_user(credentials=credentials, db=db, cfg=cfg)
    except HTTPException:
        return None


def require_authenticated_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Explicit dependency ensuring an active authenticated user."""
    return current_user


def require_role(*allowed_roles: RoleName | str) -> Callable[[User], User]:
    """Dependency factory enforcing RBAC membership against allowed roles."""
    allowed = {
        role.value if isinstance(role, RoleName) else str(role)
        for role in allowed_roles
    }

    def _role_guard(
        current_user: User = Depends(require_authenticated_user),
    ) -> User:
        user_roles = set(UserRepository.extract_role_names(current_user))
        if not user_roles.intersection(allowed):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this operation.",
            )
        return current_user

    return _role_guard


require_admin = require_role(RoleName.ADMIN)


def verify_resource_ownership(
    *,
    resource_owner_id: uuid.UUID,
    current_user: User,
    allow_admin: bool = False,
) -> None:
    """Enforce ownership boundary and prevent IDOR cross-user access."""
    if resource_owner_id == current_user.id:
        return
    if allow_admin:
        roles = set(UserRepository.extract_role_names(current_user))
        if RoleName.ADMIN.value in roles:
            return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have permission to access this resource.",
    )

