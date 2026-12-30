from datetime import datetime, timezone
import hashlib
import hmac
import secrets
import time
from urllib.parse import urlencode
import uuid

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Response
from fastapi.responses import RedirectResponse
import httpx
from pydantic import BaseModel, Field

from app.api.deps import AppContainer, get_container
from app.auth.deps import ACCESS_COOKIE_NAME, get_current_user
from app.auth.security import create_access_token, hash_password, verify_password
from app.schemas.auth import AuthResponse, UserPublic, UserRecord

router = APIRouter(tags=["Authentication"])

OAUTH_STATE_COOKIE = "google_oauth_state"


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=1, max_length=128)


class GoogleIdTokenRequest(BaseModel):
    id_token: str = Field(..., min_length=10)


def _cookie_params(container: AppContainer) -> tuple[bool, str]:
    """Use SameSite=None; Secure on HTTPS production (Vercel <-> Render),
    and SameSite=Lax; Secure=False on local HTTP dev."""
    if container.settings.is_https_production:
        return True, "none"
    return False, "lax"


def _set_auth_cookie(
    response: Response,
    token: str,
    expire_hours: int,
    container: AppContainer,
) -> None:
    secure, samesite = _cookie_params(container)
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite=samesite,
        secure=secure,
        max_age=expire_hours * 3600,
        path="/",
    )


