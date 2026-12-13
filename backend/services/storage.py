"""Secure file upload validation, storage, and report path resolution."""

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import List, Tuple

from fastapi import HTTPException, UploadFile, status

from config import get_settings

BACKEND_DIR = Path(__file__).resolve().parent.parent
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
DISALLOWED_MIME_TYPES = {
    "application/x-msdownload",
    "application/x-dosexec",
    "application/x-executable",
    "application/x-sh",
    "application/x-bat",
    "application/javascript",
    "text/javascript",
    "text/html",
    "application/xhtml+xml",
    "image/svg+xml",
}
ALLOWED_MIME_BY_EXT = {
    ".csv": {"text/csv", "application/csv", "text/plain", "application/vnd.ms-excel", "application/octet-stream"},
    ".txt": {"text/plain", "application/octet-stream"},
    ".md": {"text/markdown", "text/x-markdown", "text/plain", "application/octet-stream"},
    ".json": {"application/json", "text/json", "text/plain", "application/octet-stream"},
}
BINARY_MAGIC_PREFIXES = (
    b"MZ",
    b"\x7fELF",
    b"\x89PNG",
    b"\xff\xd8\xff",
    b"%PDF-",
    b"PK\x03\x04",
)


def get_upload_root() -> Path:
    """Resolve upload directory anchored to backend/."""
    raw = Path(get_settings().upload_dir)
    root = raw.resolve() if raw.is_absolute() else (BACKEND_DIR / raw).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def get_output_root() -> Path:
    """Resolve generated report output directory anchored to backend/."""
    raw = Path(get_settings().output_dir)
    root = raw.resolve() if raw.is_absolute() else (BACKEND_DIR / raw).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def sanitize_filename(filename: str) -> str:
    """Strip directory components and unsafe characters from user-provided filename."""
    base = Path(filename or "upload.txt").name.strip()
    cleaned = SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned[:140] or "upload.txt"


def allowed_extensions() -> set[str]:
    """Return lowercase allowed upload extensions from settings."""
    raw = get_settings().allowed_upload_extensions
    return {ext.strip().lower() for ext in raw.split(",") if ext.strip()}


def resolve_safe_path(base_dir: Path, file_name: str) -> Path:
    """Resolve file_name inside base_dir and reject any path traversal or stream injection attempt."""
    if (
        not file_name
        or "\x00" in file_name
        or "/" in file_name
        or "\\" in file_name
        or ".." in file_name
        or ":" in file_name
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid file identifier.")
    candidate = (base_dir / file_name).resolve()
    base_resolved = base_dir.resolve()
    if not candidate.is_relative_to(base_resolved):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Path traversal rejected.")
    return candidate


async def save_validated_upload(file: UploadFile) -> Tuple[str, str, str, str, int, str, List[str]]:
    """Validate extension, content type, text/UTF-8 payload, and size; stream safely to disk."""
    settings = get_settings()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    allowed = allowed_extensions()

    original_name = sanitize_filename(file.filename or "upload.txt")
    extension = Path(original_name).suffix.lower()
    if extension not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension '{extension or 'none'}'. Allowed: {', '.join(sorted(allowed))}",
        )

    raw_ct = (file.content_type or "").split(";")[0].strip().lower()
    if raw_ct in DISALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Disallowed file content type '{raw_ct}'.",
        )
    expected_cts = ALLOWED_MIME_BY_EXT.get(extension)
    if raw_ct and expected_cts is not None and raw_ct not in expected_cts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Content type '{raw_ct}' does not match extension '{extension}'.",
        )

    upload_id = f"upl_{uuid.uuid4().hex[:12]}"
    stored_filename = f"{upload_id}{extension}"
    target_path = resolve_safe_path(get_upload_root(), stored_filename)

    hasher = hashlib.sha256()
    total_size = 0
    preview_chunks: List[bytes] = []
    preview_collected = 0
    first_chunk_checked = False

    try:
        with target_path.open("wb") as out_f:
            while True:
                chunk = await file.read(64 * 1024)
                if not chunk:
                    break
                if not first_chunk_checked:
                    first_chunk_checked = True
                    if chunk.startswith(BINARY_MAGIC_PREFIXES):
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Binary executable or archive payload rejected for text/dataset upload.",
                        )
                if b"\x00" in chunk:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Binary null bytes are not permitted in uploaded text/dataset files.",
                    )
                total_size += len(chunk)
                if total_size > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=f"File exceeds {settings.max_upload_size_mb} MB upload limit.",
                    )
                hasher.update(chunk)
                out_f.write(chunk)
                if preview_collected < 2048:
                    take = chunk[: 2048 - preview_collected]
                    preview_chunks.append(take)
                    preview_collected += len(take)
    except HTTPException:
        if target_path.exists():
            target_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        if target_path.exists():
            target_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to store uploaded file.",
        ) from exc

    if total_size == 0:
        target_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    try:
        raw_bytes = target_path.read_bytes()
        decoded_text = raw_bytes.decode("utf-8")
        if extension == ".json":
            json.loads(decoded_text)
        elif extension == ".csv":
            non_empty_lines = [ln for ln in decoded_text.splitlines() if ln.strip()]
            if not non_empty_lines:
                raise ValueError("CSV contains no readable lines.")
    except UnicodeDecodeError as exc:
        target_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must be valid UTF-8 text.",
        ) from exc
    except (json.JSONDecodeError, ValueError) as exc:
        target_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {extension.upper()} file content: {exc}",
        ) from exc

    preview_text = b"".join(preview_chunks).decode("utf-8", errors="replace")
    preview_lines = [line for line in preview_text.splitlines() if line.strip()][:5]
    content_type = raw_ct or "text/plain"

    return (
        upload_id,
        original_name,
        stored_filename,
        content_type,
        extension,
        total_size,
        hasher.hexdigest(),
        preview_lines,
    )


