from collections import defaultdict
from datetime import datetime, timezone
import html
import re
from typing import Literal, Optional
import unicodedata

from app.schemas.judge import (
    AssembledBullet,
    AssembledCoverLetter,
    AssembledCoverLetterBlock,
    AssembledCv,
    AssembledDocumentsResponse,
    AssembledSection,
    CandidateContact,
    OriginalCvStyle,
    TranslationCacheEntry,
)
from app.schemas.verification import SessionState

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(r"(?:\+?\d[\d\s().-]{7,14}\d)")
URL_RE = re.compile(r"https?://[^\s|;,<>\"'()]+")
VN_DIACRITIC_RE = re.compile(r"[ăâđêôơưàáạảãằắặẳẵầấậẩẫèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]", re.IGNORECASE)
FACT_TAG_INLINE_RE = re.compile(r"\[F\d{2,4}\]\s*")

SECTION_TITLES_EN: dict[str, str] = {
    "summary": "Summary",
    "experience": "Experience",
    "project": "Projects",
    "skill": "Skills",
    "education": "Education",
    "certification": "Certifications",
    "other": "Additional",
}

SECTION_TITLES_VI: dict[str, str] = {
    "summary": "Tóm tắt chuyên môn",
    "experience": "Kinh nghiệm làm việc",
    "project": "Dự án tiêu biểu",
    "skill": "Kỹ năng",
    "education": "Học vấn",
    "certification": "Chứng chỉ",
    "other": "Thông tin thêm",
}

SECTION_TITLES: dict[str, str] = SECTION_TITLES_EN

DEFAULT_SECTION_ORDER = [
    "summary",
    "experience",
    "project",
    "skill",
    "education",
    "certification",
    "other",
]


_EN_PROSE_CUES_RE = re.compile(
    r"\b(?:the|and|with|for|of|to|in|on|by|an|as|at|from|using|into|that|this|"
    r"worked|built|supported|developed|designed|implemented|managed|created|set|"
    r"operating|experience|experienced|skills|education|summary|intern|engineer|"
    r"system|systems|website|database|databases|information|technologies|development|"
    r"product|application|applications|project|projects|bachelor|university|responsible)\b",
    re.IGNORECASE,
)


def has_vietnamese_diacritics(text: str, min_chars: int = 2) -> bool:
    return len(VN_DIACRITIC_RE.findall(text or "")) >= min_chars


def is_vietnamese_text(text: str) -> bool:
    """Detect whether `text` is predominantly Vietnamese (safe against English CVs that only
    contain a Vietnamese candidate name or university/ward name)."""
    raw = (text or "").strip()
    if not raw:
        return False
    words = re.findall(r"[^\W\d_]+", raw, flags=re.UNICODE)
    if not words:
        return False
    vn_chars = len(VN_DIACRITIC_RE.findall(raw))
    if len(words) <= 8:
        return vn_chars >= 2
    vn_words = sum(1 for w in words if VN_DIACRITIC_RE.search(w))
    en_cues = len(_EN_PROSE_CUES_RE.findall(raw))
    vn_ratio = vn_words / len(words)
    if vn_ratio >= 0.18:
        return True
    return vn_words >= 4 and vn_words >= en_cues and vn_ratio >= 0.10


def resolve_document_language(
    output_language: Literal["auto", "en", "vi"] = "auto",
    sample_text: str = "",
) -> Literal["en", "vi"]:
    if output_language in ("en", "vi"):
        return output_language
    return "vi" if is_vietnamese_text(sample_text) else "en"


def get_section_titles(lang: Literal["en", "vi"]) -> dict[str, str]:
    return SECTION_TITLES_VI if lang == "vi" else SECTION_TITLES_EN


def clean_cover_letter_prose(text: str) -> str:
    """Clean a cover letter block into pure prose: strip [Fxxx], bullets, duplicate salutation/sign-off."""
    t = FACT_TAG_INLINE_RE.sub("", text or "").strip()
    # Strip leading salutation line if duplicated inside opening block
    t = re.sub(
        r"^(?:dear\s+[^,\n]+,|kính\s+gửi\s+[^,\n]+,)\s*",
        "",
        t,
        flags=re.IGNORECASE,
    ).strip()
    # Strip trailing Sincerely / Best regards / Trân trọng + candidate name
    t = re.sub(
        r"\n*(?:sincerely|best\s+regards|warm\s+regards|kind\s+regards|trân\s+trọng),?[\s\S]*$",
        "",
        t,
        flags=re.IGNORECASE,
    ).strip()
    # Convert accidental bullet lines into smooth prose sentences
    lines = [re.sub(r"^[-*•▪●]+\s*", "", ln.strip()) for ln in t.splitlines() if ln.strip()]
    joined = " ".join(lines)
    return re.sub(r"\s{2,}", " ", joined).strip()