def _create_signed_oauth_state(secret_key: str) -> str:
    nonce = secrets.token_urlsafe(16)
    ts = str(int(time.time()))
    payload = f"{nonce}.{ts}"
    sig = hmac.new(secret_key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return f"{payload}.{sig}"


def _verify_signed_oauth_state(state: str, secret_key: str, max_age_sec: int = 600) -> bool:
    parts = (state or "").split(".")
    if len(parts) != 3:
        return False
    nonce, ts_str, sig = parts
    try:
        ts = int(ts_str)
    except ValueError:
        return False
    if abs(int(time.time()) - ts) > max_age_sec:
        return False
    payload = f"{nonce}.{ts_str}"
    expected = hmac.new(secret_key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return secrets.compare_digest(sig, expected)


def _issue_session_auth(
    user_rec: UserRecord,
    response: Response,
    container: AppContainer,
) -> AuthResponse:
    if user_rec.role == "admin":
        container.store.claim_orphan_sessions(user_rec.id)
    token = create_access_token(
        user_id=user_rec.id,
        email=user_rec.email,
        role=user_rec.role,
        secret_key=container.settings.jwt_secret_key,
        expire_hours=container.settings.jwt_expire_hours,
    )
    _set_auth_cookie(response, token, container.settings.jwt_expire_hours, container)
    return AuthResponse(user=UserPublic.from_record(user_rec), access_token=token)


def _do_register(req: RegisterRequest, response: Response, container: AppContainer) -> AuthResponse:
    email_norm = req.email.strip().lower()
    if "@" not in email_norm or "." not in email_norm.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Địa chỉ email không hợp lệ.")

    if container.store.get_user_by_email(email_norm) is not None:
        raise HTTPException(status_code=409, detail="Email này đã được đăng ký.")

    now_iso = datetime.now(timezone.utc).isoformat()
    role = "admin" if email_norm in container.settings.admin_email_set else "user"
    rec = UserRecord(
        id=uuid.uuid4().hex[:16],
        email=email_norm,
        name=req.name.strip(),
        password_hash=hash_password(req.password),
        role=role,
        is_active=True,
        created_at=now_iso,
        last_login_at=now_iso,
    )
    created = container.store.create_user(rec)
    return _issue_session_auth(created, response, container)


def _do_login(req: LoginRequest, response: Response, container: AppContainer) -> AuthResponse:
    email_norm = req.email.strip().lower()
    rec = container.store.get_user_by_email(email_norm)
    if rec is None or not verify_password(req.password, rec.password_hash):
        raise HTTPException(status_code=401, detail="Email hoặc mật khẩu không đúng.")
    if not rec.is_active:
        raise HTTPException(status_code=403, detail="Tài khoản của bạn đã bị khóa bởi quản trị viên.")

    now_iso = datetime.now(timezone.utc).isoformat()
    promoted_role = "admin" if (email_norm in container.settings.admin_email_set and rec.role != "admin") else None
    updated = container.store.update_user_login(rec.id, last_login_at=now_iso, role=promoted_role) or rec
    return _issue_session_auth(updated, response, container)


def _upsert_google_user(
    google_id: str,
    email: str,
    name: str,
    avatar_url: str | None,
    container: AppContainer,
) -> UserRecord:
    email_norm = email.strip().lower()
    now_iso = datetime.now(timezone.utc).isoformat()
    is_admin_email = email_norm in container.settings.admin_email_set

    existing = container.store.get_user_by_google_id(google_id) or container.store.get_user_by_email(email_norm)
    if existing is not None:
        if not existing.is_active:
            raise HTTPException(status_code=403, detail="Tài khoản của bạn đã bị khóa bởi quản trị viên.")
        promoted = "admin" if (is_admin_email and existing.role != "admin") else None
        return (
            container.store.update_user_login(
                existing.id,
                last_login_at=now_iso,
                name=name or existing.name,
                avatar_url=avatar_url or existing.avatar_url,
                google_id=google_id,
                role=promoted,
            )
            or existing
        )

    rec = UserRecord(
        id=uuid.uuid4().hex[:16],
        email=email_norm,
        name=name or email_norm.split("@")[0],
        avatar_url=avatar_url,
        google_id=google_id,
        password_hash=None,
        role="admin" if is_admin_email else "user",
        is_active=True,
        created_at=now_iso,
        last_login_at=now_iso,
    )
    return container.store.create_user(rec)


def _do_google_login_redirect(container: AppContainer) -> RedirectResponse:
    if not container.settings.google_client_id or not container.settings.google_client_secret:
        raise HTTPException(
            status_code=501,
            detail="Google Login chưa được cấu hình (thiếu GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET trong .env).",
        )
    state = _create_signed_oauth_state(container.settings.jwt_secret_key)
    params = urlencode(
        {
            "client_id": container.settings.google_client_id,
            "redirect_uri": container.settings.google_redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "access_type": "online",
            "prompt": "select_account",
        }
    )
    secure, samesite = _cookie_params(container)
    resp = RedirectResponse(url=f"https://accounts.google.com/o/oauth2/v2/auth?{params}", status_code=302)
    resp.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=state,
        httponly=True,
        samesite=samesite,
        secure=secure,
        max_age=600,
        path="/",
    )
    return resp


def _do_google_callback(
    code: str,
    state: str,
    saved_state: str | None,
    container: AppContainer,
) -> RedirectResponse:
    frontend_base = container.settings.frontend_url.rstrip("/")
    cookie_matches = bool(saved_state and secrets.compare_digest(saved_state, state))
    sig_valid = _verify_signed_oauth_state(state, container.settings.jwt_secret_key)
    if not (cookie_matches or sig_valid):
        return RedirectResponse(url=f"{frontend_base}/login?error=invalid_oauth_state", status_code=302)

    try:
        with httpx.Client(timeout=15.0) as client:
            tok_resp = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": container.settings.google_client_id,
                    "client_secret": container.settings.google_client_secret,
                    "redirect_uri": container.settings.google_redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            tok_resp.raise_for_status()
            access_tok = tok_resp.json()["access_token"]

            info_resp = client.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {access_tok}"},
            )
            info_resp.raise_for_status()
            profile = info_resp.json()
    except Exception:  # noqa: BLE001
        return RedirectResponse(url=f"{frontend_base}/login?error=google_exchange_failed", status_code=302)

    try:
        user_rec = _upsert_google_user(
            google_id=str(profile["sub"]),
            email=str(profile["email"]),
            name=str(profile.get("name") or ""),
            avatar_url=profile.get("picture"),
            container=container,
        )
    except HTTPException:
        return RedirectResponse(url=f"{frontend_base}/login?error=account_locked", status_code=302)

    if user_rec.role == "admin":
        container.store.claim_orphan_sessions(user_rec.id)

    jwt_tok = create_access_token(
        user_id=user_rec.id,
        email=user_rec.email,
        role=user_rec.role,
        secret_key=container.settings.jwt_secret_key,
        expire_hours=container.settings.jwt_expire_hours,
    )
    # Pass JWT in URL fragment (#token=...) as Safari/cross-site fallback alongside HttpOnly Cookie
    redirect = RedirectResponse(url=f"{frontend_base}/#token={jwt_tok}", status_code=302)
    secure, samesite = _cookie_params(container)
    redirect.delete_cookie(OAUTH_STATE_COOKIE, path="/", samesite=samesite, secure=secure)
    _set_auth_cookie(redirect, jwt_tok, container.settings.jwt_expire_hours, container)
    return redirect


