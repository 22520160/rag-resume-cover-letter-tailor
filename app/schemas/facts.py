from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class CvFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_id: str = Field(..., description="Unique atomic fact ID, e.g. F001")
    section: Literal[
        "summary",
        "experience",
        "project",
        "education",
        "skill",
        "certification",
        "other",
    ]
    role: Optional[str] = Field(default=None, description="Role and organization, if applicable")
    period: Optional[str] = Field(default=None, description="Date range, e.g. 2022-03 - 2024-08")
    content: str = Field(..., min_length=1, description="Atomic factual statement from the CV")
    metrics: list[str] = Field(default_factory=list, description="Exact numbers/KPIs in this fact")
    entities: list[str] = Field(default_factory=list, description="Technologies, tools, certifications")
    raw_span: Optional[str] = Field(default=None, description="Original verbatim line/snippet")


class JdReq(BaseModel):
    model_config = ConfigDict(extra="forbid")

    req_id: str = Field(..., description="Unique JD requirement ID, e.g. R001")
    type: Literal["must_have", "nice_to_have", "responsibility"]
    content: str = Field(..., min_length=1, description="Structured requirement statement")
    keywords: list[str] = Field(default_factory=list, description="Key technologies or skills")
