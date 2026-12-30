from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.api.deps import AppContainer, get_container
from app.auth.deps import require_admin
from app.schemas.auth import (
    AdminOverviewResponse,
    AdminSessionItem,
    AdminUsageResponse,
    AdminUserItem,
    UserPublic,
)

router = APIRouter(tags=["Admin"])


class AdminUserUpdateRequest(BaseModel):
    role: Optional[Literal["user", "admin"]] = None
    is_active: Optional[bool] = None


@router.get("/admin/overview", response_model=AdminOverviewResponse)
@router.get("/api/admin/overview", response_model=AdminOverviewResponse)
def admin_overview(
    _admin: UserPublic = Depends(require_admin),
    container: AppContainer = Depends(get_container),
):
    users = container.store.list_users_admin()
    sessions = container.store.list_all_sessions_admin(limit=100)
    usage = container.store.get_usage_analytics(range_key="all", page=1, page_size=10)
    judge_runs = sum(
        b.requests for b in usage.by_endpoint if b.key in ("judge_cv", "judge_cover_letter")
    )
    return AdminOverviewResponse(
        total_users=len(users),
        active_users=sum(1 for u in users if u.is_active),
        total_sessions=len(sessions),
        total_judge_runs=judge_runs,
        total_api_requests=usage.total_requests,
        total_tokens=usage.total_tokens,
        total_cost_usd=usage.total_cost_usd,
        recent_sessions=sessions[:8],
        recent_logs=usage.logs[:8],
    )


@router.get("/admin/users", response_model=list[AdminUserItem])
@router.get("/api/admin/users", response_model=list[AdminUserItem])
def admin_list_users(
    q: str = Query(default=""),
    _admin: UserPublic = Depends(require_admin),
    container: AppContainer = Depends(get_container),
):
    return container.store.list_users_admin(query=q)


@router.patch("/admin/users/{user_id}", response_model=UserPublic)
@router.patch("/api/admin/users/{user_id}", response_model=UserPublic)
def admin_update_user(
    user_id: str,
    payload: AdminUserUpdateRequest,
    admin: UserPublic = Depends(require_admin),
    container: AppContainer = Depends(get_container),
):
    if user_id == admin.id:
        if payload.is_active is False:
            raise HTTPException(status_code=400, detail="Admin không thể tự khóa tài khoản của chính mình.")
        if payload.role == "user":
            raise HTTPException(status_code=400, detail="Admin không thể tự hạ quyền của chính mình.")

    updated = container.store.update_user_admin(
        user_id=user_id,
        role=payload.role,
        is_active=payload.is_active,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")
    return UserPublic.from_record(updated)


@router.get("/admin/sessions", response_model=list[AdminSessionItem])
@router.get("/api/admin/sessions", response_model=list[AdminSessionItem])
def admin_list_sessions(
    user_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _admin: UserPublic = Depends(require_admin),
    container: AppContainer = Depends(get_container),
):
    return container.store.list_all_sessions_admin(user_id=user_id or None, limit=limit)


@router.delete("/admin/sessions/{session_id}")
@router.delete("/api/admin/sessions/{session_id}")
def admin_delete_session(
    session_id: str,
    _admin: UserPublic = Depends(require_admin),
    container: AppContainer = Depends(get_container),
):
    deleted = container.store.delete_session(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
    return {"deleted": True, "session_id": session_id}


@router.get("/admin/usage", response_model=AdminUsageResponse)
@router.get("/api/admin/usage", response_model=AdminUsageResponse)
def admin_usage_analytics(
    range: Literal["7d", "30d", "all"] = Query(default="7d"),
    user_id: Optional[str] = Query(default=None),
    model: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: UserPublic = Depends(require_admin),
    container: AppContainer = Depends(get_container),
):
    return container.store.get_usage_analytics(
        range_key=range,
        user_id=user_id or None,
        model=model or None,
        page=page,
        page_size=page_size,
    )
