from typing import Optional

from fastapi import Cookie, Depends, Header, HTTPException

from app.api.deps import AppContainer, get_container
from app.auth.security import decode_access_token
from app.schemas.auth import UserPublic
from app.schemas.verification import SessionState

ACCESS_COOKIE_NAME = "access_token"


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    access_token: Optional[str] = Cookie(default=None, alias=ACCESS_COOKIE_NAME),
    container: AppContainer = Depends(get_container),
) -> UserPublic:
    token: Optional[str] = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif access_token:
        token = access_token.strip()

    if not token:
        raise HTTPException(status_code=401, detail="Chưa đăng nhập. Vui lòng đăng nhập để tiếp tục.")

    payload = decode_access_token(token, container.settings.jwt_secret_key)
    if not payload or not payload.get("sub"):
        raise HTTPException(status_code=401, detail="Phiên đăng nhập đã hết hạn hoặc không hợp lệ.")

    rec = container.store.get_user_by_id(str(payload["sub"]))
    if rec is None:
        raise HTTPException(status_code=401, detail="Tài khoản không tồn tại.")
    if not rec.is_active:
        raise HTTPException(status_code=403, detail="Tài khoản của bạn đã bị khóa bởi quản trị viên.")

    return UserPublic.from_record(rec)


def require_admin(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập trang quản trị.")
    return current_user


def assert_session_access(state: Optional[SessionState], current_user: UserPublic, session_id: str) -> SessionState:
    if state is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
    if current_user.role == "admin":
        return state
    if state.user_id is None or state.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập phiên làm việc này.")
    return state