def get_cover_letter_template_fields(
    cl: AssembledCoverLetter,
    raw_jd: str = "",
    output_language: Literal["auto", "en", "vi"] = "auto",
) -> dict[str, str]:
    """Build minimalist 1-page A4 cover letter header, date, salutation, and sign-off fields."""
    sample = raw_jd.strip() or f"{cl.subject} {' '.join(b.text for b in cl.blocks)}"
    lang = resolve_document_language(output_language, sample)
    use_vi = lang == "vi"

    now = datetime.now()
    date_str = now.strftime("%d/%m/%Y") if use_vi else now.strftime("%d %B %Y").lstrip("0")

    role = cl.target_role.strip()
    custom_subject = cl.subject.strip()
    if use_vi:
        if not custom_subject or custom_subject.lower().startswith("application for"):
            app_line = f"Đơn ứng tuyển vị trí {role}" if role else "Đơn ứng tuyển"
        else:
            app_line = custom_subject
        salutation = "Kính gửi Bộ phận Tuyển dụng,"
        signoff = "Trân trọng,"
    else:
        if not custom_subject or custom_subject.lower().startswith("đơn ứng tuyển"):
            app_line = f"Application for {role}" if role else "Application for Position"
        else:
            app_line = custom_subject
        salutation = "Dear Recruitment Team,"
        signoff = "Sincerely,"

    return {
        "upper_name": (cl.contact.full_name or "CANDIDATE").upper(),
        "application_line": app_line,
        "date_line": date_str,
        "salutation": salutation,
        "signoff": signoff,
        "signature_name": cl.contact.full_name or "Candidate",
    }


def extract_candidate_contact(raw_cv: str, fallback_name: str = "Candidate") -> CandidateContact:
    """Extract candidate contact details (email, phone, links, location) from raw CV header."""
    header_lines = [ln.strip() for ln in raw_cv.splitlines()[:10] if ln.strip()]
    header_blob = "\n".join(header_lines)

    email_m = EMAIL_RE.search(header_blob)
    email = email_m.group(0) if email_m else None

    phone: Optional[str] = None
    for pm in PHONE_RE.finditer(header_blob):
        cand = pm.group(0).strip()
        digits = re.sub(r"\D", "", cand)
        if 9 <= len(digits) <= 13 and not re.match(r"^(?:19|20)\d{2}\s*[-/]", cand):
            phone = cand
            break

    links = list(dict.fromkeys(URL_RE.findall(header_blob)))[:4]

    location_cues = (
        "ho chi minh",
        "hồ chí minh",
        "tp.hcm",
        "tp. hcm",
        "hà nội",
        "hanoi",
        "da nang",
        "đà nẵng",
        "vietnam",
        "việt nam",
        "phường ",
        "quận ",
        " ward",
        " district",
    )
    location: Optional[str] = None
    for ln in header_lines:
        m_loc = re.search(r"(?:location|địa chỉ|address)\s*:\s*([^|\n]+)", ln, re.IGNORECASE)
        if m_loc:
            location = m_loc.group(1).strip()
            break
        # Check pipe/bullet-delimited segments first (e.g. "Email: ... | SĐT: ... | Phường Thạnh Mỹ Tây, TP. Hồ Chí Minh")
        segments = [seg.strip() for seg in re.split(r"[|•·]", ln) if seg.strip()]
        for seg in segments:
            if any(cue in seg.lower() for cue in location_cues):
                cleaned = URL_RE.sub("", EMAIL_RE.sub("", seg))
                if phone:
                    cleaned = cleaned.replace(phone, "")
                cleaned = re.sub(r"^(?:email|phone|sđt|tel|điện thoại)\s*:\s*", "", cleaned, flags=re.IGNORECASE)
                cleaned = re.sub(r"[📞✉🔗]+", " ", cleaned)
                cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,;-")
                if 4 <= len(cleaned) <= 90:
                    location = cleaned
                    break
        if location:
            break

    return CandidateContact(
        full_name=fallback_name or "Candidate",
        email=email,
        phone=phone,
        links=links,
        location=location,
    )


