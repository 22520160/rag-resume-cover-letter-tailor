from collections import defaultdict
from typing import Tuple

from app.export.assembler import extract_candidate_contact, is_duplicate_contact_bullet
from app.schemas.verification import SessionState


class ExportBlockedError(ValueError):
    """Raised when accepted items still have unresolved verification errors or nothing is approved."""


def assemble_approved_documents(
    state: SessionState,
    force_override: bool = False,
) -> Tuple[str, str]:
    """Assemble final tailored CV (Markdown) and Cover Letter (Markdown) strictly from
    human-approved (`accepted`) diffs and cover letter blocks."""
    accepted_diff_ids = {d.diff_id for d in state.diffs if d.user_decision == "accepted"}
    accepted_block_ids = {
        b.block_id for b in state.cover_letter_blocks if b.user_decision == "accepted"
    }

    if state.verification_report and not force_override:
        blocking_errors = [
            iss
            for iss in state.verification_report.issues
            if iss.severity == "error"
            and (
                (iss.target_type == "cv_diff" and iss.target_id in accepted_diff_ids)
                or (iss.target_type == "cover_letter" and iss.target_id in accepted_block_ids)
            )
        ]
        if blocking_errors:
            details = "; ".join(f"[{e.target_id}] {e.message}" for e in blocking_errors[:5])
            raise ExportBlockedError(
                f"Export blocked: {len(blocking_errors)} accepted item(s) have unresolved verification errors: {details}"
            )

    # Map original_fact_id -> accepted tailored_text
    accepted_by_fact: dict[str, str] = {}
    for d in state.diffs:
        if d.user_decision == "accepted":
            accepted_by_fact[d.original_fact_id] = d.tailored_text

    # Assemble CV grouped by section -> role
    sections_order = [
        "summary",
        "experience",
        "project",
        "skill",
        "education",
        "certification",
        "other",
    ]
    grouped: dict[str, list] = defaultdict(list)
    for fact in state.cv_facts:
        grouped[fact.section].append(fact)

    contact = extract_candidate_contact(state.raw_cv, state.candidate_name)
    cv_lines: list[str] = [f"# {state.candidate_name}", ""]
    for sec in sections_order:
        facts = grouped.get(sec)
        if not facts:
            continue
        sec_lines: list[str] = []
        last_role = None
        for f in facts:
            text = accepted_by_fact.get(f.fact_id, f.content)
            if is_duplicate_contact_bullet(text, contact, sec):
                continue
            role_header = f.role
            if role_header and f.period:
                role_header = f"{role_header} ({f.period})"
            if role_header and role_header != last_role:
                sec_lines.append(f"### {role_header}")
                last_role = role_header
            sec_lines.append(f"- {text}")
        if sec_lines:
            cv_lines.append(f"## {sec.title()}")
            cv_lines.extend(sec_lines)
            cv_lines.append("")

    # Assemble Cover Letter from accepted blocks ONLY
    cl_lines: list[str] = [
        f"# Cover Letter — {state.target_role or 'Application'}",
        f"**Candidate:** {state.candidate_name}",
    ]
    if state.company_name:
        cl_lines.append(f"**Company:** {state.company_name}")
    cl_lines.append("")

    accepted_blocks = [b for b in state.cover_letter_blocks if b.user_decision == "accepted"]
    active_blocks = (
        accepted_blocks
        if accepted_blocks
        else [b for b in state.cover_letter_blocks if b.user_decision != "rejected"]
    )
    if not active_blocks:
        cl_lines.append("*(No Cover Letter blocks were accepted by the user.)*")
    else:
        for b in active_blocks:
            cl_lines.append(b.text)
            cl_lines.append("")

    return "\n".join(cv_lines).strip() + "\n", "\n".join(cl_lines).strip() + "\n"


def export_markdown_bytes(
    state: SessionState,
    doc_type: str = "bundle",
    force_override: bool = False,
) -> bytes:
    cv_md, cl_md = assemble_approved_documents(state, force_override=force_override)
    if doc_type == "cv":
        content = cv_md
    elif doc_type == "cover_letter":
        content = cl_md
    else:
        content = f"{cv_md}\n---\n\n{cl_md}"
    return content.encode("utf-8")
