from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class UserRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    email: str
    name: str
    avatar_url: Optional[str] = None
    google_id: Optional[str] = None
    password_hash: Optional[str] = None
    role: Literal["user", "admin"] = "user"
    is_active: bool = True
    created_at: str = ""
    last_login_at: Optional[str] = None


class UserPublic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    email: str
    name: str
    avatar_url: Optional[str] = None
    auth_provider: Literal["google", "email"] = "email"
    role: Literal["user", "admin"] = "user"
    is_active: bool = True
    created_at: str = ""
    last_login_at: Optional[str] = None

    @classmethod
    def from_record(cls, rec: UserRecord) -> "UserPublic":
        return cls(
            id=rec.id,
            email=rec.email,
            name=rec.name,
            avatar_url=rec.avatar_url,
            auth_provider="google" if rec.google_id else "email",
            role=rec.role,
            is_active=rec.is_active,
            created_at=rec.created_at,
            last_login_at=rec.last_login_at,
        )


class AuthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user: UserPublic
    access_token: str


class ApiUsageLog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    user_id: Optional[str] = None
    user_name: Optional[str] = None
    user_email: Optional[str] = None
    session_id: Optional[str] = None
    endpoint: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: int = 0
    status: Literal["success", "error"] = "success"
    error_message: Optional[str] = None
    created_at: str = ""


class AdminUserItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    email: str
    name: str
    avatar_url: Optional[str] = None
    auth_provider: Literal["google", "email"] = "email"
    role: Literal["user", "admin"] = "user"
    is_active: bool = True
    created_at: str = ""
    last_login_at: Optional[str] = None
    sessions_count: int = 0
    total_tokens: int = 0
    total_cost_usd: float = 0.0


class AdminSessionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    user_id: Optional[str] = None
    owner_name: str = "Unassigned"
    owner_email: str = ""
    candidate_name: str = "Candidate"
    target_role: str = ""
    company_name: str = ""
    updated_at: str = ""
    jd_reqs_count: int = 0
    diffs_count: int = 0
    accepted_diffs_count: int = 0
    cv_judge_score: Optional[float] = None
    cl_judge_score: Optional[float] = None
    verified_passed: Optional[bool] = None


class DailyUsagePoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    requests: int
    tokens: int
    cost_usd: float


class BreakdownItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    subkey: str = ""
    requests: int
    tokens: int
    cost_usd: float


class TopUserUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: Optional[str] = None
    name: str
    email: str
    requests: int
    tokens: int
    cost_usd: float


class AdminUsageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    range: str
    total_requests: int
    total_prompt_tokens: int
    total_completion_tokens: int
    total_tokens: int
    total_cost_usd: float
    error_rate: float
    avg_latency_ms: int
    daily_series: list[DailyUsagePoint] = Field(default_factory=list)
    by_model: list[BreakdownItem] = Field(default_factory=list)
    by_endpoint: list[BreakdownItem] = Field(default_factory=list)
    top_users: list[TopUserUsage] = Field(default_factory=list)
    logs: list[ApiUsageLog] = Field(default_factory=list)
    total_logs: int = 0
    page: int = 1
    page_size: int = 20
    available_models: list[str] = Field(default_factory=list)


class AdminOverviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_users: int
    active_users: int
    total_sessions: int
    total_judge_runs: int
    total_api_requests: int
    total_tokens: int
    total_cost_usd: float
    recent_sessions: list[AdminSessionItem] = Field(default_factory=list)
    recent_logs: list[ApiUsageLog] = Field(default_factory=list)