def build_cv_markdown(cv: AssembledCv) -> str:
    lines: list[str] = [f"# {cv.contact.full_name}"]
    contact_parts = [
        p for p in [cv.contact.email, cv.contact.phone, cv.contact.location, *cv.contact.links] if p
    ]
    if contact_parts:
        lines.append(" | ".join(contact_parts))
    lines.append("")
    for sec in cv.sections:
        lines.append(f"## {sec.title}")
        last_role_hdr = None
        for b in sec.bullets:
            role_hdr = b.role
            if role_hdr and b.period:
                role_hdr = f"{role_hdr} ({b.period})"
            if role_hdr and role_hdr != last_role_hdr:
                lines.append(f"### {role_hdr}")
                last_role_hdr = role_hdr
            lines.append(f"- {b.text}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def build_cover_letter_markdown(
    cl: AssembledCoverLetter,
    raw_jd: str = "",
    output_language: Literal["auto", "en", "vi"] = "auto",
) -> str:
    fields = get_cover_letter_template_fields(cl, raw_jd=raw_jd, output_language=output_language)
    lines: list[str] = [
        f"**{fields['upper_name']}**",
        fields["application_line"],
        fields["date_line"],
        "",
        fields["salutation"],
        "",
    ]
    if cl.blocks:
        for b in cl.blocks:
            cleaned = clean_cover_letter_prose(b.text)
            if cleaned:
                lines.append(cleaned)
                lines.append("")
    else:
        lines.append("*(Chưa có đoạn Cover Letter nào được chấp nhận.)*")
        lines.append("")
    lines.extend([fields["signoff"], fields["signature_name"]])
    return "\n".join(lines).strip() + "\n"


_DUPLICATE_CONTACT_LABEL_RE = re.compile(
    r"^(?:candidate(?:'s)?\s+(?:full\s+)?name|full\s*name|name|"
    r"họ\s*(?:và\s*)?tên(?:\s+ứng\s*viên)?|"
    r"phone(?:\s*number)?|tel(?:ephone)?|mobile|sđt|số\s*điện\s*thoại|"
    r"email(?:\s*address)?|địa\s*chỉ\s*email|"
    r"address|location|địa\s*chỉ|"
    r"(?:github|linkedin|gitlab|portfolio)(?:\s+profile)?(?:\s*(?:url|link))?|"
    r"(?:đường\s*dẫn|liên\s*kết)(?:\s*hồ\s*sơ)?\s*(?:github|linkedin|gitlab|portfolio))\s*[:\-–]",
    re.IGNORECASE,
)


def _fold_ascii_lower(text: str) -> str:
    replaced = (text or "").replace("Đ", "D").replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", replaced)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").lower().strip()


def is_duplicate_contact_bullet(text: str, contact: CandidateContact, section: str) -> bool:
    """Detect bullets in `other`/`summary` that merely repeat header contact details
    (name, phone, email, address, GitHub/LinkedIn URL) so they are never duplicated."""
    if section not in ("other", "summary"):
        return False
    raw = (text or "").strip()
    if not raw or len(raw) > 160:
        return False
    if _DUPLICATE_CONTACT_LABEL_RE.match(raw):
        return True

    folded = _fold_ascii_lower(raw).rstrip(".")
    digits_raw = re.sub(r"\D", "", raw)
    contact_hits = 0
    residual = folded

    name_fold = _fold_ascii_lower(contact.full_name)
    if name_fold and len(name_fold) >= 3 and name_fold in residual:
        contact_hits += 1
        residual = residual.replace(name_fold, " ")

    if contact.email and contact.email.lower() in residual:
        contact_hits += 1
        residual = residual.replace(contact.email.lower(), " ")

    if contact.phone:
        phone_digits = re.sub(r"\D", "", contact.phone)
        if len(phone_digits) >= 8 and phone_digits in digits_raw:
            contact_hits += 1
            residual = re.sub(r"[\d\s\-().+]{8,}", " ", residual)

    for link in contact.links or []:
        lf = link.lower().rstrip("/")
        if lf and lf in residual:
            contact_hits += 1
            residual = residual.replace(lf, " ")

    loc_fold = _fold_ascii_lower(contact.location or "")
    if loc_fold and len(loc_fold) >= 4 and loc_fold in residual:
        contact_hits += 1
        residual = residual.replace(loc_fold, " ")

    if contact_hits > 0:
        rem_words = re.findall(r"[a-z0-9]+", residual)
        if len(rem_words) <= 4:
            return True
    return False


