from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class CoverageItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    req_id: str
    status: Literal["matched", "adjacent", "missing"]
    matched_fact_ids: list[str] = Field(default_factory=list)
    rationale: str
    gap_question: Optional[str] = Field(
        default=None,
        description="Clarifying question for the user when status is missing or adjacent",
    )


class DiffItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diff_id: str = Field(..., description="Unique diff ID, e.g. D001")
    section: str
    original_fact_id: str
    original_text: str
    tailored_text: str
    source_fact_ids: list[str] = Field(..., min_length=1)
    req_ids: list[str] = Field(default_factory=list)
    coverage_basis: Literal["matched", "adjacent"]
    change_reason: str
    user_decision: Literal["pending", "accepted", "rejected"] = "pending"


class CoverLetterBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_id: str = Field(..., description="Unique block ID, e.g. CL01")
    block_type: Literal["opening", "body_match", "body_adjacent", "closing"]
    text: str = Field(..., min_length=1)
    source_fact_ids: list[str] = Field(default_factory=list)
    req_ids: list[str] = Field(default_factory=list)
    user_decision: Literal["pending", "accepted", "rejected"] = "pending"
