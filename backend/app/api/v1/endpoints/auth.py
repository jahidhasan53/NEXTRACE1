from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import (
    clear_auth_cookies,
    set_auth_cookies,
    verify_csrf_double_submit,
)
from app.db.session import get_db
from app.dependencies.auth import (
    get_app_settings,
    get_optional_current_user,
    require_authenticated_user,
)
from app.middleware.rate_limit import extract_client_ip
from app.models.user import User
from app.schemas.auth import (
    AuthMessageResponse,
    AuthUserResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
)
from app.schemas.common import ErrorResponse
from app.services.auth_service import AuthService

router = APIRouter()
auth_service = AuthService()


def _request_meta(request: Request) -> tuple[str | None, str | None, str | None]:
    return (
        extract_client_ip(request),
        request.headers.get("User-Agent"),
        getattr(request.state, "request_id", None),
    )


@router.post(
    "/register",
    response_model=AuthUserResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
    },
    summary="Register a new user account",
    description="Creates a new standard USER account with Argon2id password hashing.",
)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthUserResponse:
    ip_address, user_agent, request_id = _request_meta(request)
    return auth_service.register(
        db,
        payload=payload,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.post(
    "/login",
    response_model=TokenResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorResponse},
    },
    summary="Authenticate and issue access & HttpOnly refresh cookies",
    description="Validates credentials with rate limiting and sets HttpOnly refresh + CSRF cookies.",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> TokenResponse:
    ip_address, user_agent, request_id = _request_meta(request)
    token_response, refresh_token, csrf_token = auth_service.login(
        db,
        identifier=payload.identifier,
        password=payload.password,
        cfg=cfg,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
        include_refresh_in_body=False,
    )
    set_auth_cookies(
        response,
        refresh_token=refresh_token,
        csrf_token=csrf_token,
        cfg=cfg,
    )
    return token_response


@router.post(
    "/refresh",
    response_model=TokenResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    },
    summary="Rotate refresh session and issue a new access token",
    description=(
        "Uses HttpOnly refresh cookie (with CSRF double-submit header) or JSON refresh_token "
        "to atomically rotate the refresh token and detect token reuse."
    ),
)
def refresh_tokens(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> TokenResponse:
    ip_address, user_agent, request_id = _request_meta(request)
    cookie_token = request.cookies.get(cfg.REFRESH_COOKIE_NAME)

    if cookie_token:
        verify_csrf_double_submit(request, cfg=cfg)
        raw_refresh_token = cookie_token
    elif payload and payload.refresh_token:
        raw_refresh_token = payload.refresh_token
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is required.",
        )

    token_response, new_refresh_token, new_csrf_token = auth_service.refresh_tokens(
        db,
        raw_refresh_token=raw_refresh_token,
        cfg=cfg,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
        include_refresh_in_body=False,
    )
    set_auth_cookies(
        response,
        refresh_token=new_refresh_token,
        csrf_token=new_csrf_token,
        cfg=cfg,
    )
    return token_response


@router.post(
    "/logout",
    response_model=AuthMessageResponse,
    responses={
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    },
    summary="Logout and revoke refresh session(s)",
    description="Revokes the current refresh session (or all sessions) and clears auth cookies.",
)
def logout(
    request: Request,
    response: Response,
    payload: LogoutRequest | None = Body(default=None),
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> AuthMessageResponse:
    ip_address, user_agent, request_id = _request_meta(request)
    cookie_token = request.cookies.get(cfg.REFRESH_COOKIE_NAME)

    if cookie_token:
        verify_csrf_double_submit(request, cfg=cfg)
        raw_refresh_token = cookie_token
    else:
        raw_refresh_token = payload.refresh_token if payload else None

    all_sessions = payload.all_sessions if payload else False
    auth_service.logout(
        db,
        raw_refresh_token=raw_refresh_token,
        current_user=current_user,
        all_sessions=all_sessions,
        cfg=cfg,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    clear_auth_cookies(response, cfg=cfg)
    return AuthMessageResponse(message="Logged out successfully.")


@router.get(
    "/me",
    response_model=AuthUserResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    },
    summary="Get current authenticated user",
    description="Returns profile and role metadata for the authenticated access token holder.",
)
def get_me(
    current_user: User = Depends(require_authenticated_user),
) -> AuthUserResponse:
    return auth_service.to_auth_user(current_user)


@router.post(
    "/change-password",
    response_model=AuthMessageResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
    },
    summary="Change authenticated user's password",
    description="Updates password with Argon2id, increments token_version, and revokes all active sessions.",
)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> AuthMessageResponse:
    ip_address, user_agent, request_id = _request_meta(request)
    auth_service.change_password(
        db,
        user=current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    clear_auth_cookies(response, cfg=cfg)
    return AuthMessageResponse(
        message="Password changed successfully. All active sessions have been revoked."
    )


@router.post(
    "/forgot-password",
    response_model=AuthMessageResponse,
    responses={
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorResponse},
    },
    summary="Request password reset",
    description="Generates a short-lived single-use reset token without disclosing whether the email exists.",
)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> AuthMessageResponse:
    ip_address, user_agent, request_id = _request_meta(request)
    message, _raw_token = auth_service.request_password_reset(
        db,
        email=str(payload.email),
        cfg=cfg,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    return AuthMessageResponse(message=message)


@router.post(
    "/reset-password",
    response_model=AuthMessageResponse,
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
    },
    summary="Complete password reset",
    description="Validates single-use reset token, updates password, and revokes all active sessions.",
)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> AuthMessageResponse:
    ip_address, user_agent, request_id = _request_meta(request)
    auth_service.reset_password(
        db,
        raw_token=payload.token,
        new_password=payload.new_password,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    clear_auth_cookies(response, cfg=cfg)
    return AuthMessageResponse(
        message="Password has been reset successfully. Please sign in with your new password."
    )