def _strip_duplicate_contact_sections(
    sections: list[AssembledSection],
    contact: CandidateContact,
) -> list[AssembledSection]:
    cleaned_sections: list[AssembledSection] = []
    for sec in sections:
        kept = [
            b
            for b in sec.bullets
            if not is_duplicate_contact_bullet(b.text, contact, sec.section)
        ]
        if kept:
            cleaned_sections.append(sec.model_copy(update={"bullets": kept}))
    return cleaned_sections


def _ordered_section_keys(style: Optional[OriginalCvStyle], preserve_style: bool) -> list[str]:
    if preserve_style and style and style.section_order:
        seen = []
        for k in style.section_order:
            if k in SECTION_TITLES and k not in seen:
                seen.append(k)
        for k in DEFAULT_SECTION_ORDER:
            if k not in seen:
                seen.append(k)
        return seen
    return list(DEFAULT_SECTION_ORDER)


def assemble_structured_documents(
    state: SessionState,
    compact: bool = False,
    preserve_style: bool = True,
) -> AssembledDocumentsResponse:
    """Assemble final structured CV & Cover Letter applying ONLY `accepted` diffs/blocks,
    or returning previously edited/refined documents, preserving original CV style when enabled."""
    contact = extract_candidate_contact(state.raw_cv, state.candidate_name)

    accepted_diff_by_fact = {
        d.original_fact_id: d for d in state.diffs if d.user_decision == "accepted"
    }

    cv_sample = " ".join(
        [d.tailored_text for d in accepted_diff_by_fact.values()] or [f.content for f in state.cv_facts]
    ) or state.raw_cv
    cv_lang = resolve_document_language(state.output_language, cv_sample)
    section_titles = get_section_titles(cv_lang)

    if state.edited_documents.cv is not None:
        remapped_sections = [
            sec.model_copy(
                update={
                    "title": section_titles.get(sec.section, sec.title)
                    if state.output_language in ("en", "vi") or "/" in sec.title
                    else sec.title
                }
            )
            for sec in state.edited_documents.cv.sections
        ]
        active_contact = state.edited_documents.cv.contact or contact
        cleaned_sections = _strip_duplicate_contact_sections(remapped_sections, active_contact)
        # Also check against original raw contact (in case edited contact was translated)
        if active_contact != contact:
            cleaned_sections = _strip_duplicate_contact_sections(cleaned_sections, contact)
        edited_cv_norm = state.edited_documents.cv.model_copy(update={"sections": cleaned_sections})
        assembled_cv = edited_cv_norm.model_copy(
            update={"markdown": build_cv_markdown(edited_cv_norm)}
        )
    else:
        grouped: dict[str, list] = defaultdict(list)
        for fact in state.cv_facts:
            grouped[fact.section].append(fact)

        sec_keys = _ordered_section_keys(state.original_style, preserve_style)
        sections: list[AssembledSection] = []
        for sec_key in sec_keys:
            facts = grouped.get(sec_key)
            if not facts:
                continue
            bullets: list[AssembledBullet] = []
            for f in facts:
                acc = accepted_diff_by_fact.get(f.fact_id)
                text = acc.tailored_text if acc else f.content
                if is_duplicate_contact_bullet(text, contact, sec_key):
                    continue
                bullets.append(
                    AssembledBullet(
                        fact_id=f.fact_id,
                        role=f.role,
                        period=f.period,
                        text=text,
                        is_tailored=acc is not None,
                        diff_id=acc.diff_id if acc else None,
                    )
                )
            if bullets:
                sections.append(
                    AssembledSection(
                        section=sec_key,
                        title=section_titles.get(sec_key, sec_key.title()),
                        bullets=bullets,
                    )
                )

        assembled_cv = AssembledCv(contact=contact, sections=sections, markdown="")
        assembled_cv = assembled_cv.model_copy(update={"markdown": build_cv_markdown(assembled_cv)})

    accepted_blocks = [
        AssembledCoverLetterBlock(
            block_id=b.block_id,
            block_type=b.block_type,
            text=clean_cover_letter_prose(b.text),
            source_fact_ids=b.source_fact_ids,
        )
        for b in state.cover_letter_blocks
        if b.user_decision == "accepted"
    ]
    draft_preview_blocks: list[AssembledCoverLetterBlock] = []
    if not accepted_blocks and state.cover_letter_blocks:
        draft_preview_blocks = [
            AssembledCoverLetterBlock(
                block_id=b.block_id,
                block_type=b.block_type,
                text=clean_cover_letter_prose(b.text),
                source_fact_ids=b.source_fact_ids,
            )
            for b in state.cover_letter_blocks
            if b.user_decision != "rejected"
        ]
    cl_is_draft_preview = False

    cl_lang = resolve_document_language(state.output_language, state.raw_jd or state.raw_cv)
    use_vi_cl = cl_lang == "vi"

    if state.edited_documents.cover_letter is not None:
        base_cl = state.edited_documents.cover_letter
        if not base_cl.blocks and draft_preview_blocks:
            base_cl = base_cl.model_copy(update={"blocks": draft_preview_blocks})
            cl_is_draft_preview = True
        elif not accepted_blocks and base_cl.blocks and state.cover_letter_blocks:
            cl_is_draft_preview = True
        fields_cl = get_cover_letter_template_fields(
            base_cl, raw_jd=state.raw_jd, output_language=state.output_language
        )
        norm_cl = base_cl.model_copy(update={"subject": fields_cl["application_line"]})
        assembled_cl = norm_cl.model_copy(
            update={
                "markdown": build_cover_letter_markdown(
                    norm_cl, raw_jd=state.raw_jd, output_language=state.output_language
                )
            }
        )
    else:
        role_str = state.target_role.strip()
        comp_str = state.company_name.strip()
        if use_vi_cl:
            subject = f"Đơn ứng tuyển vị trí {role_str}" if role_str else "Đơn ứng tuyển"
        else:
            subject = f"Application for {role_str}" if role_str else "Application for Position"

        active_cl_blocks = accepted_blocks if accepted_blocks else draft_preview_blocks
        cl_is_draft_preview = (not accepted_blocks) and bool(draft_preview_blocks)

        assembled_cl = AssembledCoverLetter(
            contact=contact,
            subject=subject,
            target_role=role_str,
            company_name=comp_str,
            blocks=active_cl_blocks,
            markdown="",
        )
        assembled_cl = assembled_cl.model_copy(
            update={
                "markdown": build_cover_letter_markdown(
                    assembled_cl, raw_jd=state.raw_jd, output_language=state.output_language
                )
            }
        )

    return AssembledDocumentsResponse(
        session_id=state.session_id,
        accepted_diffs_count=len(accepted_diff_by_fact),
        total_diffs_count=len(state.diffs),
        accepted_blocks_count=len(accepted_blocks),
        total_blocks_count=len(state.cover_letter_blocks),
        cover_letter_is_draft_preview=cl_is_draft_preview,
        cv=assembled_cv,
        cover_letter=assembled_cl,
        cv_html=render_cv_html(
            assembled_cv,
            compact=compact,
            style=state.original_style if preserve_style else None,
        ),
        cover_letter_html=render_cover_letter_html(
            assembled_cl,
            compact=compact,
            raw_jd=state.raw_jd,
            output_language=state.output_language,
        ),
        original_style=state.original_style,
        has_original_file=bool(state.original_file_path),
        original_file_ext=state.original_file_ext,
        previous_snapshots=state.previous_snapshots,
        output_language=state.output_language,
        translations=state.translations,
    )