# --- Register routes at BOTH /auth/* (for Vite /api proxy) AND /api/auth/* (direct) ---
@router.get("/auth/config")
@router.get("/api/auth/config")
def auth_config(container: AppContainer = Depends(get_container)):
    return {
        "google_enabled": bool(
            container.settings.google_client_id and container.settings.google_client_secret
        ),
        "google_client_id": container.settings.google_client_id or None,
    }


@router.post("/auth/register", response_model=AuthResponse)
@router.post("/api/auth/register", response_model=AuthResponse)
def register(req: RegisterRequest, response: Response, container: AppContainer = Depends(get_container)):
    return _do_register(req, response, container)


@router.post("/auth/login", response_model=AuthResponse)
@router.post("/api/auth/login", response_model=AuthResponse)
def login(req: LoginRequest, response: Response, container: AppContainer = Depends(get_container)):
    return _do_login(req, response, container)


@router.get("/auth/me", response_model=UserPublic)
@router.get("/api/auth/me", response_model=UserPublic)
def get_me(current_user: UserPublic = Depends(get_current_user)):
    return current_user


@router.post("/auth/logout")
@router.post("/api/auth/logout")
def logout(response: Response, container: AppContainer = Depends(get_container)):
    secure, samesite = _cookie_params(container)
    response.delete_cookie(ACCESS_COOKIE_NAME, path="/", samesite=samesite, secure=secure)
    return {"ok": True}


@router.get("/auth/google/login")
@router.get("/api/auth/google/login")
def google_login(container: AppContainer = Depends(get_container)):
    return _do_google_login_redirect(container)


@router.get("/auth/google/callback")
@router.get("/api/auth/google/callback")
def google_callback(
    code: str = Query(...),
    state: str = Query(...),
    saved_state: str | None = Cookie(default=None, alias=OAUTH_STATE_COOKIE),
    container: AppContainer = Depends(get_container),
):
    return _do_google_callback(code, state, saved_state, container)


@router.post("/auth/google/token", response_model=AuthResponse)
@router.post("/api/auth/google/token", response_model=AuthResponse)
def google_id_token_login(
    req: GoogleIdTokenRequest,
    response: Response,
    container: AppContainer = Depends(get_container),
):
    if not container.settings.google_client_id:
        raise HTTPException(status_code=501, detail="GOOGLE_CLIENT_ID chưa được cấu hình.")
    try:
        with httpx.Client(timeout=10.0) as client:
            r = client.get("https://oauth2.googleapis.com/tokeninfo", params={"id_token": req.id_token})
            r.raise_for_status()
            info = r.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=401, detail="Google ID token không hợp lệ.") from exc

    if info.get("aud") != container.settings.google_client_id:
        raise HTTPException(status_code=401, detail="Google token audience mismatch.")

    user_rec = _upsert_google_user(
        google_id=str(info["sub"]),
        email=str(info["email"]),
        name=str(info.get("name") or ""),
        avatar_url=info.get("picture"),
        container=container,
    )
    return _issue_session_auth(user_rec, response, container)
