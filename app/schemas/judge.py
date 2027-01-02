from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class OriginalCvStyle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_format: Literal["pdf", "docx", "md", "text"] = "text"
    primary_font: str = "Inter"
    body_font_size_pt: float = 9.8
    heading_font_size_pt: float = 11.5
    name_font_size_pt: float = 16.5
    primary_color: str = "#18181b"
    accent_color: str = "#18181b"
    layout_columns: Literal[1, 2] = 1
    left_column_ratio: float = 0.34
    section_order: list[str] = Field(default_factory=list)
    left_sections: list[str] = Field(default_factory=list)
    right_sections: list[str] = Field(default_factory=list)
    preserves_original_docx: bool = False


class CandidateContact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = "Candidate"
    email: Optional[str] = None
    phone: Optional[str] = None
    links: list[str] = Field(default_factory=list)
    location: Optional[str] = None


class AssembledBullet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_id: str
    role: Optional[str] = None
    period: Optional[str] = None
    text: str
    is_tailored: bool = False
    diff_id: Optional[str] = None


class AssembledSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section: str
    title: str
    bullets: list[AssembledBullet] = Field(default_factory=list)


class AssembledCv(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact: CandidateContact
    sections: list[AssembledSection] = Field(default_factory=list)
    markdown: str = ""


class AssembledCoverLetterBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_id: str
    block_type: str
    text: str
    source_fact_ids: list[str] = Field(default_factory=list)


class AssembledCoverLetter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact: CandidateContact
    subject: str
    target_role: str = ""
    company_name: str = ""
    blocks: list[AssembledCoverLetterBlock] = Field(default_factory=list)
    markdown: str = ""


class AssembledDocumentsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    accepted_diffs_count: int
    total_diffs_count: int
    accepted_blocks_count: int
    total_blocks_count: int
    cover_letter_is_draft_preview: bool = False
    cv: AssembledCv
    cover_letter: AssembledCoverLetter
    cv_html: str
    cover_letter_html: str
    original_style: Optional[OriginalCvStyle] = None
    has_original_file: bool = False
    original_file_ext: Optional[str] = None
    previous_snapshots: Optional["PreviousSnapshotsStore"] = None
    output_language: Literal["auto", "en", "vi"] = "auto"
    translations: Optional["TranslationsCacheStore"] = None


class JudgeIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = ""
    target: Literal["cv", "cover_letter"]
    severity: Literal["critical", "warning"]
    status: Literal["open", "ignored", "fixed"] = "open"
    excerpt: str
    reason: str
    suggestion: str


class JudgeReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: Literal["cv", "cover_letter"] = "cv"
    groundedness_score: float = Field(..., ge=1.0, le=10.0)
    jd_alignment_score: float = Field(..., ge=1.0, le=10.0)
    ats_readability_score: float = Field(..., ge=1.0, le=10.0)
    tone_naturalness_score: float = Field(..., ge=1.0, le=10.0)
    overall_score: float = Field(..., ge=1.0, le=10.0)
    verdict: Literal["PASS", "NEEDS_REVIEW"]
    summary: str = ""
    model_used: str = ""
    judged_at: str = ""
    stale: bool = False
    issues: list[JudgeIssue] = Field(default_factory=list)


class JudgeReportsStore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cv: Optional[JudgeReport] = None
    cover_letter: Optional[JudgeReport] = None


class EditedDocumentsStore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cv: Optional[AssembledCv] = None
    cover_letter: Optional[AssembledCoverLetter] = None


class CvSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: AssembledCv
    judge_report: Optional[JudgeReport] = None
    created_at: str = ""


class CoverLetterSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: AssembledCoverLetter
    judge_report: Optional[JudgeReport] = None
    created_at: str = ""


class PreviousSnapshotsStore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cv: Optional[CvSnapshot] = None
    cover_letter: Optional[CoverLetterSnapshot] = None


class TranslationCacheEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cv: AssembledCv
    cover_letter: AssembledCoverLetter
    updated_at: str = ""


class TranslationsCacheStore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vi: Optional[TranslationCacheEntry] = None
    en: Optional[TranslationCacheEntry] = None


AssembledDocumentsResponse.model_rebuild()