def write_demo_report_artifact(
    *,
    report_id: str,
    task_id: str,
    title: str,
    category: str,
    summary: str,
    sections: List[dict[str, str]],
) -> Tuple[str, int]:
    """Write a clearly labeled Demo Simulation Markdown file to output storage."""
    file_name = f"{report_id}.md"
    target_path = resolve_safe_path(get_output_root(), file_name)

    lines = [
        f"# {title}",
        "",
        "> **NOTICE:** Generated by the Phase 3 **Demo Execution Engine**.",
        "> This file is a structured workflow placeholder—not a Gemini AI-generated report.",
        "",
        f"- **Task ID:** `{task_id}`",
        f"- **Category:** {category}",
        f"- **Report ID:** `{report_id}`",
        "",
        "## Executive Summary",
        summary,
        "",
    ]
    for sec in sections:
        lines.append(f"## {sec['heading']}")
        lines.append(sec["content"])
        lines.append("")

    content = "\n".join(lines)
    target_path.write_text(content, encoding="utf-8")
    return file_name, target_path.stat().st_size


def read_upload_excerpt(stored_filename: str, max_chars: int = 5000) -> str:
    """Safely read a bounded UTF-8 text excerpt from an uploaded file."""
    target_path = resolve_safe_path(get_upload_root(), stored_filename)
    if not target_path.exists() or not target_path.is_file():
        return ""
    raw = target_path.read_bytes()[: max_chars * 2]
    return raw.decode("utf-8", errors="replace")[:max_chars]


def write_live_report_artifact(
    *,
    report_id: str,
    task_id: str,
    title: str,
    category: str,
    summary: str,
    sections: List[dict[str, str]],
    recommendations: List[str],
    verification_summary: str,
    model_name: str,
) -> Tuple[str, int]:
    """Write a Gemini + LangGraph structured Markdown deliverable to output storage."""
    file_name = f"{report_id}.md"
    target_path = resolve_safe_path(get_output_root(), file_name)

    lines = [
        f"# {title}",
        "",
        f"- **Task ID:** `{task_id}`",
        f"- **Category:** {category}",
        f"- **Report ID:** `{report_id}`",
        f"- **Model:** `{model_name}`",
        f"- **Verification:** {verification_summary}",
        "",
        "## Executive Summary",
        summary,
        "",
    ]
    for sec in sections:
        lines.append(f"## {sec['heading']}")
        lines.append(sec["content"])
        lines.append("")

    if recommendations:
        lines.append("## Recommendations")
        for rec in recommendations:
            lines.append(f"- {rec}")
        lines.append("")

    content = "\n".join(lines)
    target_path.write_text(content, encoding="utf-8")
    return file_name, target_path.stat().st_size