def detect_active_language(state: SessionState) -> Literal["en", "vi"]:
    """Determine the active language ('en' or 'vi') of the session's documents."""
    if state.output_language in ("en", "vi"):
        return state.output_language
    if state.edited_documents.cv is not None:
        sample = " ".join(b.text for s in state.edited_documents.cv.sections for b in s.bullets)
        if sample.strip():
            return "vi" if is_vietnamese_text(sample) else "en"
    if state.cv_facts:
        sample_facts = " ".join(f.content for f in state.cv_facts)
        if sample_facts.strip():
            return "vi" if is_vietnamese_text(sample_facts) else "en"
    sample_raw = state.raw_cv or state.raw_jd
    return "vi" if is_vietnamese_text(sample_raw) else "en"


def sync_translation_cache(
    state: SessionState,
    *,
    invalidate_other: bool = False,
) -> Literal["en", "vi"]:
    """Store current assembled CV & Cover Letter into `state.translations[active_lang]`.
    Uses actual body language so an untranslated English CV can never poison `translations.vi`.
    When `invalidate_other=True` (after manual edit, AI refine, or revert), clears the
    opposite language cache so the next switch re-translates from the latest version."""
    active_lang = detect_active_language(state)
    assembled = assemble_structured_documents(state, compact=False, preserve_style=True)
    entry = TranslationCacheEntry(
        cv=assembled.cv.model_copy(deep=True),
        cover_letter=assembled.cover_letter.model_copy(deep=True),
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    if active_lang == "vi":
        state.translations.vi = entry
        if invalidate_other:
            state.translations.en = None
    else:
        state.translations.en = entry
        if invalidate_other:
            state.translations.vi = None
    return active_lang


def _cv_css(compact: bool, style: Optional[OriginalCvStyle]) -> str:
    base_pt = style.body_font_size_pt if style else 9.8
    font_pt = max(8.5, base_pt - 0.8) if compact else base_pt
    margin_mm = "9mm" if compact else "12mm"
    line_h = "1.35" if compact else "1.48"
    sec_gap = "8pt" if compact else "12pt"
    bullet_gap = "2.5pt" if compact else "4pt"

    font_stack = (
        f"'{style.primary_font}', 'Inter', 'Segoe UI', Arial, sans-serif"
        if style and style.primary_font
        else "'Inter', 'Segoe UI', Arial, sans-serif"
    )
    text_color = style.primary_color if style else "#18181b"
    accent_color = style.accent_color if style else "#18181b"
    name_pt = (style.name_font_size_pt - 1.5 if compact else style.name_font_size_pt) if style else (15.0 if compact else 16.5)
    heading_pt = (style.heading_font_size_pt - 0.6 if compact else style.heading_font_size_pt) if style else (10.2 if compact else 11.0)
    left_pct = int(round((style.left_column_ratio if style else 0.34) * 100))

    return f"""
    @page {{ size: A4; margin: {margin_mm}; }}
    body {{
      font-family: {font_stack};
      font-size: {font_pt}pt;
      line-height: {line_h};
      color: {text_color};
      margin: 0;
      padding: {margin_mm};
      background: #ffffff;
    }}
    h1 {{
      font-size: {name_pt}pt;
      font-weight: 700;
      margin: 0 0 3pt 0;
      letter-spacing: -0.01em;
      color: {accent_color};
    }}
    .contact {{
      font-size: 0.9em;
      color: #52525b;
      margin: 0 0 {sec_gap} 0;
      padding-bottom: 6pt;
      border-bottom: 1.5px solid {accent_color};
    }}
    h2 {{
      font-size: {heading_pt}pt;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: {accent_color};
      margin: {sec_gap} 0 4pt 0;
      padding-bottom: 2pt;
      border-bottom: 0.75px solid #e4e4e7;
    }}
    .role-row {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      font-weight: 600;
      margin: 5pt 0 2pt 0;
      color: {text_color};
    }}
    .period {{
      font-weight: 400;
      font-size: 0.9em;
      color: #52525b;
    }}
    ul {{
      margin: 2pt 0 4pt 0;
      padding-left: 14pt;
    }}
    li {{
      margin-bottom: {bullet_gap};
    }}
    .two-col {{
      display: grid;
      grid-template-columns: {left_pct}% 1fr;
      gap: 14pt;
      align-items: start;
    }}
    .col-left {{
      padding-right: 10pt;
      border-right: 0.75px solid #e4e4e7;
    }}
    """


def _render_sections_html(sections: list[AssembledSection]) -> str:
    esc = html.escape
    parts: list[str] = []
    for sec in sections:
        parts.append(f"<h2>{esc(sec.title)}</h2>")
        last_role_key = None
        list_open = False
        for b in sec.bullets:
            role_key = (b.role, b.period)
            if b.role and role_key != last_role_key:
                if list_open:
                    parts.append("</ul>")
                    list_open = False
                period_html = f"<span class='period'>{esc(b.period)}</span>" if b.period else ""
                parts.append(f"<div class='role-row'><span>{esc(b.role)}</span>{period_html}</div>")
                last_role_key = role_key
            if not list_open:
                parts.append("<ul>")
                list_open = True
            parts.append(f"<li>{esc(b.text)}</li>")
        if list_open:
            parts.append("</ul>")
    return "".join(parts)


def render_cv_html(
    cv: AssembledCv,
    compact: bool = False,
    style: Optional[OriginalCvStyle] = None,
) -> str:
    esc = html.escape
    contact_parts = [
        esc(p)
        for p in [cv.contact.email, cv.contact.phone, cv.contact.location, *cv.contact.links]
        if p
    ]
    parts = [
        "<!doctype html><html lang='vi'><head><meta charset='utf-8'>",
        f"<style>{_cv_css(compact, style)}</style></head><body>",
        f"<h1>{esc(cv.contact.full_name)}</h1>",
        f"<div class='contact'>{' &nbsp;|&nbsp; '.join(contact_parts)}</div>" if contact_parts else "",
    ]

    if style and style.layout_columns == 2 and style.left_sections and style.right_sections:
        left_set = set(style.left_sections)
        left_secs = [s for s in cv.sections if s.section in left_set]
        right_secs = [s for s in cv.sections if s.section not in left_set]
        if left_secs and right_secs:
            parts.append("<div class='two-col'>")
            parts.append(f"<div class='col-left'>{_render_sections_html(left_secs)}</div>")
            parts.append(f"<div class='col-right'>{_render_sections_html(right_secs)}</div>")
            parts.append("</div>")
        else:
            parts.append(_render_sections_html(cv.sections))
    else:
        parts.append(_render_sections_html(cv.sections))

    parts.append("</body></html>")
    return "".join(parts)


def render_cover_letter_html(
    cl: AssembledCoverLetter,
    compact: bool = False,
    raw_jd: str = "",
    output_language: Literal["auto", "en", "vi"] = "auto",
) -> str:
    """Minimalist 1-page A4 left-aligned Cover Letter (no box, no icon, 3 prose paragraphs)."""
    esc = html.escape
    fields = get_cover_letter_template_fields(
        cl, raw_jd=raw_jd, output_language=output_language
    )
    margin_mm = "18mm" if compact else "22mm"
    font_pt = "10pt" if compact else "10.8pt"
    para_gap = "9pt" if compact else "12pt"

    css = f"""
    @page {{ size: A4; margin: {margin_mm}; }}
    body {{
      font-family: 'Calibri', 'Inter', 'Segoe UI', Arial, sans-serif;
      font-size: {font_pt};
      line-height: 1.5;
      color: #18181b;
      text-align: left;
      margin: 0;
      padding: {margin_mm};
      background: #ffffff;
    }}
    .cl-header {{
      margin-bottom: 18pt;
    }}
    .cl-name {{
      font-size: 13pt;
      font-weight: 700;
      letter-spacing: 0.03em;
      color: #09090b;
      margin: 0 0 2pt 0;
    }}
    .cl-meta {{
      margin: 0 0 2pt 0;
      color: #27272a;
    }}
    .cl-date {{
      margin: 0;
      color: #52525b;
      font-size: 0.95em;
    }}
    .cl-salutation {{
      margin: 0 0 {para_gap} 0;
    }}
    p.cl-para {{
      margin: 0 0 {para_gap} 0;
      text-align: left;
    }}
    .cl-signoff {{
      margin: 14pt 0 3pt 0;
    }}
    .cl-signature {{
      margin: 0;
      font-weight: 600;
    }}
    """

    parts = [
        "<!doctype html><html lang='vi'><head><meta charset='utf-8'>",
        f"<style>{css}</style></head><body>",
        "<div class='cl-header'>",
        f"<div class='cl-name'>{esc(fields['upper_name'])}</div>",
        f"<div class='cl-meta'>{esc(fields['application_line'])}</div>",
        f"<div class='cl-date'>{esc(fields['date_line'])}</div>",
        "</div>",
        f"<p class='cl-salutation'>{esc(fields['salutation'])}</p>",
    ]

    if cl.blocks:
        for b in cl.blocks:
            cleaned = clean_cover_letter_prose(b.text)
            if cleaned:
                parts.append(f"<p class='cl-para'>{esc(cleaned)}</p>")
    else:
        parts.append("<p class='cl-para'>Chưa có đoạn Cover Letter nào được chấp nhận.</p>")

    parts.extend(
        [
            f"<p class='cl-signoff'>{esc(fields['signoff'])}</p>",
            f"<p class='cl-signature'>{esc(fields['signature_name'])}</p>",
            "</body></html>",
        ]
    )
    return "".join(parts)
